(() => {
  const $ = (id) => document.getElementById(id);

  const state = {
    isRecording: false,
    ws: null,
    recognition: null,
    audioCtx: null,
    mediaStream: null,
    sourceNode: null,
    processor: null,
    analyser: null,
    animFrame: null,
    timerInterval: null,
    startedAt: 0,
    segments: [],
    interimText: "",
    availableEngines: [],
  };

  function showAlert(message, isError = false) {
    const el = $("studioAlert");
    el.textContent = message;
    el.classList.remove("hidden", "error");
    if (isError) el.classList.add("error");
    clearTimeout(el._hideTimer);
    el._hideTimer = setTimeout(() => el.classList.add("hidden"), 6000);
  }

  function langPillClass(lang) {
    if (lang === "hi") return "pill-hi";
    if (lang === "en") return "pill-en";
    if (lang === "hi-en") return "pill-mixed";
    return "pill-accent";
  }

  function langLabel(lang) {
    if (lang === "hi-en") return "HI + EN";
    if (lang === "hi") return "HI";
    if (lang === "en") return "EN";
    return lang.toUpperCase();
  }

  function formatDuration(sec) {
    const mins = Math.floor(sec / 60).toString().padStart(2, "0");
    const secs = Math.floor(sec % 60).toString().padStart(2, "0");
    return `${mins}:${secs}`;
  }

  function escapeHtml(text) {
    const div = document.createElement("div");
    div.textContent = text ?? "";
    return div.innerHTML;
  }

  async function apiFetch(url, options = {}) {
    const res = await fetch(url, options);
    if (!res.ok) {
      let detail = `Request failed (${res.status})`;
      try {
        const body = await res.json();
        detail = body.detail || detail;
      } catch {}
      throw new Error(detail);
    }
    return res;
  }

  async function loadHealthAndEngines() {
    try {
      const healthRes = await apiFetch("/api/health");
      const health = await healthRes.json();
      $("dbBadge").textContent = `DB: ${health.database_dialect.toUpperCase()}`;

      const engRes = await apiFetch("/api/engines");
      const engData = await engRes.json();
      state.availableEngines = engData.stt_engines;
      const select = $("engineSelect");
      select.innerHTML = "";
      for (const eng of engData.stt_engines) {
        const opt = document.createElement("option");
        opt.value = eng.id;
        opt.textContent = eng.available ? eng.label : `${eng.label} (not configured)`;
        opt.disabled = !eng.available;
        select.appendChild(opt);
      }
      const firstReady = engData.stt_engines.find((e) => e.available);
      if (firstReady) select.value = firstReady.id;
      syncProviderKeyField();
    } catch (err) {
      $("dbBadge").textContent = "DB: offline";
      showAlert(err.message, true);
    }
  }

  function syncProviderKeyField() {
    const providers = {
      "gemini-live": { name: "Gemini", label: "Gemini API Key" },
      "groq-whisper": { name: "Groq", label: "Groq Whisper API Key" },
    };
    const provider = providers[$("engineSelect").value];
    $("providerApiKeyField").classList.toggle("hidden", !provider);
    if (!provider) return;

    $("providerApiKeyLabel").textContent = provider.label;
    $("providerApiKey").placeholder = `Paste your ${provider.name} API key`;
    const usageNote = provider.name === "Groq"
      ? " Live transcription uses approximately 10-second requests; provider usage limits and charges may apply."
      : "";
    $("providerApiKeyHelp").textContent =
      `Audio is sent to ${provider.name} for transcription. The key is only used for requests and is not saved.${usageNote}`;
    showAlert(`Enter your ${provider.name} API key below, then start transcription or upload audio.`);
    $("providerApiKey").focus();
  }

  async function loadStats() {
    try {
      const res = await apiFetch("/api/stats");
      const stats = await res.json();
      $("statTotal").textContent = stats.total_transcriptions;
      $("statWords").textContent = stats.total_words;
      $("statMultilingual").textContent = stats.multilingual_count;
      $("statConfidence").textContent = `${Math.round((stats.avg_confidence || 0) * 100)}%`;
    } catch (err) {
      console.error(err);
    }
  }

  async function loadHistory() {
    const search = encodeURIComponent($("searchInput").value.trim());
    const language = encodeURIComponent($("filterLanguage").value);
    const status = encodeURIComponent($("filterStatus").value);
    const listEl = $("historyList");

    try {
      const res = await apiFetch(`/api/transcriptions?search=${search}&language=${language}&status=${status}&limit=50`);
      const data = await res.json();

      if (!data.items.length) {
        listEl.innerHTML = `<p class="empty-hint">No transcriptions match your filter yet.</p>`;
        return;
      }

      listEl.innerHTML = data.items.map((item) => {
        const confPct = Math.round((item.confidence || 0) * 100);
        const created = new Date(item.created_at).toLocaleString();
        return `
          <article class="history-item" data-id="${escapeHtml(item.id)}">
            <div class="history-top">
              <h3 class="history-title">${escapeHtml(item.title)}</h3>
              <div class="history-badges">
                <span class="pill ${langPillClass(item.primary_language)}">${escapeHtml(langLabel(item.primary_language))}</span>
                <span class="pill pill-neutral">${escapeHtml(item.engine)}</span>
                <span class="pill pill-muted">${escapeHtml(item.status)}</span>
              </div>
            </div>
            <p class="history-text">${escapeHtml(item.display_text)}</p>
            <div class="history-footer">
              <span>${item.word_count} words · ${item.duration_seconds.toFixed(1)}s · ${confPct}% conf · ${escapeHtml(created)}</span>
              <div class="history-actions">
                <button class="btn btn-ghost btn-sm" data-action="view" data-id="${escapeHtml(item.id)}" type="button">View</button>
                <button class="btn btn-ghost btn-sm" data-action="edit" data-id="${escapeHtml(item.id)}" type="button">Edit</button>
                <button class="btn btn-ghost btn-sm" data-action="tts" data-id="${escapeHtml(item.id)}" type="button">Listen (TTS)</button>
                <a class="btn btn-ghost btn-sm" href="/api/transcriptions/${encodeURIComponent(item.id)}/export?fmt=txt">TXT</a>
                <a class="btn btn-ghost btn-sm" href="/api/transcriptions/${encodeURIComponent(item.id)}/export?fmt=csv">CSV</a>
                <button class="btn btn-danger btn-sm" data-action="delete" data-id="${escapeHtml(item.id)}" type="button">Delete</button>
              </div>
            </div>
          </article>
        `;
      }).join("");
    } catch (err) {
      listEl.innerHTML = `<p class="empty-hint">Failed to load history: ${escapeHtml(err.message)}</p>`;
    }
  }

  function renderLiveStage() {
    const container = $("segmentsContainer");
    if (!state.segments.length && !state.interimText) {
      container.innerHTML = `<p class="empty-hint">Click <strong>Start Live Mic</strong> and speak a sentence in Hindi, English, or mixed Hinglish.</p>`;
    } else if (!state.segments.length) {
      container.innerHTML = "";
    } else {
      container.innerHTML = state.segments.map((seg) => `
        <div class="segment-row">
          <div class="segment-text">${escapeHtml(seg.text)}</div>
          <div class="segment-meta">
            <span class="pill ${langPillClass(seg.language)}">${escapeHtml(langLabel(seg.language))}</span>
            <span class="mono-badge">${Math.round((seg.confidence || 0.9) * 100)}%</span>
          </div>
        </div>
      `).join("");
    }

    const interimEl = $("interimLine");
    if (state.interimText) {
      interimEl.textContent = state.interimText;
      interimEl.classList.remove("hidden");
    } else {
      interimEl.classList.add("hidden");
    }

    const combined = state.segments.map((s) => s.text).join(" ").trim();
    const words = combined ? combined.split(/\s+/).length : 0;
    $("liveWords").textContent = `${words} words`;
  }

  function drawWaveform() {
    const canvas = $("waveformCanvas");
    const ctx = canvas.getContext("2d");
    const width = canvas.width;
    const height = canvas.height;
    ctx.clearRect(0, 0, width, height);

    ctx.fillStyle = "#f8fafc";
    ctx.fillRect(0, 0, width, height);

    if (!state.analyser || !state.isRecording) {
      ctx.strokeStyle = "#cbd5e1";
      ctx.beginPath();
      ctx.moveTo(0, height / 2);
      ctx.lineTo(width, height / 2);
      ctx.stroke();
      return;
    }

    const bufferLength = state.analyser.frequencyBinCount;
    const dataArray = new Uint8Array(bufferLength);
    state.analyser.getByteTimeDomainData(dataArray);

    ctx.lineWidth = 2;
    ctx.strokeStyle = "#1d4ed8";
    ctx.beginPath();
    const sliceWidth = width / bufferLength;
    let x = 0;
    for (let i = 0; i < bufferLength; i++) {
      const v = dataArray[i] / 128.0;
      const y = (v * height) / 2;
      if (i === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
      x += sliceWidth;
    }
    ctx.lineTo(width, height / 2);
    ctx.stroke();

    state.animFrame = requestAnimationFrame(drawWaveform);
  }

  function downsampleToPCM16(float32Buffer, inputRate, targetRate = 16000) {
    if (inputRate === targetRate) {
      const pcm = new Int16Array(float32Buffer.length);
      for (let i = 0; i < float32Buffer.length; i++) {
        const s = Math.max(-1, Math.min(1, float32Buffer[i]));
        pcm[i] = s < 0 ? s * 0x8000 : s * 0x7fff;
      }
      return pcm.buffer;
    }
    const ratio = inputRate / targetRate;
    const newLen = Math.round(float32Buffer.length / ratio);
    const pcm = new Int16Array(newLen);
    for (let i = 0; i < newLen; i++) {
      const idx = Math.min(float32Buffer.length - 1, Math.round(i * ratio));
      const s = Math.max(-1, Math.min(1, float32Buffer[idx]));
      pcm[i] = s < 0 ? s * 0x8000 : s * 0x7fff;
    }
    return pcm.buffer;
  }

  function attachPCMProcessor() {
    if (!state.audioCtx || !state.sourceNode || state.processor) return;
    const processor = state.audioCtx.createScriptProcessor(4096, 1, 1);
    const muteGain = state.audioCtx.createGain();
    muteGain.gain.value = 0;
    state.sourceNode.connect(processor);
    processor.connect(muteGain);
    muteGain.connect(state.audioCtx.destination);
    processor.onaudioprocess = (e) => {
      if (!state.isRecording || !state.ws || state.ws.readyState !== WebSocket.OPEN) return;
      const floatData = e.inputBuffer.getChannelData(0);
      const pcmBuffer = downsampleToPCM16(floatData, state.audioCtx.sampleRate, 16000);
      state.ws.send(pcmBuffer);
    };
    state.processor = processor;
  }

  function switchToServerPCMStreaming(reason) {
    if (state.recognition) {
      const rec = state.recognition;
      state.recognition = null;
      try { rec.stop(); } catch {}
    }
    const serverFallback = state.availableEngines.find(
      (e) => e.available && e.id !== "browser-web-speech"
    );
    if (!serverFallback || !state.audioCtx || !state.sourceNode) {
      showAlert(
        `Browser Speech API error (${reason}). Please select Self-Hosted Whisper or Gemini Live, or upload an audio file.`,
        true
      );
      return;
    }
    $("engineSelect").value = serverFallback.id;
    syncProviderKeyField();
    if (state.ws && state.ws.readyState === WebSocket.OPEN) {
      state.ws.send(JSON.stringify({ type: "switch_engine", engine: serverFallback.id }));
    }
    attachPCMProcessor();
    showAlert(`Browser Speech API unavailable (${reason}). Automatically switched to ${serverFallback.label}!`);
  }

  function startWebSpeechRecognizer(languageMode) {
    const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechRec) {
      switchToServerPCMStreaming("unsupported");
      return;
    }
    const rec = new SpeechRec();
    rec.continuous = true;
    rec.interimResults = true;
    rec.lang = languageMode === "auto" ? "en-IN" : languageMode;

    rec.onresult = (event) => {
      let interim = "";
      for (let i = event.resultIndex; i < event.results.length; i++) {
        const res = event.results[i];
        const transcript = res[0].transcript.trim();
        const confidence = res[0].confidence || 0.9;
        if (res.isFinal) {
          if (transcript && state.ws && state.ws.readyState === WebSocket.OPEN) {
            state.ws.send(JSON.stringify({
              type: "client_transcript",
              text: transcript,
              is_final: true,
              confidence,
            }));
          }
        } else {
          interim += (interim ? " " : "") + transcript;
        }
      }
      state.interimText = interim;
      renderLiveStage();
    };

    rec.onerror = (ev) => {
      if (ev.error === "network" || ev.error === "service-not-allowed") {
        switchToServerPCMStreaming(ev.error);
        return;
      }
      if (ev.error !== "no-speech" && ev.error !== "aborted") {
        showAlert(`Speech recognition notice: ${ev.error}`, true);
      }
    };

    rec.onend = () => {
      if (state.isRecording && state.recognition) {
        try {
          state.recognition.start();
        } catch {}
      }
    };

    rec.start();
    state.recognition = rec;
  }

  async function startLiveSession() {
    if (state.isRecording) return;

    const engine = $("engineSelect").value;
    const languageMode = $("languageMode").value;
    const title = $("sessionTitle").value.trim() || `Session ${new Date().toLocaleTimeString()}`;
    const tags = $("sessionTags").value.trim() || "live";
    const apiKey = $("providerApiKey").value.trim();

    try {
      state.mediaStream = await navigator.mediaDevices.getUserMedia({ audio: true });
      state.audioCtx = new (window.AudioContext || window.webkitAudioContext)();
      if (state.audioCtx.state === "suspended") {
        await state.audioCtx.resume();
      }
      const source = state.audioCtx.createMediaStreamSource(state.mediaStream);
      state.sourceNode = source;
      state.analyser = state.audioCtx.createAnalyser();
      state.analyser.fftSize = 1024;
      source.connect(state.analyser);

      const wsProto = location.protocol === "https:" ? "wss" : "ws";
      state.ws = new WebSocket(`${wsProto}://${location.host}/ws/transcribe`);

      state.ws.onopen = () => {
        $("wsBadge").textContent = "WS: connected";
        $("wsBadge").className = "pill pill-mixed";
        state.ws.send(JSON.stringify({
          type: "start",
          engine,
          language: languageMode === "auto" ? "auto" : languageMode.split("-")[0],
          sample_rate: 16000,
          title,
          tags,
          api_key: apiKey,
        }));
      };

      state.ws.onmessage = (event) => {
        const msg = JSON.parse(event.data);
        if (msg.type === "segment" && msg.is_final) {
          state.segments.push(msg);
          state.interimText = "";
          $("liveLangBadge").textContent = langLabel(msg.language || "auto");
          renderLiveStage();
        } else if (msg.type === "status") {
          state.interimText = msg.message || "";
          renderLiveStage();
        } else if (msg.type === "stopped") {
          state.interimText = "";
          renderLiveStage();
          if (msg.saved) {
            showAlert("Transcription saved to relational database.");
            loadStats();
            loadHistory();
          }
        } else if (msg.type === "error") {
          showAlert(msg.message, true);
        }
      };

      state.ws.onclose = () => {
        $("wsBadge").textContent = "WS: closed";
        $("wsBadge").className = "pill pill-muted";
      };

      if (engine === "browser-web-speech") {
        startWebSpeechRecognizer(languageMode);
      } else {
        attachPCMProcessor();
      }

      state.isRecording = true;
      state.startedAt = Date.now();
      state.segments = [];
      state.interimText = "";
      renderLiveStage();
      drawWaveform();

      state.timerInterval = setInterval(() => {
        const elapsed = (Date.now() - state.startedAt) / 1000;
        $("liveTimer").textContent = formatDuration(elapsed);
      }, 500);

      $("btnStart").disabled = true;
      $("btnStopSave").disabled = false;
    } catch (err) {
      cleanupAudioResources();
      showAlert(err.message || "Could not start microphone.", true);
    }
  }

  function cleanupAudioResources() {
    state.isRecording = false;
    clearInterval(state.timerInterval);
    cancelAnimationFrame(state.animFrame);

    if (state.recognition) {
      const rec = state.recognition;
      state.recognition = null;
      try { rec.stop(); } catch {}
    }
    if (state.processor) {
      try { state.processor.disconnect(); } catch {}
      state.processor = null;
    }
    if (state.mediaStream) {
      state.mediaStream.getTracks().forEach((t) => t.stop());
      state.mediaStream = null;
    }
    if (state.audioCtx) {
      try { state.audioCtx.close(); } catch {}
      state.audioCtx = null;
    }
    state.sourceNode = null;
    state.analyser = null;
    drawWaveform();
    $("btnStart").disabled = false;
    $("btnStopSave").disabled = true;
  }

  function stopAndSaveSession() {
    const title = $("sessionTitle").value.trim() || `Session ${new Date().toLocaleTimeString()}`;
    const fullText = state.segments.map((s) => s.text).join(" ").trim();
    cleanupAudioResources();

    if (state.ws && state.ws.readyState === WebSocket.OPEN) {
      state.ws.send(JSON.stringify({
        type: "stop",
        save: Boolean(fullText),
        title,
        full_text: fullText,
      }));
      setTimeout(() => {
        try { state.ws.close(); } catch {}
      }, 400);
    }
  }

  async function saveQuickManual() {
    const text = $("quickText").value.trim();
    if (!text) {
      showAlert("Please enter text before saving.", true);
      return;
    }
    const title = $("sessionTitle").value.trim() || "Manual Multilingual Entry";
    const tags = $("sessionTags").value.trim() || "manual";
    try {
      await apiFetch("/api/transcriptions", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          title,
          raw_text: text,
          engine: "manual-input",
          tags,
          duration_seconds: 0,
        }),
      });
      $("quickText").value = "";
      showAlert("Saved manual transcription to database.");
      loadStats();
      loadHistory();
    } catch (err) {
      showAlert(err.message, true);
    }
  }

  async function handleAudioUpload(ev) {
    const file = ev.target.files?.[0];
    if (!file) return;
    const selectedEngine = $("engineSelect").value;
    const uploadEngine = selectedEngine === "browser-web-speech" ? "auto" : selectedEngine;
    const formData = new FormData();
    formData.append("file", file);
    formData.append("title", $("sessionTitle").value.trim() || `Upload: ${file.name}`);
    formData.append("engine", uploadEngine);
    formData.append("language", "auto");
    formData.append("api_key", $("providerApiKey").value.trim());

    showAlert(`Uploading and transcribing ${file.name}...`);
    try {
      await apiFetch("/api/transcribe/file", { method: "POST", body: formData });
      showAlert(`Audio file "${file.name}" transcribed and saved.`);
      loadStats();
      loadHistory();
    } catch (err) {
      showAlert(err.message, true);
    } finally {
      ev.target.value = "";
    }
  }

  function openModal(title, html) {
    $("modalTitle").textContent = title;
    $("modalBody").innerHTML = html;
    $("modalBackdrop").classList.remove("hidden");
  }

  function closeModal() {
    $("modalBackdrop").classList.add("hidden");
    $("modalBody").innerHTML = "";
  }

  async function openViewModal(id) {
    const res = await apiFetch(`/api/transcriptions/${encodeURIComponent(id)}`);
    const item = await res.json();
    const segHtml = item.segments.length
      ? item.segments.map((s) => `
          <div class="segment-row">
            <div>${escapeHtml(s.text)}</div>
            <div class="segment-meta">
              <span class="pill ${langPillClass(s.language)}">${escapeHtml(langLabel(s.language))}</span>
              <span class="mono-badge">${s.start_sec.toFixed(1)}s–${s.end_sec.toFixed(1)}s</span>
            </div>
          </div>
        `).join("")
      : `<p class="muted">No individual segments recorded for this session.</p>`;

    openModal(`Inspect: ${item.title}`, `
      <div class="modal-form">
        <p><strong>Language:</strong> ${escapeHtml(langLabel(item.primary_language))} · <strong>Engine:</strong> ${escapeHtml(item.engine)} · <strong>Words:</strong> ${item.word_count}</p>
        <div><strong>Transcript:</strong><p class="history-text">${escapeHtml(item.display_text)}</p></div>
        <div><strong>Segments Timeline:</strong><div class="segments-list">${segHtml}</div></div>
      </div>
    `);
  }

  async function openEditModal(id) {
    const res = await apiFetch(`/api/transcriptions/${encodeURIComponent(id)}`);
    const item = await res.json();
    openModal(`Edit Transcription`, `
      <form id="editForm" class="modal-form">
        <label class="field">
          <span>Title</span>
          <input name="title" value="${escapeHtml(item.title)}" required />
        </label>
        <label class="field">
          <span>Transcript Text</span>
          <textarea name="edited_text" rows="5" required>${escapeHtml(item.display_text)}</textarea>
        </label>
        <div class="controls-grid">
          <label class="field">
            <span>Status</span>
            <select name="status">
              <option value="completed" ${item.status === "completed" ? "selected" : ""}>Completed</option>
              <option value="archived" ${item.status === "archived" ? "selected" : ""}>Archived</option>
            </select>
          </label>
          <label class="field">
            <span>Tags</span>
            <input name="tags" value="${escapeHtml(item.tags)}" />
          </label>
        </div>
        <button class="btn btn-primary" type="submit">Save Changes</button>
      </form>
    `);

    $("editForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const fd = new FormData(e.target);
      await apiFetch(`/api/transcriptions/${encodeURIComponent(id)}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          title: fd.get("title"),
          edited_text: fd.get("edited_text"),
          status: fd.get("status"),
          tags: fd.get("tags"),
        }),
      });
      closeModal();
      showAlert("Transcription updated.");
      loadStats();
      loadHistory();
    });
  }

  function openNewManualModal() {
    openModal("Create New Transcription", `
      <form id="createForm" class="modal-form">
        <label class="field">
          <span>Title</span>
          <input name="title" placeholder="e.g., Customer Support Call" required />
        </label>
        <label class="field">
          <span>Transcript Text (Hindi / English / Hinglish)</span>
          <textarea name="raw_text" rows="4" placeholder="नमस्ते, please verify my order status." required></textarea>
        </label>
        <label class="field">
          <span>Tags</span>
          <input name="tags" placeholder="hinglish, test" />
        </label>
        <button class="btn btn-primary" type="submit">Create Record</button>
      </form>
    `);

    $("createForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const fd = new FormData(e.target);
      await apiFetch("/api/transcriptions", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          title: fd.get("title"),
          raw_text: fd.get("raw_text"),
          tags: fd.get("tags") || "",
          engine: "manual-input",
        }),
      });
      closeModal();
      showAlert("Created new transcription record.");
      loadStats();
      loadHistory();
    });
  }

  async function playTTS(id) {
    const res = await apiFetch(`/api/transcriptions/${encodeURIComponent(id)}`);
    const item = await res.json();
    const langCode = item.primary_language === "hi" ? "hi-IN" : "en-IN";

    const ttsRes = await apiFetch("/api/tts", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text: item.display_text, language: langCode }),
    });

    const contentType = ttsRes.headers.get("content-type") || "";
    if (contentType.includes("audio/wav")) {
      const blob = await ttsRes.blob();
      const audio = new Audio(URL.createObjectURL(blob));
      audio.play();
      return;
    }

    if ("speechSynthesis" in window) {
      window.speechSynthesis.cancel();
      const utter = new SpeechSynthesisUtterance(item.display_text);
      utter.lang = item.primary_language.includes("hi") ? "hi-IN" : "en-IN";
      window.speechSynthesis.speak(utter);
    } else {
      showAlert("Speech synthesis is not supported in this browser.", true);
    }
  }

  $("btnStart").addEventListener("click", startLiveSession);
  $("engineSelect").addEventListener("change", syncProviderKeyField);
  $("btnStopSave").addEventListener("click", stopAndSaveSession);
  $("btnClearLive").addEventListener("click", () => {
    state.segments = [];
    state.interimText = "";
    $("liveTimer").textContent = "00:00";
    renderLiveStage();
  });
  $("btnSaveQuick").addEventListener("click", saveQuickManual);
  $("audioFileInput").addEventListener("change", handleAudioUpload);
  $("btnNewManual").addEventListener("click", openNewManualModal);
  $("btnRefresh").addEventListener("click", () => { loadStats(); loadHistory(); });
  $("btnCloseModal").addEventListener("click", closeModal);
  $("modalBackdrop").addEventListener("click", (e) => {
    if (e.target === $("modalBackdrop")) closeModal();
  });

  let searchDebounce = null;
  $("searchInput").addEventListener("input", () => {
    clearTimeout(searchDebounce);
    searchDebounce = setTimeout(loadHistory, 220);
  });
  $("filterLanguage").addEventListener("change", loadHistory);
  $("filterStatus").addEventListener("change", loadHistory);

  $("historyList").addEventListener("click", async (e) => {
    const btn = e.target.closest("button[data-action]");
    if (!btn) return;
    const action = btn.dataset.action;
    const id = btn.dataset.id;
    try {
      if (action === "view") await openViewModal(id);
      else if (action === "edit") await openEditModal(id);
      else if (action === "tts") await playTTS(id);
      else if (action === "delete") {
        if (!confirm("Delete this transcription permanently?")) return;
        await apiFetch(`/api/transcriptions/${encodeURIComponent(id)}`, { method: "DELETE" });
        showAlert("Transcription deleted.");
        loadStats();
        loadHistory();
      }
    } catch (err) {
      showAlert(err.message, true);
    }
  });

  drawWaveform();
  loadHealthAndEngines();
  loadStats();
  loadHistory();
})();


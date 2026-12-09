from __future__ import annotations

import re
from dataclasses import dataclass


DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")
LATIN_RE = re.compile(r"[A-Za-z]")
WORD_RE = re.compile(r"[^\s,.;:!?\"'()\[\]{}]+")

# Common Romanized Hindi (Hinglish) words for detecting code-switching even in Latin script
ROMAN_HINDI_WORDS = frozenset({
    "aaj", "abhi", "acha", "accha", "agar", "aap", "apna", "apne", "apni",
    "aur", "baat", "bahut", "bhai", "bhi", "bolo", "chalo", "chahiye",
    "dekho", "din", "dost", "ek", "ghar", "haan", "hai", "hain", "ham",
    "hum", "hoon", "hu", "idhar", "iska", "isliye", "jab", "jao", "kal",
    "kaam", "kaise", "kaisa", "kaisi", "kar", "karna", "karo", "karta",
    "karte", "karti", "ke", "khana", "ki", "ko", "kuch", "kya", "kyun",
    "kyunki", "lekin", "liye", "log", "main", "mein", "mera", "mere",
    "meri", "mujhe", "na", "nahi", "nahin", "namaste", "namaskar", "paani",
    "par", "pehle", "phir", "raha", "rahe", "rahi", "sab", "sahi", "samajh",
    "se", "shukriya", "sirf", "suno", "tab", "tak", "tera", "tha", "the",
    "theek", "thik", "thi", "toh", "tum", "tumhara", "udhar", "uski",
    "waqt", "woh", "yaar", "yahan", "yeh", "ye", "zaroor", "zyada",
})


@dataclass(frozen=True)
class LanguageAnalysis:
    primary_language: str
    detected_languages: list[str]
    word_count: int
    hindi_ratio: float
    english_ratio: float


def analyze_multilingual_text(text: str) -> LanguageAnalysis:
    """Analyze text for Hindi (Devanagari + Romanized Hinglish) and English tokens."""
    tokens = WORD_RE.findall(text or "")
    if not tokens:
        return LanguageAnalysis(
            primary_language="en",
            detected_languages=[],
            word_count=0,
            hindi_ratio=0.0,
            english_ratio=0.0,
        )

    hi_tokens = 0
    en_tokens = 0

    for token in tokens:
        has_devanagari = bool(DEVANAGARI_RE.search(token))
        has_latin = bool(LATIN_RE.search(token))

        if has_devanagari and not has_latin:
            hi_tokens += 1
        elif has_devanagari and has_latin:
            hi_tokens += 1
            en_tokens += 1
        elif has_latin:
            normalized = re.sub(r"[^a-z]", "", token.lower())
            if normalized in ROMAN_HINDI_WORDS:
                hi_tokens += 1
            else:
                en_tokens += 1

    total_lang_tokens = hi_tokens + en_tokens
    if total_lang_tokens == 0:
        return LanguageAnalysis(
            primary_language="en",
            detected_languages=["en"],
            word_count=len(tokens),
            hindi_ratio=0.0,
            english_ratio=0.0,
        )

    hi_ratio = round(hi_tokens / total_lang_tokens, 3)
    en_ratio = round(en_tokens / total_lang_tokens, 3)

    detected: list[str] = []
    if hi_tokens > 0:
        detected.append("hi")
    if en_tokens > 0:
        detected.append("en")

    if hi_tokens > 0 and en_tokens > 0:
        primary = "hi-en"
    elif hi_tokens > 0:
        primary = "hi"
    else:
        primary = "en"

    return LanguageAnalysis(
        primary_language=primary,
        detected_languages=detected,
        word_count=len(tokens),
        hindi_ratio=hi_ratio,
        english_ratio=en_ratio,
    )


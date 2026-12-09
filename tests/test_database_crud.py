import tempfile
import unittest
from pathlib import Path

from app.db.database import DatabaseManager
from app.db.repository import TranscriptionRepository
from app.schemas.transcription import SegmentCreate, TranscriptionCreate, TranscriptionUpdate


class TestDatabaseCRUD(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        db_path = Path(self.tmp_dir.name) / "test.db"
        self.db = DatabaseManager(f"sqlite:///{db_path.as_posix()}")
        self.db.init_schema()
        self.repo = TranscriptionRepository(self.db)

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def test_create_read_update_delete_cascade(self) -> None:
        created = self.repo.create(
            TranscriptionCreate(
                title="Hinglish QA Call",
                raw_text="नमस्ते, please check database status.",
                engine="whisper-local",
                duration_seconds=4.5,
                confidence=0.94,
                tags="qa,hinglish",
                segments=[
                    SegmentCreate(sequence_no=1, text="नमस्ते,", language="hi", start_sec=0.0, end_sec=1.0),
                    SegmentCreate(sequence_no=2, text="please check database status.", language="en", start_sec=1.0, end_sec=4.5),
                ],
            )
        )

        self.assertEqual(created.primary_language, "hi-en")
        self.assertEqual(len(created.segments), 2)
        self.assertEqual(created.word_count, 5)

        fetched = self.repo.get_by_id(created.id)
        self.assertIsNotNone(fetched)
        assert fetched is not None
        self.assertEqual(fetched.title, "Hinglish QA Call")

        updated = self.repo.update(
            created.id,
            TranscriptionUpdate(
                title="Updated QA Call",
                edited_text="Only English text after manual edit",
                status="archived",
            ),
        )
        self.assertIsNotNone(updated)
        assert updated is not None
        self.assertEqual(updated.title, "Updated QA Call")
        self.assertEqual(updated.raw_text, "नमस्ते, please check database status.")
        self.assertEqual(updated.display_text, "Only English text after manual edit")
        self.assertEqual(updated.primary_language, "en")
        self.assertEqual(updated.word_count, 6)
        self.assertEqual(updated.status, "archived")

        deleted = self.repo.delete(created.id)
        self.assertTrue(deleted)
        self.assertIsNone(self.repo.get_by_id(created.id))

        orphan_segments = self.db.fetch_all(
            "SELECT * FROM transcription_segments WHERE transcription_id = ?",
            (created.id,),
        )
        self.assertEqual(len(orphan_segments), 0)

    def test_search_filter_and_stats(self) -> None:
        self.repo.create(TranscriptionCreate(title="Hindi Note", raw_text="आज मौसम अच्छा है", tags="weather"))
        self.repo.create(TranscriptionCreate(title="English Note", raw_text="Deploy app to cloud", tags="deploy"))
        self.repo.create(TranscriptionCreate(title="Mixed Note", raw_text="नमस्ते, deployment done", tags="deploy"))

        search_res = self.repo.list_transcriptions(search="deploy")
        self.assertEqual(search_res.total, 2)

        lang_res = self.repo.list_transcriptions(language="hi-en")
        self.assertEqual(lang_res.total, 1)
        self.assertEqual(lang_res.items[0].title, "Mixed Note")

        stats = self.repo.get_stats()
        self.assertEqual(stats.total_transcriptions, 3)
        self.assertEqual(stats.multilingual_count, 1)
        self.assertEqual(stats.hindi_count, 1)
        self.assertEqual(stats.english_count, 1)


if __name__ == "__main__":
    unittest.main()


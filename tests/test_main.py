import re
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from main import READING, matches, normalized, store_index_identity


class ReadingTest(unittest.TestCase):
    def test_index_moves_with_identical_pdf_but_rejects_changed_bytes(self):
        with tempfile.TemporaryDirectory() as temp, closing(sqlite3.connect(":memory:")) as db:
            db.execute("CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT)")
            old_path = Path(temp) / "old.pdf"
            new_path = Path(temp) / "new.pdf"
            old_path.write_bytes(b"abc")
            new_path.write_bytes(b"abc")
            config = {"pdf": str(old_path), "size": "3", "modified": "1", "total": "1",
                      "dpi": "240", "language": "pol"}
            store_index_identity(db, config, old_path)
            store_index_identity(db, {**config, "pdf": str(new_path), "modified": "2"}, new_path)
            self.assertEqual(dict(db.execute("SELECT key, value FROM metadata"))["pdf"], str(new_path))
            new_path.write_bytes(b"xyz")
            with self.assertRaises(SystemExit):
                store_index_identity(db, {**config, "pdf": str(new_path), "modified": "3"}, new_path)

    def test_repairs_line_breaks_and_preserves_a_real_hyphen(self):
        self.assertEqual(normalized("prze-\r\n\r\nczytałem Ira-Paine"), "przeczytałem Ira-Paine")

    def test_keeps_source_page_and_deduplicates_identical_layers(self):
        source = Path.cwd() / "próba 1.pdf"
        pages = [(14, "Przeczytałem Lillę Wenedę.", "Przeczytałem Lillę Wenedę.", 96, None, None, None)]
        result = list(matches(source, pages, [("Tekst", READING)]))
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0][:5], (14, "Sygnał lektury", "OCR", "Przeczytałem",
                                         "Przeczytałem Lillę Wenedę."))
        self.assertTrue(result[0][5].endswith("pr%C3%B3ba%201.pdf#page=14"))

    def test_finds_indirect_reading_and_title_variants_in_checked_ocr(self):
        source = Path.cwd() / "próba.pdf"
        pages = [(745, "", "", 0, None, "Połykam o Kasprowiczu wolno.", 94)]
        pattern = re.compile("Kasprowiczu")
        results = list(matches(source, pages, [("Tekst", READING), ("Wariant tytułu", pattern)]))
        self.assertEqual([(item[1], item[2], item[3]) for item in results],
                         [("Sygnał lektury", "OCR kontrolny", "Połykam"),
                          ("Wariant tytułu", "OCR kontrolny", "Kasprowiczu")])

    def test_candidates_never_infer_that_advice_is_a_confirmed_reading(self):
        pages = [(221, "Proszę przeczytać i napisać wrażenia.", "", 95, None, None, None)]
        result = list(matches(Path.cwd() / "próba.pdf", pages, [("Tekst", READING)]))
        self.assertEqual(result[0][1], "Sygnał lektury")
        self.assertEqual(result[0][4], "Proszę przeczytać i napisać wrażenia.")


if __name__ == "__main__":
    unittest.main()

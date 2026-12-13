import json
import unittest
from unittest.mock import call, patch

from app import csv_data, open_panel_and_guide, reymont_author
from research import clean_record, parse_response


class ResearchTest(unittest.TestCase):
    def setUp(self):
        self.record = {
            "title": "Tytuł",
            "author": "Autor",
            "quote": "Cytat",
            "source": "Gazeta",
            "location": "Strona 4",
            "url": "https://example.com/numer.pdf#page=4",
            "note": "",
        }

    def test_api_items_only_use_cited_urls_and_need_review(self):
        unsupported = {**self.record, "url": "https://example.com/inna-strona"}
        response = {
            "status": "completed",
            "output": [
                {"type": "web_search_call", "action": {
                    "sources": [{"url": "https://example.com/numer.pdf"}],
                }},
                {"type": "message", "content": [{
                    "type": "output_text",
                    "text": json.dumps({"records": [unsupported, self.record]}),
                }]},
            ],
        }
        self.assertEqual(parse_response(response), [{**self.record, "status": "candidate"}])

    def test_requires_exact_location_and_normal_web_address(self):
        for invalid in [{"location": " "}, {"url": "javascript:alert(1)"}, {"url": "https://a@b.pl/"}]:
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                clean_record({**self.record, **invalid})

    def test_csv_quotes_potential_formulas_before_excel_import(self):
        result = csv_data(["Cytat", "Strona"], [[" =1+1", 42]]).decode("utf-8-sig")
        self.assertIn("' =1+1;42", result)

    def test_reymont_author_matches_name_variants_and_coauthors(self):
        for author in ["Władysław Stanisław Reymont", "Wł. St. Rejment", "Reymont, W. S. (1867–1925)",
                       "Henryk Sienkiewicz i Władysław Reymont", "Reyment"]:
            with self.subTest(author=author):
                self.assertTrue(reymont_author(author))
        for author in [None, "", "Kazimierz Bukowski", "Aurelia Reymont", "Jan Reymontowski",
                       "Stanisław Wyspiański (czytał Reymont)"]:
            with self.subTest(author=author):
                self.assertFalse(reymont_author(author))

    @patch("app.webbrowser.open_new_tab")
    def test_launcher_opens_panel_and_guide(self, opening):
        open_panel_and_guide("http://127.0.0.1:8765/")
        self.assertEqual(opening.call_args_list, [
            call("http://127.0.0.1:8765/"), call("http://127.0.0.1:8765/instrukcja.html"),
        ])


if __name__ == "__main__":
    unittest.main()

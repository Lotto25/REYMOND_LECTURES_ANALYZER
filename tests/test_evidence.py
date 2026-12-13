import unittest
from pathlib import Path

import pymupdf

from evidence import (DECLARED, FAMILIAR, ONGOING, PART, PROBABLE, ReadingFinder,
                      reviewed_scope, same_passage)


def find(*texts, reader="Adam Mickiewicz", personal=True):
    pages = [(i, text, text, 94, None, text, 96) for i, text in enumerate(texts, 1)]
    review = {"evidence": [], "reader": reader if personal else ""}
    return ReadingFinder(None, pages, reader, review).find(Path.cwd(), pages)


class EvidenceTest(unittest.TestCase):
    def test_requires_reader_and_identified_writer(self):
        for phrase in ("Mam książkę. Czytam codziennie.", "Czytam w gazecie o Homerze.",
                       "Przeczytam Homera.", "Mickiewicz przeczyta Homera.", "Jutro będę czytał Homera.",
                       "Kolega czytał Homera.", "Dostałem Robinsona, dostałem Waltera Scotta.",
                       "Chciałbym przeczytać Homera.", "Proszę przeczytać Homera.",
                       "Nie czytałem Homera.", "Czy Mickiewicz czytał Homera?",
                       "Nie wiem, czy Mickiewicz czytał Homera.", "Czytam streszczenie Hamleta.",
                       "Kolega napisał: „Czytałem Homera”.", "Schück pisał: „Gdy czytam powieści Deleddy…”.",
                       "Czytałem recenzję o Homerze.", "Czytam „Niezidentyfikowaną opowieść”."):
            with self.subTest(phrase=phrase):
                self.assertEqual(find(phrase), [])
        self.assertEqual(find("Czytałem Homera.", personal=False), [])
        self.assertEqual(find("Listy do Adama Mickiewicza. Czytałem Homera.", personal=False), [])
        self.assertEqual(find("Mickiewicz czytał Homera.", reader="Maria Konopnicka", personal=False), [])

    def test_reader_scope_and_own_text(self):
        rows = find("Czytam swój wiersz „Do przyjaciela”.", "Czytałem Homera.",
                    "Kowalski pisze artykuł o mnie. Połknąłem go od razu.",
                    "Przyszły mi na myśl wiersze Konopnickiej.")
        self.assertEqual([(r[11], r[1]) for r in rows], [
            ("Adam Mickiewicz", ONGOING), ("Homer", DECLARED), ("Kowalski", PROBABLE),
            ("Maria Konopnicka", FAMILIAR)])
        self.assertFalse(rows[1][9])
        self.assertIn("Kowalski", rows[2][4])
        self.assertEqual(find("Czytam codziennie Komediantkę.", reader="Władysław Stanisław Reymont")[0][11],
                         "Władysław Stanisław Reymont")
        explicit = find("Mickiewicz czytał powieść Henryka Sienkiewicza.", personal=False)
        self.assertEqual(explicit[0][11], "Henryk Sienkiewicz")
        self.assertEqual(find("Mickiewicz czytał książkę autorstwa Marii Maj.", personal=False)[0][11], "Marii Maj")

    def test_note_and_page_boundary(self):
        rows = find("Czytałem w „Wieku” początek pamiętnika Rossiego 12: co za język.",
                    "12 Ernesto Rossi (1827-1896) – aktor. Fragmenty zatytułowane Z pamiętników Ernesta Rossi, drukował Wiek.")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][1], PART)
        self.assertEqual(rows[0][9:], ["Z pamiętników Ernesta Rossi", "Przypis 12, PDF 2", "Ernesto Rossi"])
        self.assertEqual(find("Czytałem fragment", "Hamleta.")[0][11], "William Shakespeare")

    def test_review_and_duplicate_passage(self):
        self.assertIsNone(reviewed_scope("Walter Scott", "Wzmianka — otrzymał książkę"))
        self.assertIsNone(reviewed_scope("Stanisław Wyspiański", "Lektura streszczeń prasowych"))
        self.assertIsNone(reviewed_scope("", "Potwierdzona lektura"))
        self.assertEqual(reviewed_scope("Jan Nowak", "Cytat — zakres lektury nieustalony"), FAMILIAR)
        self.assertTrue(same_passage("Wyzwolenie czytałem. Pani wie, jak bardzo cenię Wyspiańskiego",
                                     "Wyzwolenie czytałem. Pani wie, jak bardzo cenię Wyspiańskiego, ale…"))
        self.assertFalse(same_passage("Czytałem wczoraj Homera.", "Czytałem dzisiaj Homera."))

    def test_only_attributed_body_is_evidence(self):
        with pymupdf.open() as pdf:
            pdf.new_page()
            page = pdf.new_page()
            page.insert_font(fontname="TestBody", fontbuffer=pymupdf.Font("tiro").buffer)
            page.insert_text((40, 100), "Czytałem wczoraj Homera. Zapis dotyczy mojej lektury.",
                             fontname="TestBody", fontsize=11)
            for y in range(125, 250, 15):
                page.insert_text((40, y), "Dłuższy fragment tekstu głównego służy wyznaczeniu rozmiaru pisma.",
                                 fontname="TestBody", fontsize=11)
            page.insert_text((40, 270), "Nie czytałem wczoraj Wergiliusza.", fontname="TestBody", fontsize=11)
            page.insert_text((40, 290), "Powiedział: „Czytałem wczoraj Horacego”.", fontname="TestBody", fontsize=11)
            page.insert_text((40, 310), "Znajomy mój, przeczytawszy w gazecie relację o Homerze, wyszedł.",
                             fontname="TestBody", fontsize=11)
            page.insert_text((40, 700), "Czytałem wczoraj Sienkiewicza. Głos innej osoby.",
                             fontname="TestBody", fontsize=9)
            pages = [(1, "", "Adam Mickiewicz Dziennik osobisty", 98, None, None, None),
                     (2, "", page.get_text(), 98, None, None, None)]
            finder = ReadingFinder(pdf, pages, "Adam Mickiewicz", {"evidence": []})
            rows = finder.find(Path.cwd(), pages)
            self.assertEqual([(row[0], row[11]) for row in rows], [(2, "Homer")])

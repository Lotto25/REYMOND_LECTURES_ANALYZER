import re
import unittest

import pymupdf

from evidence import EvidenceRanker, reading_object


class EvidenceTest(unittest.TestCase):
    def test_extracts_the_subject_without_guessing_a_full_title(self):
        self.assertEqual(reading_object("", "w „Wieku” początek pamiętnika Rossiego 12: co za język"),
                         ("początek pamiętnika Rossiego (w „Wieku”)", "Przedmiot wzmianki w zapisie"))
        self.assertEqual(reading_object("", "wczoraj tego słodkiego kłamcę, jak nazywa śty Augustyn Homera 56 ––"),
                         ("Homera", "Autor tekstu · tytuł nieustalony"))
        self.assertEqual(reading_object("", "powieści Deleddy. Po lekturze dzieła Reymonta")[0],
                         "powieści Deleddy")
        self.assertEqual(reading_object("O Krzyżakach nie mogę nic mówić, bo ", "numer pierwszy",
                                        re.compile(r"\bKrzyżak\w+\b", re.I))[0], "Krzyżakach")
        self.assertEqual(reading_object("Czy Frankowie są w Krakowie? Wyzwolenie ", ". Pani wie, jak go cenię.",
                                        re.compile(r"\bWyzwoleni\w*\b", re.I))[0], "Wyzwolenie")
        self.assertEqual(reading_object("", "je jednym mgnieniem oka i wypisuję dosłownie: „Proszę być zdrowym”"),
                         ("", ""))

    def test_strong_only_for_attributed_reading_in_body(self):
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
            page.insert_text((40, 700), "Czytałem wczoraj Goethego. Głos innej osoby.",
                             fontname="TestBody", fontsize=9)
            pages = [(1, "", "Adam Mickiewicz\nDziennik osobisty")]
            ranker = EvidenceRanker(pdf, pages, "Adam Mickiewicz")

            def score(phrase, term="Czytałem"):
                return ranker.assess((2, "Sygnał lektury", "Warstwa PDF", term, phrase))[0]

            self.assertGreaterEqual(score("Czytałem wczoraj Homera. Zapis dotyczy mojej lektury."), 85)
            self.assertLess(score("Czytałem wczoraj Goethego. Głos innej osoby."), 50)
            self.assertLess(score("Nie czytałem wczoraj Wergiliusza."), 50)
            self.assertLess(score("Powiedział: „Czytałem wczoraj Horacego”."), 50)
            self.assertLess(score("Znajomy mój, przeczytawszy w gazecie relację o Homerze, wyszedł.", "przeczytawszy"), 50)

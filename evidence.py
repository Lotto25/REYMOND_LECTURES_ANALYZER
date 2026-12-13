"""Heurystyczna ocena siły tropów lekturowych. Wynik nie jest prawdopodobieństwem statystycznym."""

import re
from collections import Counter
from statistics import median
from unicodedata import normalize

import pymupdf


PAST_READING = re.compile(r"\b(?:czytałem|czytałam|przeczytałem|przeczytałam|przeglądałem|przeglądałam|pochłonąłem|pochłonęłam)\b", re.I)
PRESENT_READING = re.compile(r"\b(?:czytam|czytuję|przeczytawszy|przejrzałem|przejrzałam)\b", re.I)
DECLARATION = re.compile(f"{PAST_READING.pattern}|{PRESENT_READING.pattern}", re.I)
NEGATION = re.compile(r"\b(?:nie|nigdy nie)(?:\s+\w+){0,2}\s*$", re.I)
OWN_OR_PRIVATE = re.compile(r"\b(?:własn\w*|swo(?:j|i)\w*|moich|tych rupieci|czytam w wielu miejscach)\b", re.I)
OTHER_READER = re.compile(r"\b(?:znajom\w+|koleg\w+)\s+m[oó]j\b", re.I)
NAMED_OBJECT = re.compile(r'[„«“"]\w|\b[A-ZĄĆĘŁŃÓŚŹŻ][a-ząćęłńóśźż]{2,}\b')
AUTHOR_GENRE = re.compile(r"\b(?:dziennik\w*|pamiętnik\w*|wspomnie\w*|korespondencj\w*|listy)\b", re.I)


def words(text):
    text = normalize("NFC", text).casefold()
    text = re.sub(r"(?<=\w)[-\u00ad][ \t]*\r?\n[ \t]*(?=\w)", "", text)
    return " ".join(re.findall(r"[^\W\d_]+", text))


def text_blocks(page):
    flags = pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_IMAGES
    blocks = page.get_text("dict", flags=flags)["blocks"]
    for block in blocks:
        if block["type"] != 0:
            continue
        yield [line["spans"] for line in block["lines"]]


def body_size(document):
    sizes = []
    for number in range(min(len(document), 30)):
        page = document[number]
        distribution = Counter()
        for block in text_blocks(page):
            for line in block:
                for span in line:
                    distribution[round(span["size"] * 2) / 2] += sum(c.isalpha() for c in span["text"])
        total = sum(distribution.values())
        if total >= 400:
            substantial = [size for size, count in distribution.items() if count >= total * .25]
            if substantial:
                sizes.append(max(substantial))
    return median(sizes) if sizes else None


class EvidenceRanker:
    def __init__(self, document, pages, author):
        self.document = document
        self.body_size = body_size(document) if document else None
        name = words(author)
        self.authored_notes = len(name.split()) >= 2 and any(
            name in words(embedded or ocr) and AUTHOR_GENRE.search(embedded or ocr)
            for _, ocr, embedded, *_ in pages[:5]
        )
        self._body_cache = {}

    def body(self, page):
        if page not in self._body_cache:
            self._body_cache[page] = ["\n".join("".join(span["text"] for span in line
                                                        if span["size"] >= self.body_size * .92)
                                              for line in block)
                                      for block in text_blocks(self.document[page - 1])]
        return self._body_cache[page]

    def classify_location(self, page, declaration, after):
        if not self.body_size:
            return "unknown"
        prefix = words(declaration + " " + after).split()[:5]
        if len(prefix) < 3:
            return "unknown"
        for block in self.body(page):
            for anchor in DECLARATION.finditer(block):
                needle = " ".join(prefix)
                if not words(block[anchor.start():]).startswith(needle):
                    continue
                before = block[:anchor.start()]
                in_quote = before.count("„") > before.count("”") or before.count("«") > before.count("»")
                return "quote" if in_quote else "body"
        return "unmatched"

    def assess(self, candidate):
        page, category, _, term, excerpt, *_ = candidate
        if category.startswith("Możliwy tytuł"):
            matches = list(DECLARATION.finditer(excerpt))
            match = next((hit for hit in matches if words(term) in words(excerpt[hit.end():hit.end() + 85])), None)
        elif DECLARATION.fullmatch(term):
            match = re.search(rf"\b{re.escape(term)}\b", excerpt, re.I)
        else:
            match = None
        if not match:
            return (38, "Możliwa nazwa utworu. Trzeba ustalić, kto i w jakiej sytuacji czytał.") if category.startswith("Możliwy tytuł") else (
                24, "Wzmianka słowna. Zasady wyszukiwania nie znalazły tu wyraźnej deklaracji lektury.")

        before = excerpt[max(0, match.start() - 70):match.start()]
        after = re.split(r"(?<=[.!?;])\s", excerpt[match.end():match.end() + 130], maxsplit=1)[0]
        if NEGATION.search(before):
            return 15, "Deklaracja jest poprzedzona zaprzeczeniem."
        if match.group().casefold() == "przeczytawszy" and OTHER_READER.search(before):
            return 25, "W zdaniu czytająca osoba jest opisana jako znajomy lub kolega narratora."
        location = self.classify_location(page, match.group(), after)
        if location == "quote":
            return 32, "Słowa o czytaniu występują w cytowanej wypowiedzi. Sprawdź mówiącego."
        if location == "unmatched":
            return 39, "Deklaracji nie udało się powiązać z głównym tekstem strony. Sprawdź przypisy i OCR."
        if OWN_OR_PRIVATE.search(match.group() + after):
            return 52, "Czytanie może dotyczyć własnego tekstu lub innego materiału bez określonego tytułu."
        omitted_object = re.match(r"\s+(?:je|go|ją|to)\b", after, re.I)
        identified = not omitted_object and bool(NAMED_OBJECT.search(after.split(":", 1)[0]))
        if self.authored_notes and location == "body" and PAST_READING.fullmatch(match.group()) and identified:
            return 92, "Wyraźna deklaracja w zapiskach badanego autora. Fragment wskazuje nazwę lub autora, a zakres wymaga kontroli."
        if self.authored_notes and location == "body" and identified:
            return 74, "Sygnał w zapiskach badanego autora. Sprawdź rodzaj wzmianki i zakres lektury."
        if self.authored_notes and location == "body":
            return 63, "Sygnał w zapiskach badanego autora. Fragment nie wskazuje pewnie czytanego tekstu."
        return 63, "Jest deklaracja czytania. Przed potwierdzeniem ustal czytającego na stronie źródłowej."

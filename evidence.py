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
AUTHOR_GENRE = re.compile(r"\b(?:dziennik\w*|pamiętnik\w*|wspomnie\w*|korespondencj\w*|listy)\b", re.I)
READING_CUE = re.compile(r"\b(?:czyta\w*|przeczyta\w*|przejrza\w*|przegląda\w*)\b", re.I)
PERIODICAL = re.compile(r'^w\s+[„«“"]([^”»"]+)[”»"]\s*', re.I)
QUOTED_OBJECT = re.compile(r'^[„«“"]([^”»"]+)[”»"]')
AUTHOR_REFERENCE = re.compile(r"\bjak\s+(?:nazywa|nazwał|określa)\s+([^.!?;:–—,)]+)", re.I)
PROPER_NAME = re.compile(r"\b[A-ZĄĆĘŁŃÓŚŹŻ][a-ząćęłńóśźż]{2,}\b")
TEXT_OBJECT = re.compile(
    r"^(?:(?:początek|fragment|pierwszy odcinek|pierwszy tom|całość)\s+)?"
    r"(?:pamiętnik\w*|katalog\w*|powieś[ćc]\w*|recenzj\w*|artykuł\w*|wiersz\w*|dziennik\w*|rękopis\w*)"
    r"\s+[^.!?;:–—,)+]+", re.I,
)
READING_ADVERBS = re.compile(r"^(?:(?:wczoraj|dzisiaj|dziś|nadto|właśnie|już|ponownie)\s+)+", re.I)
INDIRECT_OBJECT = re.compile(r"^(?:je|go|ją|to|tego|tych|aby|żeby)\b", re.I)
END_NOTE = re.compile(r'\s+\d{1,3}\s*[”»"*]*$|[\s”»"*]+$')


def reading_object(before, after, known_titles=None):
    text = READING_ADVERBS.sub("", after.strip())
    if not text:
        return "", ""
    if hint := AUTHOR_REFERENCE.search(text):
        names = PROPER_NAME.findall(hint.group(1))
        if len(names) >= 2:
            return names[-1], "Autor tekstu · tytuł nieustalony"

    periodical = PERIODICAL.match(text)
    if periodical:
        text = text[periodical.end():]
    if phrase := TEXT_OBJECT.match(text):
        target = END_NOTE.sub("", phrase[0]).strip()
        if 2 <= len(target.split()) <= 12:
            if periodical:
                target += f' (w „{periodical[1]}”)'
            return target, "Przedmiot wzmianki w zapisie"
    if periodical:
        return periodical[1], "Pismo · tytuł tekstu nieustalony"

    if known_titles is not None:
        hit = known_titles.search(text)
        if hit and hit.start() < 45:
            return hit[0], "Tytuł wymieniony w tekście"
        nearby = re.split(r"(?<=[.!?;])\s", before)[-1]
        hit = next((match for match in known_titles.finditer(nearby)
                    if re.search(r"\bo\s*$", nearby[:match.start()], re.I)
                    or re.fullmatch(r"\s*(?:\d{1,3})?\s*", nearby[match.end():])), None)
        if hit:
            return hit[0], "Tytuł wymieniony w kontekście"

    if quote := QUOTED_OBJECT.match(text):
        if len(quote[1].split()) <= 9:
            return quote[1], "Możliwy tytuł lub nazwa"
    text = re.sub(r"^w wielu miejscach:\s*", "", text, flags=re.I)
    if not INDIRECT_OBJECT.match(text):
        short = END_NOTE.sub("", re.split(r"[.!?;:–—,)]", text, maxsplit=1)[0]).strip()
        if len(short.split()) <= 4 and PROPER_NAME.match(short):
            return short, "Możliwy tytuł lub autor"
    return "", ""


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
    def __init__(self, document, pages, author, known_titles=None):
        self.document = document
        self.known_titles = known_titles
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
        if category == "Wariant tytułu":
            return 38, "Tytuł występuje w tekście. Ustal, czy wzmianka potwierdza lekturę.", term, "Wariant tytułu"

        if category.startswith("Możliwy tytuł"):
            matches = list(DECLARATION.finditer(excerpt))
            match = next((hit for hit in matches if words(term) in words(excerpt[hit.end():hit.end() + 85])), None)
        elif DECLARATION.fullmatch(term):
            match = re.search(rf"\b{re.escape(term)}\b", excerpt, re.I)
        else:
            match = None
        if not match:
            if category.startswith("Możliwy tytuł"):
                return 38, "Możliwa nazwa utworu. Ustal, kto i w jakiej sytuacji czytał.", term, "Możliwa nazwa"
            cue = re.search(rf"\b{re.escape(term)}\b", excerpt, re.I) if READING_CUE.fullmatch(term) else None
            target = reading_object(excerpt[:cue.start()], excerpt[cue.end():cue.end() + 130], self.known_titles) if cue else ("", "")
            return 24, "Sygnał w tekście. Ustal, czy fragment potwierdza lekturę.", *target

        before = excerpt[max(0, match.start() - 70):match.start()]
        after = re.split(r"(?<=[.!?;])\s", excerpt[match.end():match.end() + 130], maxsplit=1)[0]
        target = reading_object(before, after, self.known_titles)
        if not target[0] and category.startswith("Możliwy tytuł"):
            target = term, "Możliwa nazwa"

        score, reason = self.score(page, match.group(), before, after, bool(target[0]))
        return score, reason, *target

    def score(self, page, declaration, before, after, identified):
        if NEGATION.search(before):
            return 15, "Deklaracja jest poprzedzona zaprzeczeniem."
        if declaration.casefold() == "przeczytawszy" and OTHER_READER.search(before):
            return 25, "W zdaniu czytająca osoba jest opisana jako znajomy lub kolega narratora."
        location = self.classify_location(page, declaration, after)
        if location == "quote":
            return 32, "Słowa o czytaniu występują w cytowanej wypowiedzi. Sprawdź mówiącego."
        if location == "unmatched":
            return 39, "Deklaracji nie udało się powiązać z głównym tekstem strony. Sprawdź przypisy i OCR."
        if OWN_OR_PRIVATE.search(declaration + after):
            return 52, "Czytanie może dotyczyć własnego tekstu lub innego materiału bez określonego tytułu."
        if self.authored_notes and location == "body" and PAST_READING.fullmatch(declaration) and identified:
            return 92, "Wyraźna deklaracja w zapiskach badanego autora. Fragment wskazuje nazwę lub autora, a zakres wymaga kontroli."
        if self.authored_notes and location == "body" and identified:
            return 74, "Sygnał w zapiskach badanego autora. Sprawdź rodzaj wzmianki i zakres lektury."
        if self.authored_notes and location == "body":
            return 63, "Sygnał w zapiskach badanego autora. Fragment nie wskazuje pewnie czytanego tekstu."
        return 63, "Jest deklaracja czytania. Przed potwierdzeniem ustal czytającego na stronie źródłowej."

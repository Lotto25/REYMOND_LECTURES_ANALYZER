"""Świadectwa lektury. Osobno ustalamy czytelnika, tekst, autora i zakres."""

import re
from collections import Counter
from difflib import SequenceMatcher
from statistics import median
from unicodedata import normalize

import pymupdf


REPORT_VERSION = 3
DECLARED = "Deklaracja lektury"
PART = "Przeczytany fragment"
ONGOING = "Lektura w toku"
PROBABLE = "Lektura prawdopodobna"
FAMILIAR = "Znajomość fragmentu"
SCOPES = (DECLARED, PART, ONGOING, PROBABLE, FAMILIAR)
UNKNOWN_TITLE = "Tytuł nieustalony"


def named_author(name):
    if not name or not isinstance(name, str):
        return False
    return words(name) not in {"", "anonim", "nieznany", "autor nieznany", "nieustalony",
                               "autor nieustalony", "brak", "brak autora", "autor anonimowy", "nn", "n n"}


def reviewed_scope(name, status):
    if not named_author(name):
        return None
    if status in SCOPES:
        return status
    if status.startswith(("Cytat", "Znajomość")):
        return FAMILIAR
    if status.startswith(("Szczegółowa ocena", "Otrzymanie i ocena", "Wzmianka o lekturach",
                          "Lektura według przypisu")):
        return PROBABLE
    if "w toku" in status:
        return ONGOING
    if "fragment" in status.casefold() or status.startswith("Tom "):
        return PART
    if status.startswith(("Potwierdzona lektura", "Lektura własnego utworu")):
        return DECLARED
    return None


def normalized(text):
    text = re.sub(r"(?<=\w)[-\u00ad][ \t]*(?:\r?\n[ \t]*)+(?=\w)", "", text)
    return " ".join(normalize("NFC", text).split())


def words(text):
    return " ".join(re.findall(r"[^\W\d_]+", normalized(text).casefold()))


def same_passage(first, second):
    left, right = sorted((words(first), words(second)), key=len)
    if not left:
        return False
    if left == right or (len(left.split()) >= 5 and f" {left} " in f" {right} "):
        return True
    if len(left.split()) < 7:
        return False
    return SequenceMatcher(None, left, right, autojunk=False).ratio() >= .91


# Odmiany nazw osobowych służą wyłącznie do identyfikacji autora w zdaniu o lekturze.
AUTHOR_FORMS = {
    "Homer": ("Homera",),
    "Maria Konopnicka": ("Konopnickiej", "M. Konopnicka", "Konopnicka"),
    "William Shakespeare": ("Szekspira", "Shakespeare'a", "Szekspir", "Shakespeare"),
    "Johann Wolfgang Goethe": ("Goethego", "Goethe", "Johann Wolfgang von Goethe"),
    "Henryk Sienkiewicz": ("Sienkiewicza", "Sienkiewicz"),
    "Adam Mickiewicz": ("Mickiewicza", "Mickiewicz"),
    "Juliusz Słowacki": ("Słowackiego", "Słowacki"),
    "Stanisław Wyspiański": ("Wyspiańskiego", "Wyspiański"),
    "Władysław Stanisław Reymont": ("Reymonta", "Reymont", "W. S. Reymont", "Władysław Reymont",
                                  "Władysława Stanisława Reymonta"),
    "Zygmunt Krasiński": ("Krasińskiego", "Krasiński"),
    "Giacomo Leopardi": ("Leopardiego", "G. Leopardi", "Leopardi"),
    "Augustyn": ("śty Augustyn", "św. Augustyn", "św. Augustyna"),
    "Piotr Skarga": ("Skargi", "Skarga"),
    "Grazia Deledda": ("Deleddy", "Grazii Deleddy"),
    "Walter Scott": ("Waltera Scotta",),
    "Victor Hugo": ("Victora Hugo", "V. Hugo"),
    "Honoré de Balzac": ("Balzaka", "Balzac"),
    "Fiodor Dostojewski": ("Dostojewskiego", "Dostojewski"),
    "Lew Tołstoj": ("Tołstoja", "Tołstoj"),
    "Bolesław Prus": ("Prusa", "Bolesława Prusa"),
    "Eliza Orzeszkowa": ("Orzeszkowej", "Elizy Orzeszkowej"),
    "Stefan Żeromski": ("Żeromskiego", "Żeromski"),
}
ALIASES = {words(alias): author for author, forms in AUTHOR_FORMS.items() for alias in (author, *forms)}


def canonical_name(name):
    return ALIASES.get(words(name), name.strip())


# Tytuły o wielu autorach wymagają dodatkowego wskazania w źródle.
WORKS = (
    (r"Iliad[ęeaąy]", "Iliada", "Homer"),
    (r"Odysej[ęeaąi]", "Odyseja", "Homer"),
    (r"Hamlet(?:a|em|owi)?", "Hamlet", "William Shakespeare"),
    (r"Pan(?:a|em)? Tadeusz(?:a|em)?", "Pan Tadeusz", "Adam Mickiewicz"),
    (r"Dziad(?:y|ów)", "Dziady", "Adam Mickiewicz"),
    (r"Lill[ęae] Wened[ęae]", "Lilla Weneda", "Juliusz Słowacki"),
    (r"Krzyżak(?:ów|ach)|Krzyżacy", "Krzyżacy", "Henryk Sienkiewicz"),
    (r"Komediantk[ęaei]", "Komediantka", "Władysław Stanisław Reymont"),
    (r"Chłop(?:ów|i)", "Chłopi", "Władysław Stanisław Reymont"),
    (r"Wyzwoleni[ae]", "Wyzwolenie", "Stanisław Wyspiański"),
    (r"(?:w )?[Żż]ywot(?:y|ach) świętych Skargi", "Żywoty świętych", "Piotr Skarga"),
)
TITLE_PATTERNS = [(re.compile(rf"(?:{pattern})\b"), title, author) for pattern, title, author in WORKS]
FIRST_PERSON = (r"(?:(?:prze)?czytał[ea]m|czytam|czytywa[łl][ea]m|czytuję|(?:roz|za)czytywał[ea]m się|"
                r"przejrzał[ea]m|pochłon[ąę]ł[ea]m|połkn[ąę]ł[ea]m|połykam|j['’]ai lu|ich las|i (?:have )?read)")
THIRD_PERSON = r"(?:(?:prze)?czytał[ao]?|czyta|czytywał[ao]?|(?:roz|za)czytywał[ao]? się|czytuje)"
READING_VERB = re.compile(rf"\b(?:(?P<first>{FIRST_PERSON})|{THIRD_PERSON})\b", re.I)
RECOLLECTION = re.compile(
    r"\b(?i:przyszł(?:y|a|o) mi na myśl|przypomniał(?:em|am) sobie|cytuję|przytaczam)\b"
    r"[^.!?;:]{0,75}?\b(?i:wiersz\w*|utwory|powieści)\s+(?P<name>[A-ZĄĆĘŁŃÓŚŹŻ][a-ząćęłńóśźż]{3,})\b"
)
REJECT_BEFORE = re.compile(
    r"\b(?:nie|nigdy nie|czy|gdyby|jeśliby|jakby|może|podobno|rzekomo|aby|żeby|chciałbym|"
    r"miał(?:a|em)?|będę|będzie|jutro|zamierzał|zamierzam|chyba|oby|o ile|nie wiem czy)(?:\s+\w+){0,3}\s*$", re.I)
PERSONAL_GENRE = re.compile(r"\b(?:dziennik(?:i)?|pamiętnik(?:i)?|wspomnienia|korespondencja|listy)\b", re.I)
GENRE = r"(?:pamiętnik\w*|powieś[ćc]\w*|recenzj\w*|artykuł\w*|wiersz\w*|dziennik\w*|opowiada(?:nie|nia|ń)|utw[oó]r\w*|dzieł\w*|poezj\w*|proz[ęya]|książk\w*|dramat\w*)"
NAME = r"[A-ZĄĆĘŁŃÓŚŹŻÉ][^\W\d_]*(?:[-’'][^\W\d_]+)*"
ARTICLE = re.compile(rf"\b({NAME})\s+(?:w\s+[„«\"][^”»\"]+[”»\"]\s+)?(?:pisze|napisał[ao]?)\s+(?:\w+ )?(?:artykuł|recenzję|tekst)\b")
QUOTED = re.compile(r'[„«"]([^”»"]{2,110})[”»"]')
NOTE_REF = re.compile(r"(?<!\d)(\d{1,3})(?=\s*[.:,;–—]|$)")
SPEAKER = re.compile(rf"\b({NAME})\s+(?:pisał[ao]?|napisał[ao]?|mówił[ao]?|wspominał[ao]?|powiedział[ao]?|wyznał[ao]?|zanotował[ao]?)\s*[:,]?\s*[„«\"]?\s*$")
ADVERBS = re.compile(r"^(?:(?:wczoraj|teraz|dzisiaj|dziś|nadto|właśnie|już|cał[ąye]|ponownie|sobie|codziennie|uważnie|ostatnio|często|z zachwytem|w nocy|wtedy|wieczorem)\s+)+", re.I)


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



def attributed_name(raw, notes):
    """Wykorzystaj pełną formę z biogramu lub podpisu powiązanego przypisu."""
    name = words(raw)
    if name in ALIASES:
        return ALIASES[name]
    endings = {name, re.sub(r"(?:ego|owi|a|u|y)$", "", name), re.sub(r"iej$", "a", name)}
    if name.endswith("iego"):
        endings.add(name[:-3])
    matches = set()
    for entry in re.finditer(rf"(?:^|\d\s+|\b(?:autor|autorka):\s*)({NAME}|[A-Z]\.)\s+({NAME})(?=\s*\(\d{{4}}|,| –)", notes):
        if entry[2].casefold() in endings:
            matches.add(canonical_name(f"{entry[1]} {entry[2]}"))
    if len(matches) == 1:
        return matches.pop()
    return ""


def connected_note(phrase, page, pages):
    if first_ref := re.search(r"\)\s+(\d{1,3})\s+[A-ZĄĆĘŁŃÓŚŹŻ]", phrase):
        phrase = first_ref[1]
    for ref in NOTE_REF.finditer(phrase):
        hits = []
        for number in (page, page + 1):
            text = pages.get(number, "")
            for match in re.finditer(rf"(?<!\w){ref[1]}\s+(?=[A-ZĄĆĘŁŃÓŚŹŻ])", text):
                note = re.split(rf"\s+{int(ref[1])+1}\s+(?=[A-ZĄĆĘŁŃÓŚŹŻ])", text[match.end():], 1)[0]
                hits.append((note[:950], f"Przypis {ref[1]}, PDF {number}"))
        if hits:
            return next((hit for hit in hits if hit[0].startswith(("Cytat ", "Niedokładny cytat "))), hits[0])
    return "", ""


def note_title(note):
    for pattern in (r"\bzatytułowane?\s+([^,;]{2,100})[,;]", r"\bpt\.\s+(.{2,90}?)(?: i w |[.,;])",
                    r"\b[Bb]yła to (recenzja [^(\n]{3,88})\s*\("):
        if hit := re.search(pattern, note):
            return hit[1].strip()
    return ""


def resolved_object(before, after, notes, reader, names):
    """Zwróć nazwę autora, tytuł i podstawę identyfikacji, jeśli wynika z dopełnienia."""
    text = ADVERBS.sub("", after.strip())
    text = re.sub(r'^w [„«"][^”»"]+[”»"]\s+', "", text)
    text = re.sub(r"^(?:początek|fragment|pierwszy odcinek|pierwszy tom|całość|ustęp z)\s+", "", text)
    if re.match(r"(?:streszczeni|o\s|recenzję (?:o|z)\s|tytuł|napis|w wielu miejscach|omówienie|opis )", text, re.I):
        return None
    if person := re.match(rf"tego\s+[^.!?]{{1,70}}, jak nazywa\s+(?:śty\s+|św\. )?{NAME} ({NAME})\b", text):
        name = attributed_name(person[1], notes)
        if name:
            return name, "", "Nazwisko występuje w opisie czytanego autora."
    if re.match(r"(?:ją|go|je|od razu|natychmiast)\b", text, re.I):
        prior = list(ARTICLE.finditer(before[-280:]))
        if len(prior) == 1:
            writer = prior[0][1]
            author = names.get(writer) or attributed_name(writer, notes) or writer
            return author, note_title(notes), "Autor artykułu jest wskazany przed opisem lektury."
        previous = [(title, writer) for pattern, title, writer in TITLE_PATTERNS if pattern.search(before[-500:])]
        if len(previous) == 1 and not re.search(r"\b(?:książkę|inny|inną|potem|następnie)\b", before[-100:], re.I):
            return previous[0][1], previous[0][0], "Wcześniejszy kontekst wskazuje tytuł."
        return None
    title_at_end = re.search(r'(?:^|[.!?]\s+|rękopis\s+)[„«"]?([^.!?]{2,60}?)[”»"]?,?\s*$', before)
    title = QUOTED.match(text)
    # Atrybucja z tego samego zdania ma pierwszeństwo przed katalogiem.
    if title:
        following = text[title.end():].lstrip()
        if explicit := read_name(following, notes, names):
            return explicit, title[1], "Autor podany bezpośrednio po tytule."
    if own := re.match(rf"(?i:(?:swój|swoją|swoje|moją|mój|moje|własną|własny|własne)\s+{GENRE})\s*", text):
        label = QUOTED.match(text[own.end():])
        return reader, label[1] if label else "", "Autor określa utwór jako własny."
    for pattern, label, author in TITLE_PATTERNS:
        if re.search(r"numer pierwszy|pierwszy odcinek", text) and re.search(rf"\bO {pattern.pattern}\s", before):
            return author, label, "Autor mówi, że przeczytał pierwszy odcinek wymienionego utworu."
        target = title[1] if title else text
        if pattern.match(target) and (not title or pattern.fullmatch(target)):
            return author, label, "Autor według słownika tytułów. Sprawdź identyfikację w źródle."
        if title_at_end and pattern.fullmatch(title_at_end[1].strip()):
            return author, label, "Tytuł poprzedza deklarację lektury. Autor według słownika tytułów."
    by_author = re.sub(rf"^(?:w\s+)?{GENRE}\s+", "", text, flags=re.I)
    author = read_name(by_author, notes, names)
    if author:
        return author, note_title(notes), "Autor wskazany bezpośrednio przy określeniu lektury."
    return None


def read_name(text, notes, names):
    if match := re.match(rf"(?:(?:autorstwa|pióra)\s+)?({NAME})(?:\s+({NAME}))?(?:\s+({NAME}))?", text):
        if match[3] and words(" ".join(match.groups())) in ALIASES:
            return ALIASES[words(" ".join(match.groups()))]
        if match[2]:
            full = words(f"{match[1]} {match[2]}")
            if full in ALIASES:
                return ALIASES[full]
            person = attributed_name(match[2], notes) or names.get(match[2])
            if person and words(person).split()[0].rstrip("a") == words(match[1]).rstrip("a"):
                return person
            if text.startswith(("autorstwa ", "pióra ")):
                return f"{match[1]} {match[2]}"
        return attributed_name(match[1], notes) or names.get(match[1])
    return ""


def quoted(before):
    return (before.rfind("„") > before.rfind("”") or before.rfind("«") > before.rfind("»")
            or before.count('"') % 2 == 1)


def excerpt(text, start, end):
    boundary = text.rfind(". ", 0, start)
    first = max(boundary + 2 if boundary >= 0 else 0, start - 150)
    return (text[first:end] + text[end:end + 180].split(". ", 1)[0]).strip()


def personal_names(pages):
    """Rozwiń nazwisko tylko wtedy, gdy w biogramach ma jedno rozwinięcie."""
    names = {}
    pattern = re.compile(rf"(?:^|\d\s+)({NAME})\s+({NAME})\s+\((?:ur\. )?\d{{4}}[-–)]")
    for text in pages:
        for match in pattern.finditer(text):
            first, last = match.groups()
            name = f"{first} {last}"
            for form in (last, last + "a", last + "ego"):
                names.setdefault(form, set()).add(name)
    return {form: next(iter(matches)) for form, matches in names.items() if len(matches) == 1}


class ReadingFinder:
    def __init__(self, document, pages, reader, review):
        self.document = document
        self.reader = reader
        self.surname = reader.split()[-1]
        self.subject = re.compile(rf"\b{re.escape(self.surname)}\s+(?:(?:wtedy|często|chętnie|właśnie|już|także|w młodości)\s+)*$", re.I)
        self.pages = {n: normalized(embedded or ocr) for n, ocr, embedded, *_ in pages}
        self.reviewed = review["evidence"]
        self.names = personal_names(self.pages.values())
        self.personal = review.get("reader") == reader or any(
            self.personal_header(page[:380]) for page in list(self.pages.values())[:5]
        )
        self.body_size = body_size(document) if document and self.personal else None
        self.body_cache = {}

    def personal_header(self, heading):
        if not PERSONAL_GENRE.search(heading):
            return False
        if re.search(rf"\b{re.escape(self.reader)}\s+(?:dziennik|pamiętnik|wspomnienia|korespondencja|listy)\b",
                     heading, re.I):
            return True
        stem = re.escape(self.surname.removesuffix("i").removesuffix("a"))
        return bool(re.search(rf"\b(?:dziennik|pamiętnik|wspomnienia|korespondencja|listy)\s+(?!do\b|o\b|z\b)"
                              rf"(?:{NAME}\s+){{0,2}}{stem}(?:a|i|iego|iej|ej|y)?\b", heading, re.I))

    def in_body(self, page, text, start):
        if not self.body_size:
            return True
        if page not in self.body_cache:
            lines = ("".join(span["text"] for span in line if span["size"] >= self.body_size * .92)
                     for block in text_blocks(self.document[page - 1]) for line in block)
            body = words("\n".join(lines))
            self.body_cache[page] = body if body or self.document[page - 1].get_text().strip() else None
        if self.body_cache[page] is None:
            return True
        anchor = words(text[start:start + 90]).split()[:4]
        return len(anchor) >= 2 and " ".join(anchor) in self.body_cache[page]

    def speaker(self, page, text, start, first):
        before = text[:start]
        if REJECT_BEFORE.search(before[-80:]) or re.match(r"[^.!?]{0,80}\?", text[start:]):
            return ""
        if not first:
            if self.subject.search(before[-100:]) and not re.search(
                    rf"\b(?:czy|podobno|może|gdyby|rzekomo|jakoby)\s+{re.escape(self.surname)}\s*$", before, re.I):
                return f"Zdanie wskazuje czytelnika ({self.surname})."
            return ""
        if speaker := SPEAKER.search(before[-100:]):
            return "Podpisana wypowiedź badanego autora." if speaker[1] == self.surname else ""
        if not self.personal or quoted(before) or not self.in_body(page, text, start):
            return ""
        if re.search(r"\b(?:pisał|powiedział|wyznał|opowiadał|odpowiedział|mówił)[ao]?\s*:\s*$", before, re.I):
            return ""
        if re.search(r"\b(?:postać|bohater|scena \d+|dialog|odpowiada|wykrzykuje|woła)\b", before[-240:], re.I):
            return ""
        return "Pierwsza osoba w zapiskach badanego autora."

    def declarations(self, page, text):
        for verb in READING_VERB.finditer(text):
            start = verb.start()
            speaker = self.speaker(page, text, start, verb["first"])
            if not speaker:
                continue
            before = text[max(0, start - 520):start]
            tail = text[verb.end():verb.end()+180]
            after = re.split(r"(?<=[.!?;])\s", tail, 1)[0]
            continued = False
            if len(tail) < 70 and not re.search(r"[.!?;]", tail) and page + 1 in self.pages:
                following = re.sub(r"^\d+\s+", "", self.pages[page+1])[:150]
                after = (tail + " " + re.split(r"(?<=[.!?;])\s", following, 1)[0]).strip()
                continued = True
            indirect = re.match(r"\s*(?:ją|go|je|od razu|natychmiast)\b", after, re.I)
            context = before[-280:] if indirect else ""
            note, location = connected_note(context + after, page, self.pages)
            target = resolved_object(before, after, note, self.reader, self.names)
            if not target:
                continue
            author, title, why = target
            scope = DECLARED
            if re.search(r"\b(?:fragment|początek|ustęp|numer pierwszy|pierwszy (?:odcinek|tom)|kilka stron)\b", after, re.I):
                scope = PART
            elif verb[0].casefold() in {"czytam", "czyta", "połykam"}:
                scope = ONGOING
            if indirect:
                scope = PROBABLE
                lead = list(ARTICLE.finditer(before))
                start = start - len(before) + lead[-1].start() if lead else max(0, start - 450)
            quote = excerpt(text, start, verb.end())
            if continued:
                quote = text[max(0, start-65):verb.end()] + " " + after
                location = f"PDF {page}–{page+1}. {location}".strip()
            if indirect:
                quote = text[start:verb.end()] + " " + after.lstrip()
            if not verb["first"] and self.surname.casefold() not in quote.casefold():
                continue
            yield author, title, scope, quote, speaker + " " + why, location

    def references(self, page, text):
        if not self.personal:
            return
        for match in RECOLLECTION.finditer(text):
            if not self.speaker(page, text, match.start(), True):
                continue
            passage = text[match.start():match.end()+195]
            ref = NOTE_REF.search(passage)
            quote = passage[:ref.end()] if ref else passage.split(". ", 1)[0]
            note, location = connected_note(quote, page, self.pages)
            author = attributed_name(match["name"], note)
            if author:
                yield author, note_title(note), FAMILIAR, quote, "Przywołanie tekstu z pamięci.", location
        # Cytowany fragment z odsyłaczem do przypisu identyfikującego dzieło.
        for match in re.finditer(rf'\b({NAME})owskiego\s+[„«"]([^”»"]+)[”»"]\s+\d{{1,3}}[.]', text):
            note, location = connected_note(match[0], page, self.pages)
            for _, title, author in TITLE_PATTERNS:
                if title == match[1] and any(form in note for form in AUTHOR_FORMS.get(author, ())):
                    yield author, title, FAMILIAR, excerpt(text, match.start(), match.end()), "Aluzja zidentyfikowana w przypisie.", location
        if heading := re.search(r"\bMott[oa]\s*:", text):
            block = text[heading.end():heading.end()+750]
            note, location = connected_note(block, page, self.pages)
            for match in re.finditer(rf"((?:śty |[A-Z]\. )?{NAME})\s+\(([^()\d]{{2,75}})\)", block):
                name = ALIASES.get(words(match[1]))
                if name:
                    begin = max(0, match.start()-120)
                    if begin:
                        begin = block.find(" ", begin, match.start()) + 1
                    yield name, match[2], FAMILIAR, block[begin:match.end()].strip(), "Podpisane motto.", location
            for match in re.finditer(rf"\boraz {NAME} ({NAME}), ([A-ZĄĆĘŁŃÓŚŹŻ](?:św\. |[^.])+)\.", note):
                name = ALIASES.get(words(match[1]))
                if name and (signature := re.search(re.escape(name.split()[-1]), block)):
                    quote = block[max(0, signature.start()-84):signature.end()]
                    yield name, match[2], FAMILIAR, quote, "Przypis identyfikuje podpisane motto.", location
        commentary = re.compile(rf"\b{re.escape(self.surname)} znał[ao]? utwór ({NAME}), przytacza[^.]+")
        for mention in commentary.finditer(text):
            surname = mention[1].removesuffix("a")
            description = text[max(0, mention.start()-420):mention.start()]
            entry = re.search(rf"({NAME} {re.escape(surname)}), [^,]*?zbioru ([^,]+),", description)
            if entry:
                yield entry[1], entry[2], FAMILIAR, mention[0], "Komentarz wydawcy o cytowaniu utworu.", ""

    def find(self, source, pages):
        rows = []
        for page, ocr, embedded, confidence, error, alternate, control_score in pages:
            seen = []
            layers = (("Warstwa PDF", embedded, None), ("OCR kontrolny", alternate, control_score),
                      ("OCR", ocr, confidence))
            for layer, raw, score in layers:
                if not raw or (error and layer != "Warstwa PDF"):
                    continue
                text = normalized(raw)
                for extract in (self.declarations, self.references):
                    for author, title, scope, quote, reason, location in extract(page, text):
                        if not named_author(author):
                            continue
                        if any(row[11] == author and (not row[9] or not title or row[9] == title)
                               and (same_passage(quote, row[4]) or (row[2] != layer and row[1] == scope
                                    and words(quote).split()[:7] == words(row[4]).split()[:7])) for row in seen):
                            continue
                        if any(row["page"] == page and row.get("author") and canonical_name(row["author"]) == author
                               and ((title and words(title) in words(row["title"])) or same_passage(quote, row["quote"]))
                               for row in self.reviewed):
                            continue
                        seen.append([page, scope, layer, title or author, quote, f"{source.as_uri()}#page={page}",
                                     score, self.reader, reason, title, location, author])
            rows.extend(seen)
        return rows

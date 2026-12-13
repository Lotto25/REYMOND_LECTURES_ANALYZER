"""Sprawdza indeks tego PDF i porównuje OCR z ręczną transkrypcją ośmiu fragmentów."""

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from main import normalized, read_index


SAMPLES = {
    1: "Rzeczą jest zwykłą u mnie, że czytam co do joty szpalty „Kuriera”, i tą razą czytając także, zauważyłem ten lakoniczny tytuł jednej z wiadomości: Warszawski Ira-Paine, a którą Ci prawie dosłownie powtarzam",
    2: "Dosłowna odpowiedź z porannego wydania. Na stronie trzeciej, w drugiej szpalcie, co następuje",
    50: "Był to dzień imienin pisarza (8 V), który używał pierwszego imienia, Stanisław; imieniny obchodził z kolegami po piórze.",
    87: "Panie! Czytam codziennie Komediantkę i codziennie nowe w niej odkrywam braki, zaczynam się wprost wstydzić za nią.",
    100: "Ponieważ za dwa tygodnie wyjeżdżam na całe lato, więc przedtem bardzo chciałbym widzieć książkę. Czy nie mógłby Sz. Pan przysłać mi jednego egzemplarza, pierwej nim cały transport nadejdzie?",
    849: "Za list dziękuję Ci serdecznie, a zwłaszcza za objaśnienia. Że musiałem zrobić Ci wielką przykrość tym, co pisałem w liście do Kasi, to wiem, ale mi przebacz",
    1500: "Nie miałem bowiem prawdziwych przyjaciół przez całe swoje życie. Brakowało mi właśnie tego, com cenił i pożądał czego najgoręcej.",
    1697: "Nie mogąc osobiście złożyć Jej wyrazów najgłębszego współczucia i żalu z powodu ciężkiej straty, jaka Czcigodną Panią spotkała, łączę się z nią w Jej żalu i smutku.",
}


def letters_and_spaces(text):
    return " ".join(re.findall(r"[^\W\d_]+", normalized(text).casefold()))


def substring_distance(reference, text):
    previous = [0] * (len(text) + 1)
    for index, character in enumerate(reference, start=1):
        current = [index]
        for offset, other in enumerate(text, start=1):
            current.append(min(current[-1] + 1, previous[offset] + 1,
                               previous[offset - 1] + (character != other)))
        previous = current
    return min(previous)


def verify():
    source, total, pages = read_index(Path("output/strony.sqlite"))
    assert total == 1697
    assert [row[0] for row in pages] == list(range(1, total + 1))
    assert all(row[1] and row[3] is not None and row[4] is None for row in pages)
    rows_by_page = {row[0]: row for row in pages}
    checks = []
    for number, transcription in SAMPLES.items():
        _, ocr, _, _, _, alternate, _ = rows_by_page[number]
        expected = letters_and_spaces(transcription)
        first = substring_distance(expected, letters_and_spaces(ocr))
        best = min(first, substring_distance(expected, letters_and_spaces(alternate))) if alternate else first
        checks.append([number, len(expected), first, best])
    report = json.loads(Path("output/raport.json").read_text(encoding="utf-8"))
    assert report["source"] == source.name
    assert len(report["coverage"]) == total
    signatures = {(row[6], row[0], row[2]) for row in report["evidence"]}
    assert (133, "Krzyżacy", "Potwierdzony fragment") in signatures
    assert (614, "Lilla Weneda", "Potwierdzona lektura") in signatures
    assert (615, "Robinson (tak w liście)", "Wzmianka — otrzymał książkę") in signatures
    from evidence import REPORT_VERSION, SCOPES, named_author
    assert report["version"] == REPORT_VERSION
    assert all(row[1] in SCOPES and named_author(row[11]) and row[4] for row in report["candidates"])
    assert not any(row[0] == 615 and row[11] == "Walter Scott" for row in report["candidates"])
    assert (87, "Komediantka", "Lektura własnego utworu") in signatures
    assert (607, "Wyzwolenie", "Potwierdzona lektura") in signatures
    for row in report["evidence"]:
        assert row[7] == f"{source.as_uri()}#page={row[6]}"
    total_characters = sum(row[1] for row in checks)
    initial_errors = sum(row[2] for row in checks)
    remaining_errors = sum(row[3] for row in checks)
    metrics = {
        "sample": checks,
        "characters": total_characters,
        "initial_accuracy": 1 - initial_errors / total_characters,
        "best_accuracy": 1 - remaining_errors / total_characters,
    }
    Path("output/pomiar-ocr.json").write_text(json.dumps(metrics), encoding="utf-8")
    print(metrics)
    print("Indeks, dopasowania, zakresy lektury i odsyłacze przeszły kontrolę.")


if __name__ == "__main__":
    verify()

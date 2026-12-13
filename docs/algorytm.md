# Jak aplikacja znajduje ślady lektur

[Schemat algorytmu (PNG)](schemat-algorytmu.png)

## Od skanu do tabeli

Każdy profil skupia źródła dotyczące badanego autora. Po dodaniu PDF z dysku albo pobraniu go z bezpośredniego adresu aplikacja zapisuje dokument w tym profilu i kolejkuje analizę. Każdy dokument ma własny indeks, tropy i sprawdzone cytaty. PDF pobrany z internetu zachowuje adres, pod którym go znaleziono.

1. **Odczyt każdej strony.** Polecenie `index` renderuje stronę w skali szarości przy 240 DPI i uruchamia polski OCR Tesseract. Zapisuje w SQLite numer strony PDF, wynik OCR, tekst już osadzony w PDF oraz ocenę OCR lub błąd. Ponowne uruchomienie wznawia pracę od brakujących stron i stron zakończonych błędem.
2. **Odczyt kontrolny.** Polecenie `retry` wybiera stronę, jeśli ocena pierwszego OCR jest poniżej 85, odczyt ma mniej niż 220 znaków lub stosunek szerokości do wysokości przekracza 1,18. Drugi przebieg używa 300 DPI i zwiększa kontrast. Na szerokim skanie szuka przerwy pośrodku i może odczytać obie połówki osobno. Zachowuje obie wersje OCR.
3. **Kto czyta.** Program szuka zdania o lekturze z nazwiskiem badanej osoby albo jej podpisanej wypowiedzi. Dla zapisków rozpoznanych na podstawie nagłówka lub oznaczonego zbioru listów uwzględnia też pierwszą osobę. Jeśli są dostępne dane o rozmiarze druku, wykorzystuje je do oddzielenia tekstu głównego od przypisów. Odsiewa m.in. zaprzeczenia, pytania i wypowiedzi innych osób.
4. **Czyj tekst.** Autor wynika z dopełnienia czasownika, nazwy gatunku z nazwiskiem, przypisu, biogramu w dokumencie lub słownika wybranych tytułów. Do automatycznej tabeli trzeba wskazać autora i fragment źródła. Tytuł może pozostać otwarty. Każda propozycja wymaga sprawdzenia. Własny utwór, np. „Komediantka” w liście na stronie PDF 87, także spełnia warunki.
5. **Powiązanie.** Program sprawdza poprzedzający tekst, numer przypisu i w wybranych przypadkach kolejną stronę. Łączy powtarzające się odczyty OCR i warstwy PDF. W zbiorczym zestawieniu porównuje autorów, tytuły i brzmienie cytatów, zachowując odsyłacze do przedruków. Ten sam tytuł u różnych autorów pozostaje rozdzielony.
6. **Kontrola.** W zestawieniu kliknij nazwisko i otwórz stronę. W źródle PDF przejdź do **Do sprawdzenia**, otwórz wpis i wybierz **Dodaj sprawdzony cytat**. Sprawdź transkrypcję, autora, tytuł, zakres i lokalizację. Zachowane starsze wzmianki o otrzymaniu książki, streszczeniach i tekstach anonimowych można odczytać w archiwum danego PDF-u.

## Co dokładnie poświadcza cytat

| Zakres | Przykład |
|---|---|
| Deklaracja lektury | Reymont mówi o czytaniu Homera. Na s. PDF 379 dziennika brak identyfikacji utworu. |
| Przeczytany fragment | Z pamiętnika Rossiego wskazuje początek, s. PDF 43 dziennika. |
| Lektura w toku | Autor opisuje bieżącą lekturę. |
| Lektura prawdopodobna | O artykule Matuszewskiego Reymont pisze „połknąłem od razu”, s. PDF 179. To interpretacja kontekstu. |
| Znajomość fragmentu | Przytacza wiersz Konopnickiej z pamięci, s. PDF 374. Sposób poznania wiersza pozostaje otwarty. |

Weryfikacja transkrypcji i zakres lektury są osobnymi informacjami. Zestawienie pokazuje najwyżej sklasyfikowane świadectwo każdego autora. Szczegóły zawierają pełny wykaz i źródła.

## Opcjonalna analiza PDF przez Gemini

Po lokalnej analizie użytkownik może włączyć **Lokalnie + Gemini** dla wybranego źródła. Plan powstaje na komputerze. Każda strona z tekstem może trafić do Gemini, również gdy nie ma żadnego dopasowania reguł. Program preferuje tekst osadzony w PDF. Gdy zawiera on liczne błędne znaki lub ma poniżej 60% długości najlepszego OCR, wybiera odczyt OCR o wyższej ocenie.

Jedno zapytanie zawiera najwyżej osiem stron i 24 000 znaków tekstu głównego. Bardzo długie strony są dzielone z zakładką 400 znaków. Program dodaje do 900 znaków z każdej strony sąsiedniej, nazwisko badanego i lokalną wskazówkę, czy dokument wygląda na jego zapiski. Zapytania do Gemini 3.1 Flash-Lite są wysyłane dopiero po zatwierdzeniu zakresu i zgody. Warunki dostępu i koszt opisano w [instrukcji](instrukcja-obslugi-reymont.html#gemini).

Model proponuje autora, tytuł, zakres, uzasadnienie oraz dwa fragmenty z numerami stron. Program wymaga obecności cytatu o lekturze i wskazanych słów identyfikujących tekst na właściwych stronach. Porównuje znaki po uporządkowaniu odstępów i dzielenia wyrazów. Brak cytatu, nierozpoznany autor lub nieprawidłowa lokalizacja powodują odrzucenie wpisu. Identyfikacja z wiedzy modelu o tytule jest oznaczona osobno. Kontrola zgodności słów nie rozstrzyga, czy model poprawnie ustalił autora lub czytelnika. Wyniki pozostają do sprawdzenia.

Po każdej odpowiedzi program zapisuje postęp lokalnie i łączy propozycje z istniejącymi wynikami, pomijając powtórzenia. Można wstrzymać analizę po bieżącej partii. Po błędzie lub limicie Google potrzebne jest ponowne polecenie użytkownika. Samo otwarcie programu, dodanie PDF, przejście do zapisanych wyników lub wznowienie OCR nie wysyła zapytania do Gemini.

## Kwerenda internetowa

Przy automatycznej kwerendzie aplikacja wymaga autora tekstu, odsyłacza z wyników wyszukiwania i lokalizacji. Porównuje ciąg co najmniej czterech słów po normalizacji odstępów, wielkości liter, podziału wierszy i interpunkcji. Dla PDF sprawdza podaną stronę pliku oraz w razie potrzeby OCR tej strony. Dla HTML sprawdza treść strony. Niedostępny plik, błędny OCR lub dokument powyżej 48 MB może wymagać ręcznego dodania. Przed akceptacją sprawdź w oryginale miejsce cytatu, tożsamość mówiącego i kontekst. Automatycznie znaleziony fragment pojawi się w zestawieniu po zatwierdzeniu.

## Ograniczenia i kontrola pominięć

Reguły korzystają z ograniczonego słownika autorów i tytułów oraz informacji w danym źródle. Nietypowa odmiana, błędne znaki, mieszane autorstwo listów, cytat wewnątrz cytatu, tekst rozdzielony między kolumnami i dalekie przypisy mogą zmienić wynik. W razie wątpliwości sprawdź oryginał. **Pokrycie PDF** służy do kontroli odczytu. Dokładność czytania liter i kompletność wykrycia lektur wymagają osobnych pomiarów.

W pilotażu na listach sprawdzono 44 cytaty. Indeks ma 1 697 stron. Dla ośmiu krótkich fragmentów zgodność OCR po pominięciu cyfr i interpunkcji wyniosła 95,8%. Do oceny kompletności trzeba niezależnie oznaczyć świadectwa na całych stronach i porównać je z wynikiem automatu.

[Kod OCR](../main.py) · [Reguły analizy](../evidence.py) · [Instrukcja obsługi](instrukcja-obslugi-reymont.html)

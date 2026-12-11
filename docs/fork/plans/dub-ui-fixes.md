# Plan: poprawki dubbingu (UI i backend)

Status: **propozycja, nic nie wdrożone.** Zebrane podczas testu dubbingu PL→EN
33-minutowego nagrania konferencyjnego (323 segmenty) w stacku Docker multiuser
(grudzień 2026).

Gałąź robocza: `fix/dub-ui` od `dev`, merge do `dev` (`--no-ff`). Zgodnie z
`CLAUDE.local.md`: nowa logika w nowych plikach, w plikach upstreamu tylko
cienkie haki `XELTO:` dopisane do rejestru, teksty przez i18n (parytet
`en.json`/`pl.json`), do każdej poprawki test regresyjny.

Priorytety: **P1** = prowadzi do błędnego wyniku albo blokuje pracę,
**P2** = mylący UI, **P3** = wygoda.

---

## A. Język źródłowy

### A1 (P1). Wykrywanie języka z pierwszego fragmentu

**Objaw:** ścieżka „English” była po polsku. Job miał `source_lang="en"`,
`media_language="pl"`. Whisper na pierwszym fragmencie (intro, muzyka) wykrył
`en` z pewnością 0,31, na kolejnych `pl` z pewnością 1,00. Źródło = cel, więc
tłumaczenie zostało pominięte, a strażnik `_untranslated_track_error`
przepuścił ścieżkę.

**Przyczyna:** `backend/api/routers/dub_core.py` (~2372) bierze
`detected_lang = part["language"]` tylko z pierwszego fragmentu.

**Zmiana:** głosowanie po wszystkich fragmentach ważone pewnością i długością
fragmentu (nowy helper w `backend/xelto/dub_language.py`, hak w `dub_core.py`).
Gdy wynik różni się od pierwszego fragmentu albo pewność jest niska, zapisać
ostrzeżenie w jobie.

**Test:** fragmenty `[en 0.31, pl 1.0, pl 1.0]` → `pl`.

### A2 (P1). Ścieżka „przetłumaczona”, a w języku źródła

**Zmiana:** `_untranslated_track_error` (`dub_generate.py:210`) porównuje też
z `media_language` (język większości transkrypcji). Gdy `source == target`,
ale transkrypcja jest w innym języku, generowanie zatrzymuje się z komunikatem
„Wykryto polski, a ścieżka docelowa to angielski. Ustaw język źródłowy.”

### A3 (P2). Brak wyboru języka przy imporcie z linku

**Objaw:** `/dub` → link → „Ingest” od razu pobiera i transkrybuje. Wybór
języka mówionego jest tylko w kreatorze pliku (`dub-source-options.tsx`).

**Zmiana:** w `dub-url-form.tsx` (hak) ten sam `LanguagePicker` „Język
mówiony” (domyślnie Auto) wysyłany jako `source_lang_override`.

### A4 (P2). Język źródłowy nie do zmiany po przygotowaniu

**Objaw:** `DubSourceFacts` pokazuje „Auto” na sztywno.

**Zmiana:**
- pokazywać wykryty język: „Auto (wykryto: polski)” zamiast samego „Auto”,
  gdy `session.sourceLanguage` jest puste;
- przycisk „Zmień” otwierający wybór języka. Zmiana ustawia
  `source_lang_override` i unieważnia tłumaczenie (z potwierdzeniem, bo
  istniejące tłumaczenia trzeba zrobić od nowa). Bez ponownego ASR.

---

## B. Skrypt narracyjny i blokada planu

### B1 (P1). Ostatni segment wychodzi poza koniec nagrania

**Objaw:** po „Przygotuj naturalny skrypt” plan był zablokowany
(`dub_cue_beyond_media`): segment #323 kończył się w 2023,62 s przy długości
nagrania 2023,5726 s. Komunikat „Popraw zaznaczone odcinki…” nie wskazywał,
który segment.

**Zmiana:**
- po ASR i przy budowaniu bloków narracji (`dub-narration.ts`
  `consolidateDubCaptions`) przycinać koniec segmentu do długości mediów;
- w backendzie (`dub_issues.py`) tolerancja zaokrągleń ~50 ms zamiast `1e-3`
  i automatyczne przycięcie zamiast blokady, gdy przekroczenie jest małe.

**Test:** segment kończący się 50 ms po końcu mediów → bez blokady,
koniec = długość mediów.

### B2 (P2). Blokada planu bez wskazania segmentu

**Zmiana:** baner blokady (`dub-generation-review.tsx` / `dub-issues.tsx`)
wymienia segmenty: numer, czas, powód („kończy się po końcu nagrania”,
„nachodzi na #12”) z przyciskiem „Przejdź” i, gdzie się da, „Napraw”.

### B3 (P2). „Czasy nie zgadzają się z oryginalnym SRT”

**Objaw:** ręczna poprawka końca segmentu w trybie narracji daje czerwony
komunikat i „Przywróć czasy SRT”, który cofa poprawkę. Nie wiadomo, czy to
błąd, czy informacja.

**Zmiana:** w trybie narracji (stałe okna) różnica względem SRT to stan
oczekiwany po edycji. Komunikat jako informacja (nie błąd): „Czasy zmienione
ręcznie, różnią się od SRT”. Przycisk tylko jako opcja.

### B4 (P3). Nazwy kroków

Przełącznik „Połącz w zdania” jest w kroku opisanym jako „Język i głos”.
Przenieść etykietę albo dodać podpowiedź kroku w `dub-project-guide.tsx`.

---

## C. Tłumaczenie

### C1 (P2). LLM „Nie zainstalowano”, choć Gemini jest gotowe

**Objaw:** w menu tłumacza „LLM (zgodny z OpenAI)” był szary z etykietą
„Not installed”. W rzeczywistości wyłączona była umiejętność LLM
`dub_translation`.

**Zmiana:** stan „Nie skonfigurowano: włącz umiejętność „Tłumaczenie
dubbingu”” z linkiem do Ustawienia → LLM Umiejętności
(`dub-translate-button.tsx`, `translation_engines.py` zwraca powód).

### C2 (P2). Pole „Instrukcje stylu tłumaczenia” widoczne tylko w trybie Agent

**Objaw:** pole (`dub-translation-panel.tsx`) pokazuje się tylko przy
`quality === 'agent'`, a Agent jest szary, dopóki nie włączy się umiejętności
`cinematic_translation` i `slot_fitting`. Backend i tak wysyła
`translation_instructions` przy każdym tłumaczeniu LLM.

**Zmiana:** pokazywać pole zawsze, gdy wybrany tłumacz to LLM. Przy szarym
Agencie podpowiedź, które umiejętności włączyć (link do ustawień).

### C3 (P3). Przełączniki LLM schowane w menu

Auto glosariusz, Przebieg refleksji i Krótsze linie są w menu tłumacza.
Pokazać je w panelu tłumaczenia obok jakości, z szacunkiem liczby wywołań
(np. „~325 wywołań, z refleksją ~975”).

### C4 (P3). Opis jakości fast / cinematic / autofit

Krótkie opisy w UI: co robi każdy tryb, ile dodatkowych wywołań LLM,
że `auto_fit_overflow` działa tylko w strategiach concise/smart_fit
(w trybie narracji nie ma znaczenia).

---

## D. Silnik głosu

### D1 (P1). Zmiana silnika nie generuje audio od nowa

**Objaw:** odcisk segmentu (`services/incremental.py segment_fingerprint`)
nie zawiera silnika, więc przy częściowej regeneracji (`regen_only`) można
dostać stare audio z innego silnika.

**Zmiana:** dodać id silnika (i rewizję modelu) do odcisku. Test: ten sam
tekst, inny silnik → nowy odcisk.

### D2 (P2). Wybór silnika dla dubbingu

**Objaw:** dubbing używa globalnie aktywnego silnika TTS. W UI dubbingu nie
widać, który to, ani że musi obsługiwać klonowanie.

**Zmiana:** w kroku „Audio” pokazać aktywny silnik („Głos: CosyVoice 3,
klonowanie ✓”) z linkiem do Modeli. Silniki bez klonowania (Wilga,
KittenTTS) oznaczyć jako nieobsługiwane w dubbingu.

### D3 (P2). Instalacja silnika z UI zablokowana w Dockerze

**Objaw:** `POST /engines/sidecar/{id}/install` wymaga `require_desktop`
(loopback). Przez proxy żądanie przychodzi z adresu sieci Dockera, więc
admin nie może zainstalować CosyVoice z UI. Trzeba było uruchomić skrypt
w kontenerze i zrestartować go.

**Zmiana:** w trybie multiuser zezwolić adminowi (rola z Keycloaka) na
instalację silnika, bez wymogu loopback (`backend/xelto/`, hak w
`dependencies.py`). Po instalacji przeładować środowisko
(`prefs.restore_env`) bez restartu kontenera.

### D4 (P3). Postęp pobierania stoi na 0%

Pobieranie modelu CosyVoice szło (~30 MB/s), a UI pokazywał 0%. Sprawdzić
źródło postępu w katalogu modeli (`engine-install.tsx`).

---

## E. Klonuj i Projektuj (generowanie z tekstu)

### E1 (P2). Projektowanie głosu: długi tekst i stałe ziarno

**Objaw:** w Projektuj (OmniVoice) 25-sekundowy tekst wychodził zniekształcony.
Kolejne ujęcia miały to samo ziarno (`seed` 1028936997), więc nie były
prawdziwymi wariantami. Audio nie było przesterowane (szczyt 0,79), problem
był w modelu.

**Zmiana:**
- domyślnie losowe ziarno dla każdego ujęcia (stałe tylko na życzenie);
- przy tekście dłuższym niż ~10 s podpowiedź: „Projektuj na krótkiej
  próbce, zapisz głos, pełny tekst generuj w Klonuj”;
- sprawdzić `num_step` wysyłany przez UI dla projektowania i, jeśli jest
  niski, podnieść domyślną wartość.

### E2 (P2). Swobodny opis głosu niczego nie zmienia

**Objaw:** opis „warm, confident” nie przełożył się na żadną cechę modelu
(`mapped` = same `Auto`), a UI nie daje o tym znać.

**Zmiana:** pod polem opisu pokazać, które cechy rozpoznano, a gdy żadnej —
„Opis nie został rozpoznany, ustaw cechy w Szczegółach”.

### E3 (P3). Gdzie wybrać głos

**Objaw:** w Klonuj widać tylko zapisane głosy i „Upload audio / Record”.
Lista gotowych głosów silnika (np. Wilga) pojawia się dopiero przy aktywnym
silniku z presetami, a dla silników tylko-klonujących nie ma podpowiedzi,
skąd wziąć głos.

**Zmiana:** pusty stan z odnośnikami: Projektuj, gotowe głosy (z nazwą
silnika, który je ma), zapis głosu mówcy z dubbingu.

### E4 (P3). Normalizacja tekstu

Typograficzne apostrofy `’`, myślniki `—` i liczby („24”) psują wymowę
(CosyVoice bez frontendu czyta liczby dosłownie). Opcjonalna normalizacja
przed syntezą albo podpowiedź w UI.

---

## F. Tryb multiuser

### F1 (P2). „session expired” zaraz po starcie kontenera

**Objaw:** po `up -d --build` wejście na `studio.localhost` dało czysty JSON
`{"detail": "session expired"}` (401) zamiast przekierowania do logowania.
Po chwili samo przechodzi.

**Przyczyna (do potwierdzenia):** w pierwszych sekundach backend wystawia
aplikację startową (tylko `/health`, `/startup/progress`), więc
`match_route` nie dopasowuje mountu SPA, `classify()` nie daje `PUBLIC`,
a nieaktualne ciasteczko sesji kończy się 401 (`backend/xelto/middleware.py`,
`authn.py:79`).

**Zmiana:** dla żądań nawigacji (`Accept: text/html`, GET) bez ważnej sesji
przekierować na logowanie albo pokazać stronę „Serwer startuje”, nigdy surowy
JSON. Wyczyścić nieważne ciasteczko. Test: stare ciasteczko + GET `/`
z `Accept: text/html` → przekierowanie, nie 401.

---

## Kolejność wdrożenia

1. A1, A2, B1, D1 (błędne wyniki i blokady), z testami backendu.
2. A3, A4, B2, C1, C2 (najwięcej dezorientacji w UI).
3. D2, D3, B3, E1, E2, F1.
4. C3, C4, B4, D4, E3, E4.

## Weryfikacja

```sh
uv run pytest tests/xelto_fork tests -k "dub" -q
bun run test && bun run typecheck
```

Ręcznie: to samo nagranie z linku i z pliku, język „Auto”, PL→EN, narracja
włączona; ścieżka EN po angielsku, plan bez blokady, zmiana silnika
generuje audio od nowa.

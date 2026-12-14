# Plan: poprawki UI i backendu (dubbing, głos, multiuser, Workflow)

Status: **wdrożone w całości** (A1–A4, B1–B4, C1–C4, D1–D4, E1–E5, F1, F2, G1–G5, H1; każdy punkt oznaczony „Wdrożone”). Przegląd ręczny ekranów i dalsze prace: [`../ROADMAP.md`](../ROADMAP.md). Zebrane podczas testu dubbingu PL→EN
33-minutowego nagrania konferencyjnego (323 segmenty) w stacku Docker multiuser
(grudzień 2026).

| Stan | Punkty |
|---|---|
| Wdrożone | A1–A4, B1–B4, C1–C4, D1–D4, E1–E5, F1, F2, G1, G2 (MVP: serwer, `/run`, webhook; G2.2: krok HTTP, `callback_url`, audio z URL; G2.3: krok MCP, Agent), G3, G4 (blokada szkiców; Dubbing, Audiobook, Miks z tłem, Eksport), H1 |
| Wdrożone po teście G4 | G5 (mapa kroków, kontrola połączeń, historia uruchomień) |
| Otwarte | (brak) |
| Poza planem | merge `feat/workflow-media-steps` → `dev` (G4, G5); weryfikacja ręczna (niżej) w przeglądzie ekranów z [`../ROADMAP.md`](../ROADMAP.md) |

Gałęzie (od `dev`, merge do `dev` z `--no-ff`): `fix/workflows-and-logout`, `fix/app-ui`,
`fix/app-ui-2`, `-stage3`, `-stage4` (A–F, G1, G3, G4 blokada szkiców, H1)
i `feat/workflow-server` (G2) są zmergowane; `feat/workflow-media-steps`
(G4, G5) czeka na merge. Zgodnie z
`CLAUDE.local.md`: nowa logika w nowych plikach, w plikach upstreamu tylko
cienkie haki `XELTO:` dopisane do rejestru, teksty przez i18n (parytet
`en.json`/`pl.json`), do każdej poprawki test regresyjny.

Priorytety: **P1** = prowadzi do błędnego wyniku albo blokuje pracę,
**P2** = mylący UI, **P3** = wygoda.

---

## A. Język źródłowy

### A1 (P1). Wykrywanie języka z pierwszego fragmentu

**Wdrożone:** głosowanie w `backend/xelto/dub_language.py` (`LanguageVotes`, waga = pewność × czas mowy), zapis `transcript_language` i `source_lang_warning` w jobie; haki w `dub_core.py`. Ostrzeżenie pokazuje UI (A4). Testy: `tests/xelto_fork/test_dub_language.py`.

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

**Wdrożone:** `check_source_language` (`backend/xelto/dub_language.py`) przed `_untranslated_track_error`; 409 `dub_source_language_mismatch`, tekst w UI z `xelto/dub-errors.ts` (katalogi `i18n/xelto`).

**Zmiana:** `_untranslated_track_error` (`dub_generate.py:210`) porównuje też
z `media_language` (język większości transkrypcji). Gdy `source == target`,
ale transkrypcja jest w innym języku, generowanie zatrzymuje się z komunikatem
„Wykryto polski, a ścieżka docelowa to angielski. Ustaw język źródłowy.”

### A3 (P2). Brak wyboru języka przy imporcie z linku

**Wdrożone:** `xelto/dub-link-language.tsx` w `dub-url-form.tsx` (pod „Advanced”, nad Ingest); backend już przyjmował `source_lang`.

**Objaw:** `/dub` → link → „Ingest” od razu pobiera i transkrybuje. Wybór
języka mówionego jest tylko w kreatorze pliku (`dub-source-options.tsx`).

**Zmiana:** w `dub-url-form.tsx` (hak) ten sam `LanguagePicker` „Język
mówiony” (domyślnie Auto) wysyłany jako `source_lang_override`.

### A4 (P2). Język źródłowy nie do zmiany po przygotowaniu

**Wdrożone:** „Auto (wykryto: …)”, ostrzeżenie o niskiej pewności (`source_lang_warning` w zdarzeniu `final`) i „Zmień język mówiony” z potwierdzeniem usunięcia tłumaczeń (`xelto/dub-source-language.tsx`). Bez nowego endpointu: `/dub/translate` zapisuje zmieniony `source_lang` w jobie (`remember_source_language`), więc A2 ocenia nowy język.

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

**Wdrożone:** przycięcie końca przekraczającego nagranie o ≤ 100 ms (`backend/xelto/dub_timing.py`) w `replace_source_segments` i przed `cue_issues`, w UI przy budowaniu bloków narracji (`xelto/dub-media-clamp.ts`). Większe przekroczenie dalej blokuje (wskazanie segmentu: B2). Testy: `tests/xelto_fork/test_dub_timing.py`.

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

**Wdrożone:** `xelto/plan-issues.tsx` w `dub-generation-review.tsx`: numer, czas, powód, „Przejdź” i „Przytnij do końca” dla przekroczenia nagrania.

**Zmiana:** baner blokady (`dub-generation-review.tsx` / `dub-issues.tsx`)
wymienia segmenty: numer, czas, powód („kończy się po końcu nagrania”,
„nachodzi na #12”) z przyciskiem „Przejdź” i, gdzie się da, „Napraw”.

### B3 (P2). „Czasy nie zgadzają się z oryginalnym SRT”

**Wdrożone:** `xelto/narration-notice.tsx` w `dub-narration-panel.tsx`: szary `role="status"` „Czasy zmienione ręcznie, różnią się od SRT” i „Przywróć czasy SRT” jako przycisk `ghost`. Dialog porównania bez zmian.

**Objaw:** ręczna poprawka końca segmentu w trybie narracji daje czerwony
komunikat i „Przywróć czasy SRT”, który cofa poprawkę. Nie wiadomo, czy to
błąd, czy informacja.

**Zmiana:** w trybie narracji (stałe okna) różnica względem SRT to stan
oczekiwany po edycji. Komunikat jako informacja (nie błąd): „Czasy zmienione
ręcznie, różnią się od SRT”. Przycisk tylko jako opcja.

### B4 (P3). Nazwy kroków

**Wdrożone:** gotowość skryptu narracji kończy krok „Tekst”, nie „Język i głos” (`xelto/guide-steps.ts`, hak w `dubGuideState`), a podpowiedź kroku „Tekst” wymienia „Połącz w zdania”. Nazwy kroków bez zmian.

Przełącznik „Połącz w zdania” jest w kroku opisanym jako „Język i głos”.
Przenieść etykietę albo dodać podpowiedź kroku w `dub-project-guide.tsx`.

---

## C. Tłumaczenie

### C1 (P2). LLM „Nie zainstalowano”, choć Gemini jest gotowe

**Wdrożone:** `xelto_reason` w liście silników (`backend/xelto/translation_reason.py`), opis w menu i wiersz „Otwórz ustawienia LLM” (`xelto/llm-setup.tsx`).

**Objaw:** w menu tłumacza „LLM (zgodny z OpenAI)” był szary z etykietą
„Not installed”. W rzeczywistości wyłączona była umiejętność LLM
`dub_translation`.

**Zmiana:** stan „Nie skonfigurowano: włącz umiejętność „Tłumaczenie
dubbingu”” z linkiem do Ustawienia → LLM Umiejętności
(`dub-translate-button.tsx`, `translation_engines.py` zwraca powód).

### C2 (P2). Pole „Instrukcje stylu tłumaczenia” widoczne tylko w trybie Agent

**Wdrożone:** pole widoczne przy tłumaczu LLM (`dub-translation-panel.tsx`); szary Agent ma w menu podpowiedź o umiejętnościach z linkiem.

**Objaw:** pole (`dub-translation-panel.tsx`) pokazuje się tylko przy
`quality === 'agent'`, a Agent jest szary, dopóki nie włączy się umiejętności
`cinematic_translation` i `slot_fitting`. Backend i tak wysyła
`translation_instructions` przy każdym tłumaczeniu LLM.

**Zmiana:** pokazywać pole zawsze, gdy wybrany tłumacz to LLM. Przy szarym
Agencie podpowiedź, które umiejętności włączyć (link do ustawień).

### C3 (P3). Przełączniki LLM schowane w menu

**Wdrożone:** `xelto/translation-options.tsx` w `dub-translation-panel.tsx`: te same przełączniki co w menu (te same pola sesji) i szacunek z `estimateLlmCalls`: wywołania pewne (1 na linię przy LLM, +1 glosariusz, +2 na linię z refleksją, +2 na linię przy cinematic/autofit z tłumaczem innym niż LLM) oraz górna granica z dopasowaniem (do 3 na linię) i skracaniem (do 2), razy liczba języków docelowych. Menu bez zmian.

Auto glosariusz, Przebieg refleksji i Krótsze linie są w menu tłumacza.
Pokazać je w panelu tłumaczenia obok jakości, z szacunkiem liczby wywołań
(np. „~325 wywołań, z refleksją ~975”).

### C4 (P3). Opis jakości fast / cinematic / autofit

**Wdrożone:** `xelto/quality-hints.tsx`: linia pod kafelkami opisuje wybrany tryb i dodatkowe wywołania (osobny wariant dla tłumacza LLM, który pomija przebieg poprawek), a pod przełącznikiem `auto_fit_overflow` informacja, że w Lip sync i Stretch video nic nie zmienia (poza projektami tylko z SRT, gdzie włącza stałe okna). W narracji panel czasu jest ukryty, więc podpowiedź tam nie trafia.

Krótkie opisy w UI: co robi każdy tryb, ile dodatkowych wywołań LLM,
że `auto_fit_overflow` działa tylko w strategiach concise/smart_fit
(w trybie narracji nie ma znaczenia).

---

## D. Silnik głosu

### D1 (P1). Zmiana silnika nie generuje audio od nowa

**Wdrożone:** `segment_fingerprint(..., engine=)` z `dub_engine_key()` (`backend/xelto/dub_engine.py`: id silnika + model, np. mlx-audio). Domyślny `omnivoice` bez zmiany hashy; projekty innych silników dostaną raz pełny regen. Testy: `tests/xelto_fork/test_dub_engine_fingerprint.py`.

**Objaw:** odcisk segmentu (`services/incremental.py segment_fingerprint`)
nie zawiera silnika, więc przy częściowej regeneracji (`regen_only`) można
dostać stare audio z innego silnika.

**Zmiana:** dodać id silnika (i rewizję modelu) do odcisku. Test: ten sam
tekst, inny silnik → nowy odcisk.

### D2 (P2). Wybór silnika dla dubbingu

**Wdrożone:** `xelto/dub-engine.tsx` w kroku „Audio” (`dub-generation-review.tsx`): „Głos: {silnik} · klonowanie ✓”, „zależy od wybranego modelu” (`supports_cloning: null`) albo ostrzeżenie dla silnika bez klonowania, z linkiem do Modeli (zwykły użytkownik w multiuser: „poproś administratora”). Silniki bez klonowania rozpoznawane po `supports_cloning=false` z `/engines`, bez osobnej listy.

**Objaw:** dubbing używa globalnie aktywnego silnika TTS. W UI dubbingu nie
widać, który to, ani że musi obsługiwać klonowanie.

**Zmiana:** w kroku „Audio” pokazać aktywny silnik („Głos: CosyVoice 3,
klonowanie ✓”) z linkiem do Modeli. Silniki bez klonowania (Wilga,
KittenTTS) oznaczyć jako nieobsługiwane w dubbingu.

### D3 (P2). Instalacja silnika z UI zablokowana w Dockerze

**Wdrożone:** `backend/xelto/engine_install.py`. Instalacja sidecar i runtime audio.cpp ma klasę ADMIN (wcześniej DISABLED), `require_desktop` przepuszcza zalogowanego admina tylko na tych dwóch trasach, a trasy statusu zwracają mu `install_allowed: true`. SoniTranslate zostaje DISABLED. Przeładowanie `prefs.restore_env` okazało się zbędne: `sidecar_install._persist` sam ustawia `os.environ` i unieważnia bootstrap silnika, a restart był potrzebny tylko przy instalacji skryptem spoza procesu. Testy: `tests/xelto_fork/test_engine_install.py`.

**Objaw:** `POST /engines/sidecar/{id}/install` wymaga `require_desktop`
(loopback). Przez proxy żądanie przychodzi z adresu sieci Dockera, więc
admin nie może zainstalować CosyVoice z UI. Trzeba było uruchomić skrypt
w kontenerze i zrestartować go.

**Zmiana:** w trybie multiuser zezwolić adminowi (rola z Keycloaka) na
instalację silnika, bez wymogu loopback (`backend/xelto/`, hak w
`dependencies.py`). Po instalacji przeładować środowisko
(`prefs.restore_env`) bez restartu kontenera.

### D4 (P3). Postęp pobierania stoi na 0%

**Wdrożone:** przyczyna: panel instalacji silnika w ogóle nie czytał postępu, a backend trzymał tylko ostatnie zdarzenie tqdm (pod hf-xet stoi do końca pliku, bez sumy). `backend/xelto/weights_progress.py` co sekundę liczy bajty z dysku (gotowe pliki + `*.incomplete` w `.cache/huggingface/download`) względem listy plików rewizji, którą krok instalacji już pobiera, i zapisuje `xelto_weights` w jobie; `xelto/engine-install-progress.tsx` pokazuje pasek, bajty i pliki. Testy: `tests/xelto_fork/test_weights_progress.py`.

Pobieranie modelu CosyVoice szło (~30 MB/s), a UI pokazywał 0%. Sprawdzić
źródło postępu w katalogu modeli (`engine-install.tsx`).

---

## E. Klonuj i Projektuj (generowanie z tekstu)

### E1 (P2). Projektowanie głosu: długi tekst i stałe ziarno

**Wdrożone:** `xelto/design-seed.tsx`. Ziarno użyte w poprzednim ujęciu jest losowane od nowa przy starcie kolejnego, więc szkic pokazuje ziarno właśnie usłyszanego ujęcia i zapis głosu je zachowuje. Przełącznik „Zachowaj ziarno” i szkic powiązany z zapisanym głosem zostawiają ziarno. Przy tekście powyżej ~10 s mowy jest podpowiedź o Klonuj. `num_step` dla Projektuj to już najlepsza wartość silnika (32 dla OmniVoice), bez zmian.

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

**Wdrożone:** `xelto/describe-status.ts` w `design-page.tsx`: „Rozpoznano: …” (z `draft.mapped`) z listą nierozpoznanych słów, a przy braku dopasowań „Opis nie został rozpoznany. Ustaw cechy w sekcji Szczegóły poniżej.”

**Objaw:** opis „warm, confident” nie przełożył się na żadną cechę modelu
(`mapped` = same `Auto`), a UI nie daje o tym znać.

**Zmiana:** pod polem opisu pokazać, które cechy rozpoznano, a gdy żadnej —
„Opis nie został rozpoznany, ustaw cechy w Szczegółach”.

### E3 (P3). Gdzie wybrać głos

**Wdrożone:** `xelto/clone-voice-sources.tsx` w Klonuj (Projektuj, silniki z gotowymi głosami z liczbą głosów i aktywnym silnikiem albo linkiem do Modeli, zapis z dubbingu, nagranie); lista głosów przyjmuje też głosy z Projektuj (`xeltoCloneUsable`). Nowe: `POST /dub/speaker-profile/{job_id}` (`backend/xelto/speaker_profile.py`, rejestrowane przez `xelto.install` w każdym trybie, w multiuser USER z kontrolą właściciela joba) zapisuje referencję mówcy przez `create_profile` upstreamu; przycisk w Obsadzie (`xelto/save-speaker-voice.tsx`). Testy: `tests/xelto_fork/test_speaker_profile.py`.

**Objaw:** w Klonuj widać tylko zapisane głosy i „Upload audio / Record”.
Lista gotowych głosów silnika (np. Wilga) pojawia się dopiero przy aktywnym
silniku z presetami, a dla silników tylko-klonujących nie ma podpowiedzi,
skąd wziąć głos.

**Zmiana:** pusty stan z odnośnikami: Projektuj, gotowe głosy (z nazwą
silnika, który je ma), zapis głosu mówcy z dubbingu.

### E5 (P2). Nie wiadomo, gdzie „po prostu przeczytać tekst” i kiedy Klonuj, a kiedy Projektuj

**Wdrożone:** opisy w nawigacji (tooltip/`title`) i na Launchpadzie (`xelto/nav-hints.ts`), „Użyj w Klonuj” w toaście po zapisie w Projektuj; Klonuj przyjmuje profile design (`xelto/use-in-clone.ts`). Bez osobnego wpisu „Mowa z tekstu”.

**Objaw:** w nawigacji nie ma zakładki „Mowa z tekstu” (TTS gotowym
głosem). Generowanie tekstu jest w Klonuj i w Projektuj, a nazwy sugerują
tworzenie nowego głosu, nie czytanie tekstu. Użytkownik nie wie, że do
czytania tekstu zapisanym albo gotowym głosem służy Klonuj, a Projektuj tylko
do stworzenia głosu z cech. Rozszerza E3.

**Zmiana:**
- w nawigacji i na Launchpadzie opisy jednym zdaniem pod nazwą zakładki
  (i18n `en.json`/`pl.json`): Klonuj — „Czytaj tekst zapisanym głosem albo
  głosem z nagrania”, Projektuj — „Stwórz nowy głos z cech (płeć, wiek,
  wysokość), potem zapisz go do użycia w Klonuj”;
- w Projektuj, po zapisaniu głosu, przycisk „Użyj w Klonuj” przenoszący do
  Klonuj z wybranym profilem;
- opcjonalnie wpis „Mowa z tekstu” w nawigacji jako alias Klonuj z otwartą
  listą głosów (zapisane + gotowe głosy aktywnego silnika), bez nowego
  widoku. Hak w nawigacji, logika w `electron/src/renderer/src/xelto/`.

**Test:** parytet kluczy locale; przycisk „Użyj w Klonuj” otwiera Klonuj
z `voiceId` zapisanego profilu.

### E4 (P3). Normalizacja tekstu

**Wdrożone:** normalizacja upstreamu już istniała (liczby słownie przez `num2words`, także `pl`), ale nie ruszała typografii i przy „Auto” nie rozwijała liczb (brak języka). `backend/xelto/text_typography.py` w `normalize_for_tts`: `’ ‘ “ ” „ … — –` i twarde spacje na proste odpowiedniki (myślnik między słowami to przecinek, między cyframi `-`, na początku linii znika), a przy „Auto” ostrożne rozpoznanie języka po słowach funkcyjnych i literach (bez nowej zależności; niejasny tekst zostaje z cyframi). `OMNIVOICE_TEXT_NORMALIZATION=0` wyłącza oba. Testy: `tests/xelto_fork/test_text_typography.py`.

Typograficzne apostrofy `’`, myślniki `—` i liczby („24”) psują wymowę
(CosyVoice bez frontendu czyta liczby dosłownie). Opcjonalna normalizacja
przed syntezą albo podpowiedź w UI.

---

## F. Tryb multiuser

### F1 (P2). „session expired” zaraz po starcie kontenera

**Wdrożone:** `backend/xelto/navigation.py`. Przyczyna potwierdzona, z poprawką: to nie osobna aplikacja startowa, tylko ten sam `main.app`, do którego upstream podpina SPA dopiero w `_phase_a_finalize()`. Nawigacja HTML, która nie trafia w żadną trasę, dostaje 503 „VoiceStudio uruchamia się” (odświeża się co 3 s), a odmowa z powodu wygasłej sesji czyści ciasteczko. `GET /` i `/index.html` (trasy z `OMNIVOICE_PUBLIC_API_BASE`) są PUBLIC. Testy w `tests/xelto_fork/test_gate.py`.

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

### F2 (P2). Wylogowanie pyta o potwierdzenie drugi raz

**Wdrożone:** sesja trzyma `id_token` (migracja `x0002`), wylogowanie wysyła `id_token_hint` (`bff.py`, `oidc.py`); testy w `tests/xelto_fork/test_signin.py`.

**Objaw:** po kliknięciu „Wyloguj” w aplikacji użytkownik trafia na stronę
Keycloaka z pytaniem „Czy na pewno chcesz się wylogować?”, choć decyzję już
podjął.

**Przyczyna (potwierdzona w kodzie):** `backend/xelto/oidc.py`
`end_session_url()` wysyła do `end_session_endpoint` tylko `client_id`
i `post_logout_redirect_uri`, bez `id_token_hint`. Keycloak (od 18) bez
`id_token_hint` zawsze pokazuje ekran potwierdzenia. Sesja
(`backend/xelto/sessions.py` `Session`) nie przechowuje `id_token`, więc
nie ma go czym podpiąć.

**Zmiana:**
- przy callbacku (`bff.py`) zapisać `id_token` w sesji (po stronie serwera,
  nigdy w ciasteczku);
- `end_session_url(id_token)` dokłada `id_token_hint`, a sesja jest usuwana
  dopiero po zbudowaniu URL-a;
- sprawdzić, że `post_logout_redirect_uri` jest na liście „Valid post logout
  redirect URIs” klienta w realmie (`deploy/…keycloak…`), inaczej Keycloak
  pokaże błąd zamiast przekierowania.

**Test:** URL wylogowania zawiera `id_token_hint` z sesji; sesja bez
`id_token` (sprzed zmiany) daje URL bez podpowiedzi, a nie błąd.

---

## G. Workflow

Kod: `electron/src/renderer/src/features/workflows/` (canvas `@xyflow/react`).

### G1 (P1). Canvas laguje i przycina

**Wdrożone:** pozycja do dokumentu dopiero po upuszczeniu (`!change.dragging`), zapis `localStorage` z opóźnieniem 300 ms i jeden zamiast dwóch (`xelto/debounced-storage.ts`). `useWorkflowMinZoom` i `memo` węzłów bez zmian: po wdrożeniu przeciąganie jest płynne (potwierdzone ręcznie).

**Objaw:** przeciąganie kroków i przewijanie canvasu jest skokowe, interfejs
przycina przy kilku krokach.

**Przyczyna (z kodu, do potwierdzenia profilerem):** każda zmiana pozycji
w trakcie przeciągania (`workflows-page.tsx`, `onNodesChange`, ~L295) woła
`updateDocument`, czyli na każdą klatkę ruchu myszy:
1. aktualizuje stan całej biblioteki workflowów;
2. `use-workflow-library.ts` (~L84) zapisuje **całą bibliotekę** jako JSON do
   `localStorage` (synchronicznie, w wątku UI), a `retryCleanup` zapisuje ją
   drugi raz;
3. `mappedNodes` liczy się od nowa (`stepSummary`, `stepSetupIssue`, `t()`
   dla każdego kroku), a efekt `setNodes(mappedNodes)` (~L90) nadpisuje stan
   węzłów React Flow, co renderuje wszystkie węzły.

**Zmiana:**
- pozycje w trakcie przeciągania trzymać tylko w stanie React Flow; do
  dokumentu zapisywać na `onNodeDragStop`;
- zapis do `localStorage` z opóźnieniem (debounce ~500 ms) i jeden zapis
  zamiast dwóch;
- `setNodes` z zachowaniem pozycji węzła, który jest właśnie przeciągany;
  `WorkflowStepNode` w `memo`.

Pliki upstreamu: zmiana w samym `workflows-page.tsx` i
`use-workflow-library.ts` jest większa niż cienki hak. Opcja tańsza dla
merge'a: wydzielić handler do `xelto/workflow-drag.ts` i podpiąć go jedną
linią (`XELTO:`). Zgłoszenia do upstreamu nie robimy (fork tylko pobiera
jego zmiany, `CLAUDE.local.md`).

**Test:** przeciągnięcie węzła o 100 zdarzeń `position` → 0 zapisów do
`localStorage` w trakcie, 1 po `dragStop`. Ręcznie: profil wydajności w
DevTools, przeciąganie przy 15 krokach bez klatek > 50 ms.

### G2 (P2). Brak wyzwalania webhookiem i wywołań zewnętrznych narzędzi

**Wdrożone (MVP, punkty 1–2):** `backend/xelto/workflows/` (port walidacji i wykonania, własna kolejka, kroki przez `dispatch_as` bramy na trasach edytora), migracja `x0004`, endpointy `/api/xelto/workflows/{id}/run|runs|hook`, `/api/xelto/runs/{run}`, webhook `/api/xelto/hooks/{token}` (wynik przez odpytywanie), panel „Serwer i webhook” (`xelto/workflow-server-run.tsx`). Szczegóły i limity w `docs/fork/multiuser.md`. Testy: `tests/xelto_fork/test_workflow_runs.py`, `test_workflow_compile.py` (wspólne fikstury z vitest). **Wdrożone (G2.2, punkt 3 + callback i audio z URL):** bramka wywołań wychodzących `backend/xelto/workflows/outbound.py` (lista hostów admina w `OMNIVOICE_WORKFLOW_OUTBOUND_HOSTS` / `…_PRIVATE_HOSTS`, domyślnie nic; przypięcie adresów przez `PublicDownloadTransport`, bez przekierowań, limity), krok „Narzędzie HTTP” (`xelto/workflow-http-step.tsx`, haki w modelu, palecie, kafelku i inspektorze), zaszyfrowane sekrety użytkownika (`secrets.py`, migracja `x0005`), `callback_url` z podpisem HMAC, `audio_url`. Testy: `tests/xelto_fork/test_workflow_outbound.py`. **Wdrożone (G2.3, punkty 4–5):** serwery MCP użytkownika (`mcp_store.py`, migracja `x0006`, sekcja w panelu), klient MCP po streamable HTTP przez bramkę (`mcp_client.py`), krok „Narzędzie MCP”, wykonywalny Agent (`agent.py`, umiejętność LLM `workflow_agent`, narzędzia MCP i HTTP, limity tur i czasu), UI w `xelto/workflow-tool-steps.tsx`. Testy: `tests/xelto_fork/test_workflow_mcp.py` (z prawdziwym klientem na FastMCP), `test_workflow_agent.py`. G2 jest kompletne.

**Oczekiwanie:** workflow jak agent w ElevenLabs: uruchamiany z zewnątrz
(webhook, API), w trakcie wywołujący zewnętrzne narzędzia (HTTP, MCP)
i używający ich wyniku.

**Stan dziś (z kodu):**
- **Workflow działa wyłącznie w przeglądarce.** Silnik wykonania
  (`workflow-runtime.ts`) jest w rendererze, definicje w `localStorage`
  (G3). Backend nie zna workflowów: nie ma routera, tabeli ani endpointu do
  ich uruchomienia. Wyzwolić workflow można tylko przyciskiem „Uruchom”
  w otwartej karcie, więc **webhook jest dziś niemożliwy**.
- **Nie ma kroku wywołującego narzędzie.** Wykonywalne kroki to tylko
  `speak`, `normalize`, `transcribe`, `translate`, `convert` (switch
  w `workflow-runtime.ts` ~L228) plus `condition`. Kroki `agent` i `call`
  są w palecie, ale oznaczone jako szkic (`workflows.local_draft`,
  `workflow-step-palette.tsx` ~L85); dojście do nich w trakcie uruchomienia
  kończy się błędem `unsupported`. `call` tylko przenosi numer i opis do
  widoku Połączeń (Twilio).
- **MCP działa tylko w drugą stronę:** VoiceStudio wystawia własne
  narzędzia (`/mcp`: `generate_speech`, `transcribe`…) dla zewnętrznych
  agentów, ale samo nie jest klientem MCP. Webhooki w backendzie
  (`calls.py`, `telephony_twilio.py`) obsługują tylko zdarzenia Twilio.

**Zmiana (duża, do uzgodnienia zakresu; osobna gałąź `feat/workflow-server`):**
1. **Wykonanie po stronie serwera.** Definicje workflowów w bazie
   (alembic, własność wiersza jak przy innych danych multiuser; razem z G3),
   silnik wykonania w `backend/xelto/workflows/` wywołujący te same serwisy
   co dziś endpointy UI, przez kolejkę `core/tasks.py`. Renderer tylko
   edytuje i pokazuje postęp.
2. **Wyzwalacze:** `POST /api/xelto/workflows/{id}/run` (Bearer / sesja)
   oraz webhook `POST /api/xelto/hooks/{token}` z sekretnym tokenem na
   workflow (rotowalny, wynik przez `callback_url` albo odpytywanie
   `GET …/runs/{run_id}`). Wejście webhooka (tekst, URL audio) mapowane na
   krok `start`.
3. **Krok „Narzędzie HTTP”:** metoda, URL, nagłówki, szablon body ze
   zmiennymi z poprzednich kroków, wyciągnięcie pola z odpowiedzi (JSONPath).
   Sekrety (klucze API) w zaszyfrowanym magazynie ustawień, nie w definicji.
4. **Krok „Narzędzie MCP”:** podłączenie zewnętrznego serwera MCP (lista
   serwerów w ustawieniach admina), wybór narzędzia i mapowanie argumentów.
5. **Krok „Agent” wykonywalny:** LLM z istniejących LLM Providers dostaje
   instrukcje i listę narzędzi (HTTP/MCP) i sam decyduje o wywołaniach
   (limit iteracji i czasu).

**Ryzyka do opisania przed wdrożeniem:**
- local-first (`CLAUDE.local.md`): każde wywołanie zewnętrzne tylko
  z jawnie skonfigurowanym adresem, nic domyślnie włączonego;
- SSRF: krok HTTP i webhook z `callback_url` mogą sięgać do sieci
  wewnętrznej. Lista dozwolonych hostów, blokada adresów prywatnych poza
  wyjątkami admina, bez podążania za przekierowaniami (wzorzec: zabezpieczenia
  połączeń do usług lokalnych z `TOOL.md` §13);
- webhook to publiczny punkt wejścia: limit żądań, rozmiaru wejścia, czasu
  i kolejki GPU (jedno zadanie naraz na 8 GB);
- w multiuser workflow wykonuje się z uprawnieniami właściciela, nie
  wywołującego.

**Testy:** webhook z błędnym tokenem → 404; z dobrym → run w kolejce
z właścicielem workflowu; krok HTTP do `127.0.0.1` bez wyjątku admina →
odrzucony; agent przekraczający limit iteracji → błąd, nie pętla.

### G4 (P3). Mało kroków

**Wdrożone (część):** kroki `agent` i `call` zwracają problem konfiguracji `draft` (`workflow-model.ts`, hak), więc „Uruchom” jest zablokowane z wyjaśnieniem już przed uruchomieniem. Tekst `workflowRun.invalid_draft` pochodzi z katalogu forka (`workflow_run` w `i18n/xelto`, dokładany bez nadpisywania upstreamu). **Wdrożone (nowe kroki):** Dubbing, Audiobook (także z dokumentów EPUB/PDF/TXT), Miks z tłem i Eksport, tylko na serwerze (multiuser); szczegóły w [`workflow-media-steps.md`](workflow-media-steps.md) i `docs/fork/multiuser.md`. Pętla po plikach już działała (start „Audio”, do 50 plików). Testy: `tests/xelto_fork/test_workflow_media.py`, `test_batch_audio_only.py`, `xelto/workflow-media-steps.test.tsx`.

Poza narzędziami (G2) brakuje kroków łączących główne funkcje aplikacji:
dubbing pliku (`/dub/*`), audiobook z pliku, zapis wyniku do projektu, pętla
po wielu plikach, miks z tłem. Kroki `agent` i `call` do czasu G2 oznaczyć
w palecie wyraźniej („szkic, nie wykona się”) albo blokować uruchomienie
z nimi już przy walidacji, nie w trakcie.

### G3 (P2). Workflowy zapisane tylko w przeglądarce

**Wdrożone:** `/api/xelto/workflows` (`backend/xelto/user_data.py`, migracja `x0003`), `xelto/workflow-sync.tsx`. Nagrania i wyniki uruchomień zostają w IndexedDB.

**Objaw (z kodu):** biblioteka workflowów jest w `localStorage`
(`WORKFLOW_STORAGE_KEY`). W trybie multiuser nie jest przypisana do konta:
po zmianie przeglądarki albo komputera workflowów nie ma, a na wspólnym
komputerze widzą je wszyscy, którzy korzystają z tej samej przeglądarki.

**Zmiana:** w trybie multiuser zapis biblioteki na serwerze, przypisany do
użytkownika (nowy endpoint w `backend/xelto/`, własność wiersza jak przy
innych danych), z jednorazowym przeniesieniem z `localStorage`.

---

## H. Nawigacja

### H1 (P2). Panel boczny zwija się sam przy każdym wejściu

**Wdrożone:** ręczne rozwinięcie = „Nie zwijaj paska bocznego”, odczyt `expandedLibraryContext` po odświeżeniu, okno < 900 px zawsze szyna (`xelto/sidebar-preference.ts`).

**Objaw:** użytkownik rozwija panel boczny menu, a po przejściu na inną
stronę albo odświeżeniu znowu jest zwinięty do paska ikon.

**Przyczyna (z kodu):** stan jest już w `localStorage`
(`voicestudio.workspace-layout`, `lib/store/workspace.ts`), ale:
- przy domyślnie włączonym automatycznym zwijaniu (`autoCollapseSidebar`)
  panel zwija się na stronach z własnym panelem (Projekty, Transkrypcja,
  Narzędzia…) i w oknach o szerokości do 1200 px CSS. Do tego progu wlicza
  się skalowanie Windows i zoom przeglądarki, więc laptop 1920 px przy
  skalowaniu 175% jest już „wąski”;
- ręczne rozwinięcie zapisuje tylko `expandedLibraryContext` =
  `ścieżka:czy-wąskie-okno` (`use-workspace-sidebar.ts` ~L67-73), czyli
  działa **tylko na tej jednej stronie**;
- `read()` w `workspace.ts` **nie odczytuje** `expandedLibraryContext`
  z `localStorage`, więc po odświeżeniu nawet ta jedna strona wraca do
  zwiniętej.

**Obejście dziś:** Ustawienia → Wygląd → „Nie zwijaj paska bocznego”
(ukryte pod opisem na żądanie, łatwe do przeoczenia).

**Zmiana:**
- ręczne zwinięcie/rozwinięcie traktować jako preferencję globalną:
  rozwinięcie przez użytkownika ustawia `autoCollapseSidebar: false`,
  zwinięcie ręczne `libraryOpen: false`; oba są już zapisywane;
- automatyczne zwijanie zostaje tylko do czasu pierwszej ręcznej decyzji
  (oraz zawsze przy naprawdę wąskim oknie, np. < 900 px, gdzie panel
  zasłaniałby treść);
- poprawić `read()`, żeby nie gubił zapisanych pól.

Hak: kilka linii w `use-workspace-sidebar.ts` / `workspace.ts` (`XELTO:`),
logika w `xelto/sidebar-preference.ts`.

**Test:** rozwinięcie → przejście na `/projects` → panel rozwinięty;
odświeżenie → nadal rozwinięty; zwinięcie → odświeżenie → zwinięty.

---

## G5. Workflow: mapa kroków, kontrola połączeń, historia uruchomień

**Wdrożone:** szczegóły w [`workflow-usability.md`](workflow-usability.md). Tabela typów kroków wspólna dla edytora i testu kompilatora, kontrola połączeń przy rysowaniu, „Mapa kroków”, paleta w 2 kolumnach w niskim oknie, „Historia” runów serwera (migracja `x0008`). Testy: `tests/xelto_fork/test_step_types.py`, `test_workflow_history.py`, `xelto/workflow-types.test.ts`, `xelto/workflow-history.test.tsx`.

## Kolejność wdrożenia

1. A1, A2, B1, D1, G1 (błędne wyniki, blokady, nieużywalny Workflow), z testami.
2. A3, A4, B2, C1, C2, E5, F2, H1 (najwięcej dezorientacji w UI).
3. D2, D3, B3, E1, E2, F1, G3, G4.
4. C3, C4, B4, D4, E3, E4.
5. G2 (serwerowe workflowy, webhook, kroki HTTP i MCP, Agent) i G4 (dubbing,
   audiobook, miks, eksport).
6. G5 (mapa kroków, kontrola połączeń, historia uruchomień).

Wszystkie etapy wdrożone.

## Weryfikacja

Testy automatyczne są przy każdym punkcie (`tests/xelto_fork/`,
`electron/src/renderer/src/xelto/*.test.ts*`). Przed merge'em
`feat/workflow-media-steps`:

```sh
uv run pytest tests/xelto_fork -q
uv run pytest tests -k "dub" -q
bun run test && bun run typecheck
```

Ręcznie (jeszcze nie wykonane; część przeglądu ekranów z
[`../ROADMAP.md`](../ROADMAP.md)): to samo nagranie z linku i z pliku, język „Auto”, PL→EN, narracja
włączona; ścieżka EN po angielsku, plan bez blokady, zmiana silnika
generuje audio od nowa. Wylogowanie wraca do aplikacji bez ekranu
potwierdzenia Keycloaka. Przeciąganie kroków w Workflow płynne przy 15
krokach.

# Roadmapa forka XELTO

Jedno miejsce na stan prac forka: co jest zrobione i co zostało. Szczegóły
zmian z punktu widzenia użytkownika są w [`CHANGES.md`](CHANGES.md), a szczegóły
techniczne w planach i opisach, do których prowadzą odnośniki.

Stan na 2026-12-21. Upstream v0.6.1 (najnowszy stable) jest w `dev`.

> **Od 2026-12-21 priorytetem są Agenci (A1–A7)**, plan
> [`plans/voice-agents.md`](plans/voice-agents.md). Pozostałe punkty
> „Do zrobienia” są wstrzymane w obecnym stanie. Wyjątek: merge
> `feat/engine-catalog` do `dev`, bo Agenci potrzebują Ollamy z katalogu.

## Zrobione

| Obszar | Zakres | Gdzie opisane |
|---|---|---|
| Reguły forka | model pracy, gałęzie, automat syncu `xelto-upstream-sync`, rejestr haków `XELTO:` | `CLAUDE.local.md` |
| Sync z upstreamem | v0.5.8, v0.6.0 i v0.6.1, z dostosowaniem polityki tras multiuser | [`CHANGES.md`](CHANGES.md) |
| Multiuser P0–P4 | Keycloak (OIDC, role), izolacja danych w SQLite, pliki, zadania i zdarzenia per user, tryb `strict`, wdrożenie Docker z Caddy, motyw logowania, jeden motyw w aplikacji, ukryte Pro | [`multiuser.md`](multiuser.md), `PLAN-26-10-2026.md` |
| Silnik Wilga TTS | PL/EN, 10 głosów, CPU, bramka licencji CC BY-NC | [`wilga.md`](wilga.md) |
| Poprawki UI i backendu (A–H) | język źródłowy dubbingu, skrypt narracji i blokada planu, tłumaczenie LLM, silnik głosu (odcisk, wybór, instalacja przez admina, postęp wag), Klonuj i Projektuj, multiuser (start serwera, wylogowanie), panel boczny | [`plans/app-ui-fixes.md`](plans/app-ui-fixes.md) |
| Workflow na serwerze (G1–G3) | płynny canvas, workflowy na serwerze per user, uruchomienie na serwerze, webhook, `callback_url`, `audio_url`, kroki HTTP i MCP, wykonywalny Agent, sekrety | [`plans/app-ui-fixes.md`](plans/app-ui-fixes.md) (G1–G3), [`multiuser.md`](multiuser.md) |
| Kroki media (G4) | Dubbing, Audiobook (także EPUB/PDF/TXT), Miks z tłem, Eksport; dubbing audio bez obrazu w Batch | [`plans/workflow-media-steps.md`](plans/workflow-media-steps.md) |
| Sekcja „Głos”, etap 1 (V1–V4) | wybór silnika w Mowie z tekstu, „Moje głosy”, warianty językowe głosu, nowe Projektuj | [`plans/voice-engines.md`](plans/voice-engines.md) |
| Użyteczność Workflow (G5) | mapa kroków, kontrola połączeń, paleta w 2 kolumnach, historia runów | [`plans/workflow-usability.md`](plans/workflow-usability.md) |
| Batch na poziomie Dubbingu (B5) i UI bliżej ElevenLabs (N1–N4) | język mówiony, warianty głosu, dopasowanie długich fraz i jakość tłumaczenia w Batch; grupa „Audio”, Izolator głosu, panel w Mowie z tekstu, szybki start | [`plans/batch-and-elevenlabs-ui.md`](plans/batch-and-elevenlabs-ui.md) |
| Katalog silników, etap 1 (K1–K5) | manifesty YAML, instalacja z UI przez admina, bramka licencji, import manifestu, Chatterbox Multilingual, XTTS-v2, LLM-y przez Ollamę (Bielik 11B v3, Qwen3 14B, Gemma 3 12B) | [`plans/engine-catalog.md`](plans/engine-catalog.md), [`engine-catalog.md`](engine-catalog.md); gałąź `feat/engine-catalog`, jeszcze nie w `dev` |
| Workflow: praca na canvasie (G6) | wyniki kroków i uruchomienie częściowe, równoległe gałęzie, kroki LLM, Izolator i Efekt dźwiękowy, szablony | [`plans/workflow-canvas.md`](plans/workflow-canvas.md) |

## Do zrobienia

### 0. Agenci głosowi (A1–A7), w toku

Plan: [`plans/voice-agents.md`](plans/voice-agents.md). Nowa sekcja „Agenci”
działająca jak ElevenLabs Agents: agent z grafem rozmowy (subagenci, warunki,
narzędzia, koniec), rozmowa w przeglądarce, czat i API, telefon (Twilio), widget
na obcej stronie, historia i analiza rozmów. Obecne Workflow zostają jako
odpowiednik ElevenLabs Routines i łączą się z agentami (narzędzie, wyzwalacz
po rozmowie, krok `call`). Tylko tryb multiuser.

Etapy: A1 model i edytor → A2 silnik rozmowy i czat → A3 głos w przeglądarce
→ A5 historia i analiza → A4 telefon → A6 widget → A7 połączenie z Workflow.

#### Agenci: kolejne etapy (poza A1–A7)

- **Baza wiedzy (RAG)** per agent i subagent: dokumenty, lokalne embeddingi,
  wyszukiwanie fragmentów w każdej turze.
- **Testy agenta:** symulowany rozmówca, sprawdzanie następnej odpowiedzi
  i wywołań narzędzi (parametry), testy tworzone z prawdziwych rozmów,
  uruchamianie przed zapisaniem zmian.
- **Transfery:** do innego agenta (z transkryptem, własny prompt, głos
  i narzędzia odbiorcy) i na numer telefonu (Twilio, ciepły i zimny).
- Dalej: wersje agenta i podział ruchu, procedury (instrukcje wielokrotnego
  użytku), połączenia wsadowe i kampanie z workflowu, strumieniowy ASR dla
  polskiego (dziś rozpoznanie po końcu wypowiedzi), wykrywanie poczty głosowej,
  DTMF, wiele głosów w jednym agencie, słowniki wymowy, SIP.

### 1. Następny etap i odłożone (wstrzymane)

- Workflow (G6) jest w `dev` (migracja `x0009`). Zostało sprawdzić w Dockerze
  scenariusze z planu ([`workflow-canvas.md`](plans/workflow-canvas.md) →
  Weryfikacja) na prawdziwych modelach.
- **Następny etap:** merge `feat/engine-catalog` do `dev` (gałąź nie jest
  jeszcze na `origin`) i scenariusze z planu
  ([`engine-catalog.md`](plans/engine-catalog.md) → Weryfikacja): XTTS-v2
  z bramką licencji, Ollama z Bielikiem w tłumaczeniu dubbingu PL→EN.
- Odłożone z planu Workflow: harmonogram, asystent układający workflow z opisu,
  formularze dla innych użytkowników, pliki powyżej 50 MB na uruchomienie.
- Odłożone z planu Batch i UI
  ([`batch-and-elevenlabs-ui.md`](plans/batch-and-elevenlabs-ui.md)):
  - Batch: osobny głos dla każdego mówcy i oddzielenie oryginalnej mowy od tła
    (przy „Zachowaj tło” pod dubbingiem dalej słychać oryginalny głos);
  - obserwowany folder (tylko desktop) nie wysyła nowych ustawień Batch:
    wysyła je natywny helper w Ruście (`native/desktop-bridge`).

### 2. Przegląd ręczny ekranów

Przejście przez każdy ekran w Dockerze multiuser i spisanie, co nie pasuje.
Wyniki dopisywać tutaj (ekran → uwagi), a większe rzeczy wydzielać do planu
w `plans/`. Przed przeglądem przebudować obraz (migracje `x0007`, `x0008`
i ekrany „Głos”), komenda w `CLAUDE.local.md` → *Uruchomienie w Dockerze*.

Do sprawdzenia przy okazji (scenariusze z planów, jeszcze nie wykonane):
- **Dubbing:** to samo nagranie z linku i z pliku, język „Auto”, PL→EN,
  narracja włączona: ścieżka EN po angielsku, plan bez blokady; zmiana silnika
  generuje audio od nowa ([`app-ui-fixes.md`](plans/app-ui-fixes.md) →
  Weryfikacja).
- **Logowanie:** wylogowanie wraca do aplikacji bez ekranu potwierdzenia
  Keycloaka.
- **Workflow:** przeciąganie płynne przy 15 krokach; Mowa → Audiobook
  pokazuje toast i nie tworzy krawędzi; „Mapa kroków”; w niskim oknie paleta
  w 2 kolumnach z widocznym „End”; runy z panelu, webhooka i API w „Historii”
  z właściwym źródłem; drugi użytkownik nie widzi cudzych runów
  ([`workflow-usability.md`](plans/workflow-usability.md)).
- **Kroki media:** dubbing, audiobook z dokumentu, miks z podkładem, eksport
  do pobrania w Projektach
  ([`workflow-media-steps.md`](plans/workflow-media-steps.md) → Weryfikacja).
- **Głos:** projektowanie z opisu i zapis wariantu, ten sam głos w różnych
  silnikach i językach, nagranie w dodatkowym języku, usuwanie głosu
  ([`voice-engines.md`](plans/voice-engines.md) → Weryfikacja).
- **Izolacja użytkowników:** `alice` i `bob` w dwóch przeglądarkach nie widzą
  swoich danych nawzajem, `admin` ma ustawienia i silniki (ostatni
  nieodhaczony punkt P4 w `PLAN-26-10-2026.md`).

| Ekran | Uwagi |
|---|---|
| Strona główna | |
| Mowa z tekstu (dawniej Klonuj) | |
| Projektuj | |
| Galeria | |
| Dubbing | |
| Audiobook | |
| Transkrypcja | |
| Projekty | |
| Workflow | |
| Ustawienia | |
| Logowanie i menu użytkownika | |

### 3. Multiuser P5: dostęp programowy

Z `PLAN-26-10-2026.md` → Faza 5. Konto serwisowe `voicestudio-cli` i token
Bearer dla API działają od P1 (sprawdzone na prawdziwym Keycloaku). Zostało:
- tożsamość użytkownika w MCP (hak w `mcp_server.py`, wewnętrzny token);
- Bearer na `/mcp` i zdjęcie `OMNIVOICE_MCP_DISABLE=1`
  z `deploy/docker-compose.keycloak.yml`;
- instrukcja użycia `voicestudio-cli` w [`multiuser.md`](multiuser.md):
  pobranie tokena i przykład `/v1/audio/speech`;
- back-channel logout z Keycloaka (wylogowanie z aplikacji już działa);
- (opcjonalnie) sprawiedliwa kolejka GPU per user.

### 4. Sekcja „Głos” niezależna od silnika

Plan: [`plans/voice-engines.md`](plans/voice-engines.md). Etap 1 (V1–V4) jest
gotowy i jest w `dev`. Zostało:
- warianty językowe głosu w Audiobooku (na razie mówi z nagrania głównego,
  `backend/api/routers/audiobook.py` ma własne wyszukiwanie nagrania głosu);
  w Batch są od B5;
- etap 2 (silniki): katalog silników i LLM-ów instalowanych przez admina
  z UI, plan [`plans/engine-catalog.md`](plans/engine-catalog.md). K1–K5,
  Chatterbox Multilingual i XTTS-v2 gotowe (gałąź `feat/engine-catalog`).
  Zostało: FireRedTTS3 (wstrzymany: wymaga źródła git w manifeście i serwera
  z 24 GB VRAM, szczegóły w planie), druga fala (K7).

### 5. Utwardzenie kontenera

Decyzja z 2026-12-18 (przy katalogu silników): kontener aplikacji działa jako
root, więc kod pakietów z zaimportowanego manifestu ma pełny dostęp do bazy,
danych użytkowników i sekretów. Osobny PR:
- użytkownik bez roota w obrazie (`USER`), z migracją uprawnień istniejących
  wolumenów `omnivoice_data` i testem upgrade'u;
- `cap_drop: [ALL]`, `no-new-privileges`, system plików tylko do odczytu tam,
  gdzie się da;
- sprawdzić instalację silników z katalogu i Ollamę po zmianie.

### 6. Porządki

- Workflowy GitHuba są celowo wyłączone, także nasz `xelto-upstream-sync`.
  Kolejne stable upstreamu sprawdzamy i mergujemy ręcznie według
  `CLAUDE.local.md` → *Synchronizacja z upstreamem*.
- Teksty forka w 27 językach z v0.6.1, które na razie są po angielsku
  (lista `ENGLISH_FALLBACK` w `xelto/i18n.test.ts`), jeśli będą potrzebne.

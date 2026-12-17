# Roadmapa forka XELTO

Jedno miejsce na stan prac forka: co jest zrobione i co zostało. Szczegóły
zmian z punktu widzenia użytkownika są w [`CHANGES.md`](CHANGES.md), a szczegóły
techniczne w planach i opisach, do których prowadzą odnośniki.

Stan na 2026-12-17. Gałąź `dev` ma upstream v0.6.0, najnowszy stable upstreamu
to v0.6.1.

## Zrobione

| Obszar | Zakres | Gdzie opisane |
|---|---|---|
| Reguły forka | model pracy, gałęzie, automat syncu `xelto-upstream-sync`, rejestr haków `XELTO:` | `CLAUDE.local.md` |
| Sync z upstreamem | v0.5.8 i v0.6.0 w `dev`, z dostosowaniem polityki tras multiuser | [`CHANGES.md`](CHANGES.md) |
| Multiuser P0–P4 | Keycloak (OIDC, role), izolacja danych w SQLite, pliki, zadania i zdarzenia per user, tryb `strict`, wdrożenie Docker z Caddy, motyw logowania, jeden motyw w aplikacji, ukryte Pro | [`multiuser.md`](multiuser.md), `PLAN-26-10-2026.md` |
| Silnik Wilga TTS | PL/EN, 10 głosów, CPU, bramka licencji CC BY-NC | [`wilga.md`](wilga.md) |
| Poprawki UI i backendu (A–H) | język źródłowy dubbingu, skrypt narracji i blokada planu, tłumaczenie LLM, silnik głosu (odcisk, wybór, instalacja przez admina, postęp wag), Klonuj i Projektuj, multiuser (start serwera, wylogowanie), panel boczny | [`plans/app-ui-fixes.md`](plans/app-ui-fixes.md) |
| Workflow na serwerze (G1–G3) | płynny canvas, workflowy na serwerze per user, uruchomienie na serwerze, webhook, `callback_url`, `audio_url`, kroki HTTP i MCP, wykonywalny Agent, sekrety | [`plans/app-ui-fixes.md`](plans/app-ui-fixes.md) (G1–G3), [`multiuser.md`](multiuser.md) |
| Kroki media (G4) | Dubbing, Audiobook (także EPUB/PDF/TXT), Miks z tłem, Eksport; dubbing audio bez obrazu w Batch | [`plans/workflow-media-steps.md`](plans/workflow-media-steps.md) |
| Użyteczność Workflow (G5) | mapa kroków, kontrola połączeń, paleta w 2 kolumnach, historia runów | [`plans/workflow-usability.md`](plans/workflow-usability.md) |

## Do zrobienia

### 1. Merge `feat/voice-tts-screen` → `dev`

Na tej gałęzi jest etap 1 sekcji „Głos” (V1–V4, 11 commitów ponad `dev`).
Najlepiej po przeglądzie z punktu 2, zrobionym na tej gałęzi. Przed merge'em:

```sh
uv run pytest tests/xelto_fork -q
bun run test && bun run typecheck
```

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
gotowy i czeka na merge (punkt 1). Zostało:
- warianty językowe głosu w Audiobooku i Batch (na razie mówią z nagrania
  głównego);
- etap 2 (silniki), niezaczęty:
  - Qwen3-TTS z VoiceDesign (upstream ma tylko Base na CUDA, po ręcznym
    ustawieniu ścieżki do modelu, a VoiceDesign tylko na Macu);
  - Chatterbox Multilingual, z polskim (upstream ma tylko angielski, na Macu);
  - XTTS-v2, z polskim i czeskim (licencja NC, za bramką);
  - opcjonalnie F5-TTS / OpenAudio.

### 5. Porządki

- Upstream v0.6.1 → `dev`: po punkcie 1, ręcznie według `CLAUDE.local.md`
  (automat nie działa, patrz niżej), potem testy obszarów z haków.
- Automat `xelto-upstream-sync`: jest wyłączony w GitHubie, a jego ostatnie
  uruchomienia (20–22.11.2026) skończyły się `startup_failure`. Znaleźć
  przyczynę i włączyć go z powrotem.

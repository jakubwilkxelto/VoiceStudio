# Roadmapa forka XELTO

Jedno miejsce na stan prac forka: co jest zrobione i co zostało. Szczegóły
zmian z punktu widzenia użytkownika są w [`CHANGES.md`](CHANGES.md), a szczegóły
techniczne w planach i opisach, do których prowadzą odnośniki.

Stan na 2026-12-14. Gałąź `dev` ma upstream v0.6.0.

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

### 1. Merge `feat/workflow-media-steps` → `dev`

G4 i G5 są na tej gałęzi (10 commitów ponad `dev`). Przed merge'em:

```sh
uv run pytest tests/xelto_fork -q
bun run test && bun run typecheck
```

Po merge'u: przebudować obraz Docker multiuser (migracje `x0007`, `x0008`).

### 2. Przegląd ręczny ekranów

Przejście przez każdy ekran w Dockerze multiuser i spisanie, co nie pasuje.
Wyniki dopisywać tutaj (ekran → uwagi), a większe rzeczy wydzielać do planu
w `plans/`.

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

| Ekran | Uwagi |
|---|---|
| Strona główna | |
| Klonuj | |
| Projektuj | |
| Dubbing | |
| Audiobook | |
| Transkrypcja | |
| Projekty | |
| Workflow | |
| Ustawienia | |
| Logowanie i menu użytkownika | |

### 3. Multiuser P5: dostęp programowy

Z `PLAN-26-10-2026.md` → Faza 5, niezaczęte:
- tożsamość użytkownika w MCP (hak w `mcp_server.py`, wewnętrzny token);
- Bearer na `/mcp` i zdjęcie `OMNIVOICE_MCP_DISABLE=1`
  z `deploy/docker-compose.keycloak.yml`;
- dokumentacja service account `voicestudio-cli` dla API zgodnego z OpenAI;
- back-channel logout z Keycloaka;
- (opcjonalnie) sprawiedliwa kolejka GPU per user.

### 4. Sekcja „Głos” niezależna od silnika

Plan: [`plans/voice-engines.md`](plans/voice-engines.md). Etap 1 (V1–V4) gotowy na gałęzi `feat/voice-tts-screen`; etap 2 (silniki) niezaczęty.
- Etap 1 (UI), osobne PR-y w tej kolejności:
  - V1: „Mowa z tekstu” zamiast „Klonuj” i wybór silnika w kompozytorze;
  - V2: „Moje głosy” i „Nowy głos” w Galerii;
  - V3: warianty językowe głosu (PL/EN/CS);
  - V4: Projektuj jak w ElevenLabs, z wariantami i przenośną próbką.
- Etap 2 (silniki): Qwen3-TTS (VoiceDesign), Chatterbox Multilingual, XTTS-v2 (NC, za bramką), opcjonalnie F5/OpenAudio.

### 5. Porządki

- Nieśledzony katalog `omnivoice-gallery/` w repo: dodać do `.gitignore`
  albo usunąć.
- Kolejny stable upstreamu: merge PR `sync: upstream vX.Y.Z → dev` według
  `CLAUDE.local.md`, potem testy obszarów z haków.

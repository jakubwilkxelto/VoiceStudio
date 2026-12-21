# Agenci głosowi w stylu ElevenLabs Agents (fork A1–A7)

> **Stan (2026-12-21): plan zatwierdzony, implementacja nie rozpoczęta.**
> Pierwszy krok to A0 (dokumenty). Kod od A1, na gałęzi `feat/agents`.

## Context

Bieżąca roadmapa (`docs/fork/ROADMAP.md`) jest wstrzymana od 2026-12-21. Celem
jest, żeby workflowy forka działały jak **ElevenLabs Agents** (ElevenAgents):
agent głosowy, którego rozmowę układa się grafem (subagenci, warunki, narzędzia,
koniec), dostępny w przeglądarce, w widgecie na obcej stronie, przez telefon i jako
czat/API, z historią i analizą rozmów.

Ustalenia z analizy:
- **Dwa różne „workflowy” w ElevenLabs.** *Agent Workflows* to graf **rozmowy na
  żywo** (wykonywany tura po turze). *Routines* (beta od 7.12.2026) to wyzwalacz +
  kroki HTTP/Tool/Agent/Outbound call. Nasze obecne workflowy (G1–G6) odpowiadają
  **Routines**, nie agentom.
- **Upstream ma większość klocków:** `CallAgent` (`backend/services/telephony/agent.py`:
  energetyczny `Endpointer` → ASR po wypowiedzi → strumień LLM → TTS zdaniami,
  barge-in, `guard_sensitive`, podsumowanie), Twilio (`telephony_twilio.py`,
  `session.run_call` z protokołem `Responder`), `/ws/tts` z `SentenceChunker`,
  `llm_backend.chat_messages_stream`, `services/aec.py` (`NlmsEchoCanceller`),
  mikrofon strumieniowy w `features/transcriptions/live-dictation.ts`.
  Specyfikacja `docs/specs/02-conversational-agent.md` (Proposed, niezbudowana)
  opisuje pętlę `/ws/converse`. Bierzemy z niej projekt pętli, bez kopiowania.
- **Fork ma:** krok Agent z narzędziami HTTP/MCP (`backend/xelto/workflows/agent.py`,
  `outbound.py`, `mcp_client.py`, `secrets.py`), LLM-y przez umiejętności
  (`services/llm_skills.resolve_skill_client`), Ollamę z Bielikiem/Qwen3
  (`feat/engine-catalog`), tożsamość na WebSocketach (`xelto/middleware.py`).
- **Brakuje:** wykonawcy grafu rozmowy, wywołań narzędzi w trakcie rozmowy ze
  strumieniem, modelowego VAD, kanału w przeglądarce, widgetu, przypisania telefonu
  do agenta i użytkownika (dziś Twilio jest adminowe i wspólne), historii rozmów
  per użytkownik, analizy po rozmowie.

Decyzje (2026-12-21):
- nowa sekcja **Agenci**, obecne Workflow zostają jako odpowiednik Routines
  i łączą się z agentami;
- kanały: przeglądarka, widget, telefon (Twilio), czat tekstowy / API;
- LLM lokalne (Ollama) i chmurowe (dostawcy skonfigurowani przez admina), wybór
  per agent i per subagent;
- w zakresie: **historia i analiza rozmów**. RAG, testy agenta i transfery (do
  agenta i na numer) idą do ROADMAPY jako kolejne etapy.

Ograniczenia, o których trzeba powiedzieć wprost:
- polski nie ma strumieniowego ASR: rozpoznanie po końcu wypowiedzi (faster-whisper
  / Parakeet v3 na GPU), przerwa między końcem mowy a głosem agenta ok. 1–2 s
  zamiast ok. 0,5 s w ElevenLabs;
- jeden GPU dzieli ASR, TTS i (przy Ollamie) LLM, więc liczba równoczesnych
  rozmów musi być ograniczona;
- nie odtwarzamy modelu turn-takingu ElevenLabs, Scribe ani ich ~24 gotowych
  integracji; zamiast integracji są narzędzia webhook i MCP.

Zakres trybu: **tylko multiuser** (jak G2–G6), bo wymaga serwera. Desktop bez zmian.
Gałąź `feat/agents` od `dev` (po merge'u `feat/engine-catalog`, bo potrzebuje
Ollamy z katalogu), jeden commit na etap. Zasady `CLAUDE.local.md`: nowy kod
w `backend/xelto/agents/` i `electron/src/renderer/src/xelto/agents/`, w plikach
upstreamu tylko haki `XELTO:` dopisane do rejestru.

## A0. Dokumenty (pierwszy krok, bez kodu)

- `docs/fork/plans/voice-agents.md`: ten plan (nie `agents.md`: na Windowsie to ta sama nazwa co `AGENTS.md`, czytany przez narzędzia jako instrukcje).
- `docs/fork/ROADMAP.md`:
  - nagłówek: prace z sekcji „Do zrobienia” wstrzymane na rzecz agentów (data);
  - nowa pozycja na górze „Do zrobienia”: **Agenci (A1–A7)** z linkiem do planu;
  - nowa sekcja „Agenci: kolejne etapy” z odłożonymi rzeczami:
    - baza wiedzy (RAG) per agent i subagent, lokalne embeddingi;
    - testy agenta: symulowany rozmówca, sprawdzanie odpowiedzi i wywołań narzędzi,
      testy z prawdziwych rozmów;
    - transfer do innego agenta (z transkryptem) i transfer na numer (Twilio,
      ciepły/zimny);
    - dalej: wersje agenta i podział ruchu, procedury, węzeł „Zadzwoń” w workflowie
      z wyborem agenta w kampaniach (połączenia wsadowe), strumieniowy ASR dla PL,
      wykrywanie poczty głosowej, DTMF, wiele głosów w jednym agencie,
      słowniki wymowy, SIP;
  - wpis do tabeli „Zrobione” dopiero po wdrożeniu etapów.

## A1. Model agenta, zapis, edytor (bez rozmowy)

**Backend** `backend/xelto/agents/`: `model.py` (pydantic), `store.py`,
`endpoints.py` (`/api/xelto/agents…`), `compile.py` (walidacja grafu).
Migracja `x00NN_agents` (następny wolny numer po `feat/engine-catalog`):
`xelto_agent` (id, owner sub, nazwa, dokument JSON, `updated_at`),
`xelto_agent_tool` (narzędzia wielokrotnego użytku per użytkownik).
Tabele per user przez `db_scope` jak `xelto_workflow_*`.

**Dokument agenta** (pola jak w ElevenLabs, nazwy po naszemu):
- języki: domyślny + dodatkowe, pierwsza wiadomość per język; wykrywanie języka
  jako narzędzie systemowe;
- prompt systemowy, pierwsza wiadomość, zmienne `{{nazwa}}` z wartościami
  domyślnymi; systemowe `system__*` (kanał, czas, `caller_id`, id rozmowy);
  sekrety `{{secret.X}}` tylko w nagłówkach narzędzi (istniejące `secrets.py`);
- LLM: umiejętność lub dostawca + model, temperatura;
- głos: profil (z wariantami językowymi `xelto/profile_variants.py`) i silnik;
- ASR: model (domyślnie faster-whisper / Parakeet v3 dla PL);
- tura: cisza końca wypowiedzi (`patient|normal|eager` → ms), przerywanie
  wł./wył., limit czasu tury z frazą „jesteś tam?”, maks. czas rozmowy
  (domyślnie 600 s), ujawnienie AI (jak `disclosure` w telefonii);
- narzędzia przypięte do agenta;
- kanały: widget (wł./wył., dozwolone domeny), numer telefonu, tylko tekst;
- analiza: kryteria sukcesu, pola danych, webhook po rozmowie, workflow po rozmowie,
  nagrywanie wł./wył., retencja.

**Graf rozmowy** (`workflow: {nodes, edges}`, start zawsze istnieje):

| Węzeł | Działanie |
|---|---|
| Start | wejście; rozmowa zaczyna się w subagencie po nim |
| Subagent | dopisuje lub zastępuje prompt, zmienia LLM, głos, zestaw narzędzi; prowadzi rozmowę |
| Powiedz | stały tekst (per język) albo wiadomość LLM z opisu |
| Narzędzie | wywołuje narzędzie zawsze; wyjścia „sukces” i „błąd” |
| Ustaw zmienne | przypisania do zmiennych przy każdym przejściu |
| Uruchom workflow | wywołuje workflow (Routine) użytkownika z wejściem ze zmiennych; wynik do zmiennej |
| Koniec | kończy rozmowę (z ostatnią wiadomością) |

Krawędzie: bezwarunkowa, warunek LLM (zdanie), wyrażenie na zmiennych
(`eq/neq/gt/lt/contains/all_of/any_of`), wynik narzędzia. Kolejność krawędzi
z węzła = priorytet; dozwolone krawędzie wsteczne, zakaz pętli na siebie i podwójnej
krawędzi tej samej pary (jak w ElevenLabs). Walidacja w `compile.py`, ta sama
w UI (wspólny JSON jak `step_types.json`).

**Narzędzia** (`xelto_agent_tool`):
- webhook: metoda, URL, parametry path/query/body z typem i opisem (LLM wyciąga
  wartość albo bierze ze zmiennej), nagłówki z sekretami, mapowanie pól odpowiedzi
  do zmiennych (ścieżka z kropkami); wysyłka przez `outbound.py` (lista hostów
  operatora, limity, bez przekierowań);
- MCP: serwer z `mcp_store.py`, lista dozwolonych narzędzi;
- workflow: istniejący workflow jako narzędzie (sync z limitem czasu, potem „wynik
  później”);
- systemowe: zakończ rozmowę, pomiń turę, wykryj/zmień język, ustaw zmienne;
- ustawienia narzędzia: fraza podczas czekania, czy można przerwać, limit czasu.

**UI** `electron/src/renderer/src/xelto/agents/`: strona `/agents` (lista, „Nowy agent”
z 3 szablonami: recepcja, wsparcie, umówienie wizyty) i `/agents/$id` z kartami
Agent, Workflow, Narzędzia, Kanały, Historia, Analiza. Edytor grafu na tym samym
React Flow i stylach węzłów co Workflow (bez wspólnego dokumentu). Haki upstreamu:
`routes/index.ts` (trasy), `workspace-menu.tsx` (pozycja „Agenci”),
`command-palette-dialog.tsx`; teksty w `i18n/xelto` z parytetem locale.

## A2. Silnik rozmowy i kanał tekstowy

`backend/xelto/agents/runtime.py`: `Conversation`, niezależna od kanału.
- **Stan:** bieżący węzeł, zmienne, transkrypt (jeden dla całej rozmowy), log
  narzędzi, ścieżka węzłów.
- **Tura:** tekst użytkownika → wyrażenia z bieżącego węzła (bez LLM) → jeśli brak
  przejścia: **jedno** wywołanie LLM subagenta ze strumieniem i narzędziami,
  w których są też przejścia z warunkami LLM jako narzędzia `goto_*` (opis = warunek).
  Dzięki temu decyzja o przejściu nie kosztuje osobnego wywołania. Po przejściu
  węzły Powiedz / Narzędzie / Ustaw zmienne / Uruchom workflow wykonują się same
  do następnego subagenta albo końca.
- **LLM ze strumieniem i narzędziami:** `agents/llm.py` na kliencie OpenAI-compatible
  z `resolve_skill_client` (jak `workflows/agent.py`), składanie `tool_calls`
  ze strumienia, `<think>` wycinane, limity wywołań na turę. Zdania tekstu idą od
  razu do kanału (`SentenceChunker`), narzędzia w trakcie z frazą czekania.
- **Bezpieczeństwo:** `guard_sensitive` z telefonii na wyjściu, limit tur, czasu
  i tokenów.
- **Kanał tekstowy:** WebSocket `/api/xelto/agents/{id}/converse?mode=text` oraz
  REST `POST …/conversations` i `POST …/conversations/{cid}/messages`
  (konto serwisowe i Bearer jak dziś w API workflowów).
- **Zapis tur** od razu (A5 dokłada analizę): `xelto_conversation`,
  `xelto_conversation_turn` (rola, tekst, węzeł, wywołania narzędzi, przerwane).
- **UI:** panel „Testuj” po prawej w edytorze agenta: czat, bieżący węzeł podświetlony
  na grafie, zmienne, wywołania narzędzi.

## A3. Rozmowa głosowa w przeglądarce

- `backend/xelto/agents/voice.py`: kanał głosowy dla `Conversation`. PCM16 16 kHz
  z mikrofonu → VAD → ASR po wypowiedzi (`services/asr_backend`, model z ustawień)
  → tura → TTS zdaniami (te same funkcje co `tts_stream.render_stream_sentence`)
  → PCM do klienta. Ramki zdarzeń jak w specyfikacji 02 (`state`, `partial`,
  `final`, `token`, `start_audio`, `interrupted`, `turn_done`, `error`).
- **VAD:** Silero VAD (ONNX, onnxruntime jest w zależnościach); wagi jako pobranie
  modelu z Hugging Face przy pierwszym użyciu (dozwolone wywołanie) albo w obrazie
  Dockera. Zapas: energetyczny `Endpointer` z telefonii.
- **Przerywanie:** w przeglądarce `getUserMedia({echoCancellation: true})` (AEC
  przeglądarki); serwer przerywa przy mowie trwającej dłużej niż próg podczas
  mówienia agenta: anuluje strumień LLM, czyści kolejkę TTS, wysyła `interrupted`,
  zapisuje wypowiedzianą część. `NlmsEchoCanceller` jako opcja, jeśli AEC
  przeglądarki nie wystarczy.
- **Klient:** `xelto/agents/conversation-socket.ts` (mikrofon na bazie
  `live-dictation.ts`), `conversation-player.ts` (odtwarzanie PCM bez przerw,
  `flush()`), widok rozmowy z kulą stanu i transkryptem na żywo w panelu „Testuj”.
- **Pojemność:** limit równoczesnych rozmów głosowych na serwer (zmienna
  środowiskowa, domyślnie 2) i komunikat „zajęte”.
- Rozgrzanie ASR/TTS/LLM przy otwarciu panelu, żeby pierwsza tura nie czekała
  na ładowanie modeli.

## A4. Telefon (Twilio)

- Jeden hak `XELTO:` w `services/telephony/calls.py` (`connect_stream`): gdy sesja
  jest powiązana z agentem forka, zwraca `XeltoPhoneResponder` (protokół
  `Responder`: `speak()`, `on_inbound_audio()`) zamiast `CallAgent`.
  Responder przerabia μ-law 8 kHz na wejście `Conversation` (`telephony/audio.py`)
  i z powrotem, z `Clear`/`Mark` przy przerwaniu.
- **Tożsamość:** bramka Twilio działa poza middleware forka, więc responder
  uruchamia rozmowę w `use_identity(właściciel agenta)`.
- **Numery:** konto Twilio konfiguruje admin (bez zmian upstreamu); nowa tabela
  `xelto_agent_number` (numer → agent → właściciel), przypisanie przez admina
  w Ustawieniach. Połączenie przychodzące na przypisany numer idzie do agenta.
- **Wychodzące:** z karty Kanały, z API i z workflowu: krok `call` (dziś szkic)
  dostaje wybór agenta i zmienne i staje się wykonywalny na serwerze.
- Polityka tras: `/calls*` zostaje adminowe; nowe trasy agentów per user.

## A5. Historia i analiza rozmów

- **Lista i szczegóły** (karta Historia + globalna „Rozmowy”): kanał, czas, stan,
  powód końca, transkrypt z węzłami i narzędziami, nagranie, zmienne, wynik analizy.
  Filtry: agent, kanał, wynik, „przeszło przez węzeł”.
- **Nagrania:** opcja per agent (domyślnie wył.; stereo: rozmówca / agent),
  w katalogu danych użytkownika; retencja w dniach (domyślnie 30), sprzątanie
  przy starcie i co dobę. Ujawnienie nagrywania jak `disclosure_announces_recording`.
- **Analiza po rozmowie** (kolejka zadań, po zakończeniu): jedno wywołanie LLM
  z transkryptem zwraca kryteria (sukces / porażka / nieznane + uzasadnienie)
  i pola danych (string / number / boolean / enum z opisem) jako JSON ze schematem.
  Podsumowanie jak `calls._summarize`.
- **Po rozmowie:** webhook z podpisem HMAC (jak `X-Xelto-Signature` w workflowach)
  i/lub uruchomienie wybranego workflowu z transkryptem, zmiennymi i danymi
  na wejściu (odpowiednik wyzwalacza „conversation ended” w Routines).
- Proste statystyki agenta: liczba rozmów, średni czas, odsetek sukcesu,
  wejścia w węzły.

## A6. Widget na obcej stronie

- `GET /widget/agent.js`: web component `<xelto-agent agent="publiczne-id">`
  z przyciskiem i rozmową głosową lub tekstową, atrybuty na zmienne. Kod
  w `electron/src/renderer/src/xelto/agents/widget/` budowany osobnym wejściem Vite
  (bez reszty aplikacji).
- **Sesja publiczna:** `POST /api/xelto/public/agents/{public_id}/session` → krótki
  token rozmowy → WebSocket z A2/A3. Sprawdzenie `Origin` z listą domen agenta,
  limity: rozmowy na minutę per IP i per agent, równoczesne rozmowy, maks. czas.
  Rozmowa liczy się jako rozmowa właściciela agenta (jego tożsamość i GPU).
- Zmiany w `xelto/policy.py` (publiczne trasy) i Caddy (`deploy/`): wystawienie
  tylko `/widget/*` i `/api/xelto/public/*`, CORS dla dozwolonych domen.
- Karta Kanały: włącznik, domeny, fragment HTML do skopiowania, podgląd.

## A7. Połączenie z Workflow (Routines)

- Narzędzie i węzeł „Uruchom workflow” (A1/A2): wykonanie przez
  `WorkflowRunner` jako właściciel, wejście ze zmiennych, wynik do zmiennej.
- Wyzwalacz „po rozmowie” (A5) w ustawieniach agenta.
- Krok `call` w workflowie (A4) zaczyna rozmowę telefoniczną z agentem.
- Szablon workflowu: „Po rozmowie: podsumowanie → HTTP do CRM”.

## Kolejność i zależności

A0 → A1 → A2 → A3 → A5 → A4 → A6 → A7. Każdy etap ma działać sam:
po A2 jest używalny agent tekstowy z API, po A3 głosowy w przeglądarce.
Telefon i widget potrzebują historii i limitów, więc idą po A5.

## Pliki krytyczne

- Nowe: `backend/xelto/agents/{model,store,compile,runtime,llm,voice,phone,analysis,public,endpoints}.py`,
  migracje `backend/xelto/migrations/versions/x00NN_*.py`,
  `electron/src/renderer/src/xelto/agents/**`.
- Haki: `backend/xelto/__init__.py` / `install.py` (rejestracja tras),
  `backend/xelto/policy.py`, `backend/services/telephony/calls.py` (`connect_stream`),
  `routes/index.ts`, `workspace-menu.tsx`, `command-palette-dialog.tsx`,
  `workflow-model.ts` (krok `call`), `tests/fixtures/api_routes.txt`,
  `tests/test_api_route_inventory.py` (`_ROUTE_FLOOR`), `deploy/` (Caddy).
- Do ponownego użycia: `xelto/workflows/{outbound,mcp_client,mcp_store,secrets,agent,service}.py`,
  `services/llm_skills.py`, `services/telephony/{agent,session,audio,calls}.py`
  (`Endpointer`, `guard_sensitive`, `render_ulaw`, `Responder`, `_summarize`),
  `api/routers/tts_stream.py` (`render_stream_sentence`), `services/asr_backend.py`,
  `services/aec.py`, `features/transcriptions/live-dictation.ts`,
  `xelto/profile_variants.py`.
- Rejestr haków w `CLAUDE.local.md` i `docs/fork/CHANGES.md` aktualizowane w każdym
  etapie; nowa strona `docs/fork/voice-agents.md` (instrukcja: Ollama, głos, Twilio, widget).

## Weryfikacja

- **Testy backendu** (`tests/xelto_fork/test_agents_*.py`): walidacja grafu
  (pętle, podwójne krawędzie, wyrażenia); runtime z fałszywym LLM (strumień
  z `tool_calls` i `goto_*`) przechodzi przez Powiedz → Narzędzie (sukces/błąd)
  → Ustaw zmienne → Koniec; przerwanie w połowie zdania zapisuje część; izolacja:
  `bob` nie widzi agentów ani rozmów `alice`; publiczna sesja odrzuca obcy `Origin`
  i przekroczony limit; responder telefonu na nagranym strumieniu μ-law;
  migracje upgrade na kopii bazy.
- **Testy frontu** (`bun run test`, `typecheck`, `locale:check`): edytor grafu
  (kontrola połączeń), odtwarzacz PCM (`flush`), parser ramek.
- **Docker multiuser** (komenda z `CLAUDE.local.md`), na prawdziwych modelach:
  1. agent „Recepcja PL” z Bielikiem/Qwen3 przez Ollamę, głos z wariantem PL:
     rozmowa tekstowa i głosowa w panelu Testuj, przerwanie agenta w pół zdania;
  2. warunek LLM przenosi do subagenta „Umówienie”, narzędzie webhook (testowy
     serwer na liście hostów) zapisuje wynik w zmiennej, Koniec rozłącza;
  3. ten sam agent z dostawcą chmurowym ustawionym przez admina;
  4. Historia: transkrypt, nagranie, kryteria i dane, webhook po rozmowie
     i workflow po rozmowie;
  5. widget na lokalnej stronie testowej z innej domeny, odrzucenie domeny spoza listy;
  6. Twilio (konto testowe): połączenie przychodzące na przypisany numer
     i wychodzące z kroku `call` w workflowie;
  7. pomiar przerwy koniec mowy → pierwszy dźwięk (PL i EN) zapisany w planie.

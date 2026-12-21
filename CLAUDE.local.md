# Fork XELTO — reguły nadrzędne wobec CLAUDE.md

Ten plik istnieje tylko w forku `jakubwilkxelto/VoiceStudio`; upstream
(`debpalash/VoiceStudio`) go nie zna, więc mergowanie upstreamu go nie nadpisze.
Gdy reguła stąd koliduje z `CLAUDE.md` / `AGENTS.md`, wygrywa ten plik.

## Model pracy

- Fork rozwija własne funkcje. **Nie wysyłamy PR-ów do upstreamu**, tylko pobieramy
  i mergujemy jego zmiany.
- Remote'y: `origin` = fork, `upstream` = oryginał.
- Gałęzie:
  - `main` — czyste lustro `upstream/main`, tylko fast-forward, zero własnych commitów.
  - `dev` — gałąź domyślna forka: **wyłącznie wydania stable upstreamu** (tagi
    `vX.Y.Z` bez sufiksu) + własne funkcje. Nigdy nie merguj do `dev` gałęzi `main`
    ani bet (`vX.Y.Z-beta.N`).
  - `build` — źródło buildów; dostaje `dev` wyłącznie przez ręczny PR `dev → build`.
  - `feat/*`, `fix/*` — od `dev`, mergowane do `dev`.
  - `sync/vX.Y.Z` — ręczny sync: od `dev`, z merge'em tagu upstreamu, PR do `dev`.

## Synchronizacja z upstreamem

**Wszystkie workflowy w forku są celowo wyłączone, także nasze `xelto-*`**
(decyzja z 2026-12-17). Nie włączaj ich bez pytania. Sync robimy ręcznie:

```sh
git ls-remote --tags upstream 'v*'      # najnowszy tag bez sufiksu
git fetch --no-tags upstream tag vX.Y.Z
git checkout dev && git pull && git checkout -b sync/vX.Y.Z
git merge --no-ff vX.Y.Z
# ...rozwiąż, dostosuj fork, przetestuj...
git push -u origin sync/vX.Y.Z          # potem PR do dev
```

Workflow dodany przez upstream pojawia się w forku jako aktywny. Wyłączone
Actions w ustawieniach repo (Settings → Actions → General) obejmują też takie.

PR merguj **tylko przez „Create a merge commit”** (squash/rebase = te same
konflikty przy każdym kolejnym syncu).

Wyłączony automat `.github/workflows/xelto-upstream-sync.yml` (plik zostaje,
gdyby miał wrócić) robił to samo:

1. wyłącza wszystkie workflowy upstreamu w forku (aktywne zostają tylko `xelto-*`),
2. przesuwa `main` fast-forwardem na `upstream/main` (tagów do forka nie pushuje),
3. gdy upstream ma nowszy tag stable niż `dev`, ustawia `sync/upstream-stable` na
   ten tag i otwiera/aktualizuje PR `sync: upstream vX.Y.Z → dev`.

Lustro `main` przesuwaj przy okazji synca:

```sh
git fetch --no-tags upstream
git checkout main && git merge --ff-only upstream/main && git push origin main
```

- Nie pushuj tagów upstreamu do forka (`git push --tags`) — fork ich nie trzyma.
- Konflikty w `bun.lock` / `uv.lock`: nie scalaj ręcznie — weź wersję upstreamu,
  potem `bun install` / `uv lock`, żeby dołożyć zależności forka.
- Po merge'u: testy dotkniętych obszarów (`uv run pytest tests/...`,
  `bun run test`, `bun run typecheck`).

## Jak pisać kod, żeby merge był tani

- Nowa logika w **nowych plikach** (nowy router, serwis, silnik, widok, komponent).
- W plikach upstreamu tylko **cienkie punkty zaczepienia** (rejestracja routera,
  wpis w nawigacji, import) — po kilka linii, oznaczone komentarzem `XELTO:`, żeby
  było je łatwo znaleźć (`git grep "XELTO:"`) i przenieść przy konflikcie.
- Nie refaktoryzuj ani nie formatuj kodu upstreamu przy okazji.
- Nie zmieniaj wersji w `package.json` / `pyproject.toml` / `backend/core/version.py`
  — idą za upstreamem.
- Nie edytuj `CHANGELOG.md` ani `changelog.d/` — zmiany forka opisuj w
  `docs/fork/CHANGES.md`.
- Nie usuwaj plików upstreamu (np. workflowów) — są wyłączone w ustawieniach
  GitHuba, a usunięcie dawałoby konflikty. Własne workflowy nazywaj
  `.github/workflows/xelto-*.yml`.
- Każdy punkt zaczepienia w kodzie upstreamu dopisz do rejestru poniżej.

## Które reguły z CLAUDE.md nie obowiązują w forku

- Wszystko o PR-ach do upstreamu, harvestowaniu CodeRabbit/Greptile, merge queue,
  CLA i checku `commit-identity`.
- Wydania i kanały dystrybucji (GitHub Release, GHCR/Docker Hub, sklepy, beta
  channel, release notes) — fork ich nie publikuje.
- „Start from the latest main” w wersji upstreamu — zastępuje go sekcja
  *Synchronizacja z upstreamem* powyżej.

## Które reguły z CLAUDE.md nadal obowiązują

- Parytet platform (macOS / Windows / Linux) dla domyślnych funkcji.
- Local-first: żadnych nowych wywołań sieciowych bez wyraźnej zgody użytkownika.
- Lokalizacja: teksty UI przez i18n (`t('...')`), parytet katalogów locale.
- Zmiany schematu bazy wyłącznie przez alembic, z działającym upgrade.
- Kompatybilność z istniejącymi danymi `omnivoice_data/` i zainstalowanymi silnikami.
- Jakość poprawek: przyczyna źródłowa + test regresyjny.
- Electron to jedyne UI desktop/web; mobile — wspólny kontrakt `mobile/contract/SPEC.md`.

## Uruchomienie w Dockerze

Fork uruchamiamy **zawsze** przez compose multiuser z Keycloakiem — buduje obraz
z tej kopii roboczej. Nie podawaj `deploy/docker-compose.yml` z profilami
`cpu`/`gpu`: to compose upstreamu, pobiera gotowy obraz bez kodu forka.

Lokalnie (http://studio.localhost, logowanie na http://auth.localhost), Git Bash,
z katalogu `VoiceStudio/`:

```sh
docker compose --env-file deploy/keycloak/.env.local \
  -f deploy/docker-compose.keycloak.yml \
  -f deploy/keycloak/docker-compose.local.yml up -d --build
```

- Pierwszy raz: `cp deploy/keycloak/.env.local.example deploy/keycloak/.env.local` i uzupełnij.
- Logi: ta sama komenda z `logs -f` zamiast `up -d --build`; stop: `down`.
- Produkcja (TLS, prawdziwe domeny): `--env-file deploy/keycloak/.env` i tylko
  `-f deploy/docker-compose.keycloak.yml`. Szczegóły: `docs/fork/multiuser.md`.

## Rejestr punktów zaczepienia w kodzie upstreamu

| Plik | Co dodano | Funkcja forka |
|---|---|---|
| `backend/main.py` (po `app.add_middleware(ApiActivityMiddleware)`) | 2 linie: import i wywołanie `xelto.install(app)` | tryb multiuser (`backend/xelto/`, `docs/fork/multiuser.md`) |
| `pyproject.toml` (`dependencies`, po `cryptography`) | 1 linia: `pyjwt[crypto]` (+ 2 linie w `uv.lock`) | tryb multiuser: walidacja tokenów Keycloak |
| `electron/src/renderer/src/app.tsx` | import + `<XeltoOidcGate>` wokół `<WebAuthGate>` | tryb multiuser: logowanie (build web) |
| `electron/src/renderer/src/components/app-shell/account-corner.tsx` | import + `<XeltoUserMenu />` | tryb multiuser: menu użytkownika |
| `electron/src/renderer/src/features/settings/settings-page.tsx` | import + `useXeltoVisibleSettings(...)` wokół `extras` | tryb multiuser: ukrycie stron admina |
| `electron/src/renderer/src/features/settings/settings-nav.tsx` | import + `useXeltoPinned(...)` wokół `pinned` | tryb multiuser: ukrycie modeli/narzędzi/logów |
| `electron/src/renderer/src/components/command-palette-dialog.tsx` | import + `useXeltoCommands(...)` wokół listy poleceń w `matchingCommands` | tryb multiuser: ukrycie poleceń admina |
| `backend/core/db.py` (`get_db`) | import + `factory=` w `sqlite3.connect` + `on_connect(conn)` | tryb multiuser: rozdzielenie wierszy (`xelto/db_scope.py`) |
| `backend/core/tasks.py` (`add_task`, `worker`) | import + `capture()` w `add_task` + `enter(t)` w `worker` | tryb multiuser: tożsamość zadań w kolejce |
| `backend/services/dub_pipeline.py` (`get_job`) | import + `dub_job_visible(job_id)` na początku | tryb multiuser: właściciel jobów dubbingu w pamięci |
| `electron/src/renderer/src/features/settings/settings-preferences.tsx` (`AppearanceSettings`) | import + `useXeltoThemeLocked()` + `{!themeLocked && …}` wokół wiersza motywu i obu `<PalettePicker>` | tryb multiuser: jeden motyw |
| `.dockerignore` (po `node_modules/`) | komentarz + `**/node_modules/` | build obrazu z kopii roboczej (`electron/node_modules` hosta psuło `vite`) |
| `electron/src/renderer/src/components/setup-gate.tsx` (`SetupGate`) | import + `useXeltoSetup()` + warunek w efekcie `needed` + `<XeltoSetupPending />` | tryb multiuser: kreator raz na serwer, przez admina |
| `electron/src/renderer/src/components/app-shell/support-shortcut.tsx` (`SupportShortcut`) | import + `useXeltoProHidden()` + `{!proHidden && (…)}` wokół `<Tooltip>` z linkiem Pro | tryb multiuser: bez reklamy Pro (`xelto/pro-hidden.ts`) |
| `electron/src/renderer/src/features/settings/support-settings.tsx` (`SupportSettings`) | import + `useXeltoProHidden()` + `{!proHidden && (…)}` wokół sekcji `support-license` | tryb multiuser: bez reklamy Pro |
| `backend/services/tts_backend.py` (`_LAZY_REGISTRY`, `_INSTALL_HINTS`, `_ENGINE_DOCS`) | po 1 linii `"wilga": …` | silnik Wilga TTS (`backend/engines/wilga/`, `docs/fork/wilga.md`) |
| `pyproject.toml` (`dependencies`, po `pyjwt`) | 1 linia: `wilga>=0.3,<0.4` (+ wpis w `uv.lock`) | silnik Wilga TTS |
| `docs/features.yaml` (`tts_engines`, po `kittentts`) | `- id: wilga` + `doc:` | silnik Wilga TTS (wymagane przez `check-docs-drift.py`) |
| `backend/config/model_licenses.json` (koniec `models`) | rekord `lion-ai/wilga` (JSON, bez komentarza) | silnik Wilga TTS: bramka licencji CC BY-NC |
| `tests/test_model_license_workflow.py` (`test_production_rows_never_use_synthetic_positive_fixtures`) | `75 + 1` zamiast `75` (liczba rekordów licencji) | silnik Wilga TTS; przy konflikcie: liczba upstreamu `+ 1` |
| `docs/licensing/model-license-data.json` | plik generowany: rekord + nowy `registry_digest` | silnik Wilga TTS; przy konflikcie regeneruj (`scripts/generate_model_license_data.py`, potem LF) |
| `electron/src/renderer/src/features/workflows/workflows-page.tsx` (`onNodesChange`) | `&& !change.dragging` w filtrze pozycji | Workflow bez lagów: pozycja do dokumentu dopiero po upuszczeniu (fork G1) |
| `electron/src/renderer/src/features/workflows/workflows-page.tsx` (`WorkflowsPage`) | import + `<XeltoWorkflowsGate>` wokół `<WorkflowCanvas>` | tryb multiuser: workflowy na serwerze (`xelto/workflow-sync.tsx`, fork G3) |
| `electron/src/renderer/src/features/workflows/use-workflow-library.ts` (`retryCleanup`) | zapis `localStorage` tylko przy niepustym `cleanup` | Workflow bez lagów (fork G1) |
| `electron/src/renderer/src/features/workflows/use-workflow-library.ts` (koniec hooka) | 2 importy + `useXeltoDebouncedStorage(...)` zamiast efektu zapisu + `useXeltoWorkflowSync(...)` | Workflow bez lagów (`xelto/debounced-storage.ts`) i workflowy na serwerze (fork G1, G3) |
| `backend/api/routers/dub_core.py` (import, `_transcribe_chunk`, pętla fragmentów, zapis joba, pełny ASR, 3 zdarzenia `final`) | import + `language_probability` w wyniku fragmentu + `_xelto_votes` zamiast „pierwszy fragment” + 2× `_xelto_record_language` + `source_lang_warning` w `final` (A4) | język mówiony z głosowania (`xelto/dub_language.py`, fork A1) |
| `backend/api/routers/dub_generate.py` (`_run_dub`, `_fingerprint_for_segment`) | 3 importy + `_xelto_clamp_to_media` przed `cue_issues` + `_xelto_check_source_language` przed `_untranslated_track_error` + `_xelto_engine = …` tuż przed `_fingerprint_for_segment` + `engine=_xelto_engine` | fork B1, A2, D1 |
| `backend/services/dub_pipeline.py` (`replace_source_segments`) | import + `_xelto_clamp_to_media(segments, job.get("duration"))` | przycięcie końca segmentu do długości nagrania (`xelto/dub_timing.py`, fork B1) |
| `backend/services/incremental.py` (`segment_fingerprint`, `plan_incremental`) | import + parametr `engine` + `payload.update(_xelto_engine_payload(engine))` po całym bloku `voice_match` (za `source_window`) | silnik w odcisku segmentu (`xelto/dub_engine.py`, fork D1) |
| `backend/api/routers/tools.py` (`plan_incremental`) | import + `engine=_xelto_dub_engine_key()` | fork D1 |
| `electron/src/renderer/src/lib/api/client.ts` (`detailToString`) | import + `\|\| xeltoDubErrorMessage(detail)` | komunikat `dub_source_language_mismatch` (`xelto/dub-errors.ts`, fork A2) |
| `electron/src/renderer/src/features/dub/dub-session.ts` (narracja) | import + `clampDubBlocksToMedia(...)` wokół `consolidateDubCaptions` | fork B1 (`xelto/dub-media-clamp.ts`) |
| `backend/api/routers/dub_translate.py` (`_resolve_source_lang`) | import + `_xelto_remember_source(...)` przy jawnym `source_lang` | zmieniony język źródłowy trafia do joba (fork A4) |
| `backend/services/translation_engines.py` (`list_engines`) | import + `**_xelto_llm_reason(e, configured)` | powód niegotowości tłumacza LLM (`xelto/translation_reason.py`, fork C1) |
| `electron/src/renderer/src/features/dub/dub-url-form.tsx` | import + `<XeltoLinkSourceLanguage>` nad Ingest | język mówiony przy imporcie z linku (fork A3) |
| `electron/src/renderer/src/features/dub/dub-url-form.test.tsx` (mock `react-i18next`) | `i18n: { language, dir }` w mocku | fork A3: formularz ma `LanguagePicker` |
| `electron/src/renderer/src/features/dub/dub-source-panel.tsx` | 2 importy + `useXt()` + `spoken={xeltoSpokenLabel(...)}` + `<XeltoSourceLanguageChange>` | wykryty język i jego zmiana (`xelto/dub-source-language.tsx`, fork A4) |
| `electron/src/renderer/src/features/dub/dub-session.ts` (zdarzenie `final` transkrypcji) | import + `noteXeltoSourceWarning(...)` | ostrzeżenie o niepewnym wykryciu (`xelto/source-warning.ts`, fork A4) |
| `electron/src/renderer/src/features/dub/dub-generation-review.tsx` | import + typ `issues` + `<XeltoPlanIssues>` + `!serverIssues.length` przy pojedynczym „Przejdź” | lista segmentów blokujących plan (`xelto/plan-issues.tsx`, fork B2) |
| `electron/src/renderer/src/features/dub/dub-translator-menu.tsx` | 2 importy + `useXt()` + `xeltoEngineDetail(...)` w `detail` + `<XeltoLlmSetupItem>` | opis niegotowego tłumacza LLM i Agenta (`xelto/llm-setup.tsx`, fork C1/C2) |
| `electron/src/renderer/src/features/dub/dub-translation-panel.tsx` | `\|\| provider?.id === 'openai'` w `agent` | instrukcje stylu dla każdego LLM (fork C2) |
| `electron/src/renderer/src/components/app-shell/workspace-menu.tsx` (`NavigationLink`) | import + `useXeltoNavHint(to)` + `title` + linia w `TooltipContent` | opisy Klonuj/Projektuj (`xelto/nav-hints.ts`, fork E5) |
| `electron/src/renderer/src/features/home/home-page.tsx` | import + 2× `useXeltoNavHint` + `?? ` w opisach kart | fork E5 |
| `electron/src/renderer/src/features/design/design-page.tsx` (`save`) | import + `useXeltoUseInClone()` + drugi argument `toast.success` | „Użyj w Klonuj” (`xelto/use-in-clone.ts`, fork E5) |
| `electron/src/renderer/src/features/clone/clone-page.tsx` (`selectedVoice`) | import + `xeltoCloneUsable(profile)` | Klonuj przyjmuje zaprojektowane głosy (fork E5) |
| `electron/src/renderer/src/components/app-shell/use-workspace-sidebar.ts` | import + `useXeltoNarrowViewport()` + `\|\| narrowViewport` w `wantsRail` + `setOpen` przez `xeltoSidebarPatch` | panel boczny nie zwija się sam (`xelto/sidebar-preference.ts`, fork H1) |
| `electron/src/renderer/src/lib/store/workspace.ts` (`read`) | odczyt `expandedLibraryContext` | fork H1 |
| `electron/src/renderer/src/features/dub/dub-generation-review.tsx` (krok Audio) | import + `<XeltoDubEngine />` pod podpowiedzią narracji | silnik głosu i klonowanie w dubbingu (`xelto/dub-engine.tsx`, fork D2) |
| `electron/src/renderer/src/features/dub/dub-narration-panel.tsx` | import + `<XeltoNarrationTimesNotice>` zamiast czerwonego `<div role="alert">` z `dub.compare_mismatch` | ręczne czasy narracji jako informacja (`xelto/narration-notice.tsx`, fork B3) |
| `electron/src/renderer/src/features/design/design-page.tsx` (`DesignPage`) | import + `useXeltoDesignSeed(...)` + ziarno z `seedForTake` w `onSynthesize` + `<XeltoKeepSeed>` przy polu ziarna + `<XeltoLongTextHint>` nad licznikiem znaków | nowe ziarno na ujęcie i podpowiedź długiego tekstu (`xelto/design-seed.tsx`, fork E1) |
| `electron/src/renderer/src/features/design/design-page.tsx` (`descriptionStatus`) | 2 importy + `useXt()` + `xeltoDescriptionStatus(...) ?? (…)` wokół tekstu upstreamu | rozpoznane cechy opisu (`xelto/describe-status.ts`, fork E2) |
| `electron/src/renderer/src/features/workflows/workflow-model.ts` (`StepSetupIssue`, `stepSetupIssue`) | `\| 'draft'` w typie + `case 'agent': case 'call': return 'draft'` | szkice blokują „Uruchom” (fork G4; tekst `workflow_run` w `i18n/xelto`, `UPSTREAM_GROUPS` w `xelto/i18n.ts`) |
| `electron/src/renderer/src/components/app-shell/use-workspace-sidebar.test.tsx` | `viewport()` z szerokością + test „carries a manual expansion…” zamiast „does not carry…” + test < 900 px | fork H1: nowe zachowanie |
| `electron/src/renderer/src/features/dub/dub-translator-menu.tsx` | import + `<XeltoQualityHint>` pod kafelkami jakości | opis trybu jakości i jego koszt (`xelto/quality-hints.tsx`, fork C4) |
| `electron/src/renderer/src/features/dub/dub-timing-panel.tsx` | import + `<XeltoAutoFitHint>` pod przełącznikiem `auto_fit_overflow` | przełącznik bez wpływu w Lip sync / Stretch video (fork C4) |
| `electron/src/renderer/src/features/dub/dub-translation-panel.tsx` | import + `<XeltoTranslationOptions>` nad „Więcej” | przełączniki LLM w panelu i szacunek wywołań (`xelto/translation-options.tsx`, fork C3) |
| `electron/src/renderer/src/features/dub/dub-project-guide.tsx` (`dubGuideState`, `DubProjectGuide`) | 2 importy + `xeltoGuideCompleted(...)` zamiast `voice && script` + `useXt()` + `xeltoGuideHint(...) ??` w podpowiedzi kroku | skrypt narracji kończy krok „Tekst” (`xelto/guide-steps.ts`, fork B4) |
| `electron/src/renderer/src/features/dub/dub-project-guide.test.tsx` | `'text'` zamiast `'voice'` + asercja `completed` | fork B4: nowe zachowanie |
| `backend/services/text_normalization.py` (import, `normalize_for_tts`) | import + `_xelto_prepare_for_normalization(...)` przed `normalize_text` | typografia i język przy „Auto” (`xelto/text_typography.py`, fork E4) |
| `backend/services/sidecar_install.py` (import, `_step_fetch_weights`) | import + `_XeltoWeightsProgress(job, wdir)` + `.expect(expected)` + `.stop()` w `finally` | postęp pobierania wag z dysku (`xelto/weights_progress.py`, fork D4) |
| `electron/src/renderer/src/features/settings/engine-install.tsx` | import + `xelto_weights` w typie statusu + `<XeltoEngineInstallProgress>` | pasek postępu wag (`xelto/engine-install-progress.tsx`, fork D4) |
| `backend/main.py` (wywołanie `_xelto_install(app)`) | tylko komentarz: `install` dodaje też trasy forka | fork E3: `xelto.install` rejestruje `/dub/speaker-profile/{job_id}` w każdym trybie |
| `tests/fixtures/api_routes.txt` | linia `POST /dub/speaker-profile/{job_id}` | fork E3; przy konflikcie: linia upstreamu + ta jedna |
| `electron/src/renderer/src/features/dub/casting-board.tsx` | import + `<XeltoSaveSpeakerVoice>` przy mówcy (gdy jest `jobId`) | zapis głosu mówcy z dubbingu (`xelto/save-speaker-voice.tsx`, fork E3) |
| `electron/src/renderer/src/features/clone/voice-setup.tsx` | 2 importy + `xeltoCloneUsable` w filtrze listy + `<XeltoCloneVoiceSources />` pod „Dodaj głos” | skąd wziąć głos, głosy z Projektuj na liście (`xelto/clone-voice-sources.tsx`, fork E3) |
| `electron/src/renderer/src/features/clone/voice-setup.test.tsx` | fikstura „No clip” (klon bez nagrania) zamiast profilu design | fork E3: głosy z Projektuj są na liście |
| `electron/src/renderer/src/features/workflows/workflow-title-bar.tsx` | import + `<XeltoServerRunButton />` między „Uruchom” a „Duplikuj” | uruchomienie na serwerze i webhook, tylko multiuser (`xelto/workflow-server-run.tsx`, fork G2) |
| `electron/src/renderer/src/features/workflows/workflow-model.ts` (`StepKind`, `STEP_KINDS`, `WorkflowStep`, parser biblioteki, `StepSetupIssue`, `stepSetupIssue`) | import + `'http'` w typie i liście + pole `http?` + `...xeltoParseStep(step)` + `'http'` w `StepSetupIssue` + `case 'http'` → `xeltoHttpIssue(step)` | krok „Narzędzie HTTP”, tylko serwer (`xelto/workflow-http-step.tsx`, fork G2.2) |
| `electron/src/renderer/src/features/workflows/workflow-step-node.tsx` (`STEP_ICONS`, `stepSummary`) | import + `http: XeltoHttpIcon` + `case 'http'` → `xeltoHttpSummary(step)` | fork G2.2 |
| `electron/src/renderer/src/features/workflows/workflow-step-palette.tsx` (`GROUPS`, `WorkflowStepPalette`) | import + `'http'` w grupie z warunkiem + `useXeltoStepAvailable()` i `group.filter(available)` + `<XeltoPaletteHint kind={kind} />` w podpowiedzi | kafel HTTP tylko w multiuser (fork G2.2) |
| `electron/src/renderer/src/features/workflows/workflow-inspector.tsx` | import + `<XeltoHttpStepFields step onChange />` pod `WorkflowInputs` | pola kroku HTTP (fork G2.2) |
| `electron/src/renderer/src/features/workflows/workflow-model.ts` (G2.3) | import z `xelto/workflow-tool-steps` + `'mcp'` w `StepKind`/`STEP_KINDS` + pola `mcp?`, `agent?` + `...xeltoParseToolStep(step)` + `'mcp' \| 'agent'` w `StepSetupIssue` + `case 'agent'` → `xeltoAgentIssue` (osobno od `call`) + `case 'mcp'` → `xeltoMcpIssue` | krok MCP i wykonywalny Agent (fork G2.3); przy konflikcie z G4: `call` zostaje `'draft'` |
| `electron/src/renderer/src/features/workflows/workflow-step-node.tsx` (G2.3) | import + `mcp: XeltoMcpIcon` + `case 'mcp'` → `xeltoMcpSummary` | fork G2.3 |
| `electron/src/renderer/src/features/workflows/workflow-step-palette.tsx` (G2.3) | import + `'mcp'` w grupie + `xeltoIsDraft(kind)` zamiast `['agent', 'call'].includes(kind)` przy `workflows.local_draft` | Agent nie jest szkicem w multiuser (fork G2.3) |
| `electron/src/renderer/src/features/workflows/workflow-inspector.tsx` (G2.3) | import + `<XeltoToolStepFields step onChange />` | pola kroku MCP i Agenta (fork G2.3) |
| `backend/api/routers/batch.py` (import, `_run_batch_pipeline_leased`, `download_batch_output`) | import + `_xelto_audio_only(...)` przed `_mix` (wynik audio dla pliku bez wideo) + `_xelto_download_kind(path, filename)` | dubbing audio bez obrazu (`xelto/batch_audio.py`, fork G4.1) |
| `electron/src/renderer/src/features/workflows/workflow-model.ts` (G4) | import z `xelto/workflow-media-steps` + `'dub' \| 'audiobook' \| 'mix' \| 'export'` w `StepKind`/`STEP_KINDS`/`StepSetupIssue` + pola `dub? book? mix? export?` + `...xeltoParseMediaStep(step)` + 4× `case` → `xeltoMediaIssue` | kroki Dubbing, Audiobook, Miks, Eksport (fork G4) |
| `electron/src/renderer/src/features/workflows/workflow-step-node.tsx` (G4) | import + 4 ikony w `STEP_ICONS` + 4× `case` → `xeltoMediaSummary` | fork G4 |
| `electron/src/renderer/src/features/workflows/workflow-step-palette.tsx` (`GROUPS`) | grupa `['dub', 'audiobook', 'mix', 'export']` (widoczność i podpis „tylko serwer” z `SERVER_ONLY` w `xelto/workflow-http-step.tsx`) | fork G4 |
| `electron/src/renderer/src/features/projects/project-actions.ts` (`reveal`) | import + `if (xeltoDownloadExport(record)) return;` | eksport z workflowu pobierany zamiast „Pokaż w folderze” (fork G4.4) |
| `electron/src/renderer/src/features/projects/project-library-rows.tsx` (przycisk eksportu) | import + `<XeltoExportLabel record>` wokół ikony i etykiety | „Pobierz” dla eksportu z workflowu (fork G4.4) |
| `electron/src/renderer/src/features/workflows/workflows-page.tsx` (`WorkflowCanvas`) | 2 importy + `useXeltoConnectionRules(document)` + `{...xeltoRules}` na `<ReactFlow>` + `<XeltoWorkflowHeaderActions … />` w `WorkspaceHeader` | kontrola połączeń, „Mapa kroków”, „Historia” (fork G5) |
| `electron/src/renderer/src/hooks/use-engines.ts` (`useEngines`) | import + `const data = useXeltoEnginesView(query.data)` zamiast `query.data` w wyniku | silnik wybrany na ekranie Mowa z tekstu jako aktywny (`xelto/tts-engine-choice.ts`, fork V1) |
| `electron/src/renderer/src/hooks/use-generate.ts` (`engineId`) | import + `xeltoPinnedEngine(...) ??` na początku wyboru silnika ujęcia | fork V1: ujęcie przypięte do wybranego silnika |
| `electron/src/renderer/src/features/clone/clone-page.tsx` (`ClonePage`) | 2 importy + `useXeltoTtsScope()` + `xeltoTitle ?? t('clone.title')` w `<h1>` | fork V1: zakres wyboru silnika, tytuł „Mowa z tekstu” |
| `electron/src/renderer/src/features/clone/action-bar.tsx` (`Overrides`, `ActionBar`) | 3 importy + `useEngines().activeTts` + `xeltoSliderApplies(...)` w filtrze suwaków „Zaawansowane” + `<XeltoTtsEnginePicker>` w osobnym wierszu nad wierszem kontrolek + `w-full … @md/composer:w-auto` na kontenerze akcji + `flex-1 … @md/composer:flex-none` na przycisku Synthesize | fork V1: wybór silnika (`xelto/tts-engine-picker.tsx`), suwaki OmniVoice tylko dla OmniVoice |
| `electron/src/renderer/src/components/app-shell/workspace-menu.tsx` (`NavigationLink`) | `useXeltoNavT(to)` zamiast `useTranslation()` | fork V1: nazwa „Mowa z tekstu” dla `/clone` (`xelto/nav-hints.ts`) |
| `electron/src/renderer/src/features/home/home-page.tsx` | `useXeltoNavLabel('/clone')` + `cloneLabel ??` w etykiecie karty | fork V1 |
| `electron/src/renderer/src/components/command-palette-dialog.tsx` | import + `useXeltoNavLabel('/clone')` + `xeltoCloneLabel ??` w etykiecie + słowo `'tts'` | fork V1 |
| `electron/src/renderer/src/features/gallery/gallery-page.tsx` (`GalleryPage`) | 2 importy + `useState<XeltoGalleryZone>(xeltoInitialZone)` + `xeltoGalleryZones([...])` + `<XeltoNewVoiceMenu>` w nagłówku + gałąź `zone === 'mine' ? <XeltoMyVoices />` | „Moje głosy” i „Nowy głos” w Galerii (`xelto/my-voices.tsx`, `xelto/new-voice-menu.tsx`, fork V2) |
| `electron/src/renderer/src/features/clone/voices-sidebar.tsx` (`SavedVoices`, wiersz biblioteki) | import + `{library && <XeltoVoiceReach profile />}` pod datą | plakietka „działa w” i języki wariantów (`xelto/voice-reach.tsx`, fork V2/V3) |
| `electron/src/renderer/src/features/clone/clone-page.tsx` (`ClonePage`) | import + `useXeltoAddVoiceRequest(() => setChangingVoice(true))` | „Nowy głos → Sklonuj z nagrania” otwiera wybór głosu (`xelto/add-voice-request.ts`, fork V2) |
| `electron/src/renderer/src/features/clone/edit-profile.tsx` | import + `<XeltoVoiceLanguages>` po polu języka | warianty językowe głosu (`xelto/voice-languages.tsx`, fork V3) |
| `electron/src/renderer/src/features/clone/edit-profile-replace.test.tsx` | `vi.mock('@/xelto/voice-languages', …)` | fork V3: sekcja ma własne zapytania |
| `backend/api/routers/generation.py` (`_resolve_profile_conditioning`, koniec) | import + `return _xelto_variant(row, out)` | wariant językowy zamiast referencji bazowej (`xelto/profile_variants.py`, fork V3) |
| `backend/api/routers/dub_generate.py` (import, `_gen` w `_run_dub`, `preview_segment`) | import + 2× `ref_audio, ref_text = _xelto_variant_ref(…)` | fork V3: wariant w dubbingu i podglądzie segmentu |
| `backend/api/routers/openai_compat.py` (`create_speech`) | import + `_xelto_variant(row["id"], kw)` | fork V3: wariant w `/v1/audio/speech` |
| `backend/api/routers/tts_stream.py` (`build_stream_kwargs`) | import + `_xelto_variant(row["id"], kw)` | fork V3: wariant w `/ws/tts` i telefonii |
| `backend/api/routers/batch.py` (B5) | import `xelto.batch_dub` + `KEY` w `_RECORD_FIELDS`, `restore_interrupted_jobs` i nowym zadaniu + `transcribe(…)` zamiast `backend.transcribe` + `check_source_language` przed `if not source_lang` + `_xelto_base_voice` i `voice_for_language` w pętli języków + `slot_fields` i `translate_options` w `TranslateRequest` (zamiast `quality="fast"`) + `fit_speech` zamiast `target_samples_seg = …` + pole `xelto_options` i `parse_options` w `enqueue_batch_job` | Batch na poziomie Dubbingu (`xelto/batch_dub.py`, fork B5) |
| `electron/src/renderer/src/features/batch/batch-page.tsx` | 3 importy + `useXt()`, `useXeltoBatchOptions()` + `isXeltoBatchMedia` w `addFiles` + `XELTO_MEDIA_ACCEPT` + `xeltoOptions.request(…)` w `enqueueVideos` + `xeltoBatchFilename` + teksty `batch.add_media`/`drop_media` + `<XeltoBatchOptions>` + `<XeltoBatchJobNotes>` w karcie | fork B5 (`xelto/batch-options.tsx`, `xelto/batch-job-info.tsx`) |
| `electron/src/renderer/src/features/batch/enqueue.ts` | parametr `xeltoOptions` + pole `xelto_options` | fork B5 |
| `electron/src/renderer/src/features/batch/batch-job-failure.tsx` | import + `<XeltoBatchLanguageFix>` | wybór języka i ponowienie (fork B5) |
| `tests/fixtures/api_routes.txt` | `POST /batch/source-language/{job_id}` | fork B5 |
| `tests/fixtures/api_routes.txt` | 5 linii tras wariantów (`/profiles/{profile_id}/variants…`, `/profiles-variants`) | fork V3; przy konflikcie: `uv run python scripts/dump_api_routes.py`, potem LF |
| `electron/src/renderer/src/routes/index.ts` | `XeltoVoiceDesignPage` (lazy) + wpis w `PAGES` + `xeltoVoiceDesignRoute` (`/voice-design`) + wpis w `addChildren` | nowe Projektuj (`xelto/voice-design/`, fork V4) |
| `electron/src/renderer/src/components/app-shell/workspace-menu.tsx` (`Destination`, `voiceDestinations`, `iconMotion`) | `'/voice-design'` w typie + destynacja „Projektuj” na `/voice-design` + wpis `iconMotion` | fork V4 (kolor ikony w `xelto/voice-design/voice-design.css`) |
| `electron/src/renderer/src/features/home/home-page.tsx` (karta Projektuj) | `to: '/voice-design'` | fork V4 |
| `electron/src/renderer/src/components/app-shell/workspace-menu.tsx` (N1) | import + `XeltoAudioRoute` w `Destination` + 3 wpisy w `iconMotion` + `useXeltoGroupT()` zamiast `useTranslation()` w `NavigationGroup` + `<NavigationGroup label="nav.audio">` po Dubbingu | grupa „Audio” i nazwa „Studio” (`xelto/audio-nav.ts`, fork N1) |
| `electron/src/renderer/src/components/app-shell/workspace-menu.test.tsx` (`orders the compact rail…`) | `'nav.audio'` po `'nav.dub'` | fork N1: nowe zachowanie |
| `electron/src/renderer/src/components/app-shell/use-workspace-sidebar.ts` (`SECONDARY_ROUTES`) | import + `...XELTO_AUDIO_ROUTES` | fork N1 |
| `electron/src/renderer/src/components/command-palette-dialog.tsx` (N1) | import + `useXeltoAudioCommands(…)` + `...xeltoAudioCommands` przed `integrations` | fork N1 |
| `electron/src/renderer/src/routes/index.ts` (N1, N2) | 3 strony (lazy) + wpisy w `PAGES` + 3 trasy (`/voice-changer`, `/voice-isolator`, `/sound-effects`) + wpisy w `addChildren` | strony „Audio” (`xelto/audio-pages.tsx`, `xelto/voice-isolator.tsx`, fork N1, N2) |
| `electron/src/renderer/src/features/tools/tools-page.tsx` | import + `useXeltoToolVisible()` w filtrze narzędzi + `{!XELTO_AUDIO_PAGES && (<>…</>)}` wokół przycisków Convert i Sound effects | fork N1 |
| `tests/fixtures/api_routes.txt` | `GET /audio-isolation/status`, `POST /audio-isolation` | izolator głosu (`backend/xelto/voice_isolator.py`, fork N2) |
| `electron/src/renderer/src/features/clone/clone-page.tsx` (N3, N4) | 2 importy + `cloneBlocker` z `useGenerateClone` + `useXeltoQuickStart(…)` + `<XeltoTtsPanelButtons>` zamiast przycisku „Ostatnie ujęcia” (i bez `setLibraryTab`) + `<XeltoTtsSidePanel>` po ostatnim `WorkspacePane` | panel „Ustawienia / Historia” (`xelto/tts-side-panel.tsx`, fork N3) i szybki start (fork N4) |
| `electron/src/renderer/src/features/clone/action-bar.tsx` (N3) | import + `useXeltoTtsPanelShown()` + `{!xeltoPanel && …}` przy `<XeltoTtsEnginePicker>` i `<VoiceControls />` | fork N3: ustawienia są w panelu |
| `electron/src/renderer/src/features/clone/voices-sidebar.tsx` (`RecentTakes`) | `export` | fork N3 |
| `electron/src/renderer/src/features/home/home-page.tsx` (N4) | import + `<XeltoHomeQuickStart />` nad `home-launcher` | szybki start (`xelto/home-quick-start.tsx`, `xelto/quick-start.ts`, fork N4) |
| `electron/src/renderer/src/features/workflows/workflow-model.ts` (G6) | import z `xelto/workflow-ai-steps` i `xeltoServerSteps` + `'llm' \| 'isolate' \| 'sfx'` w `StepKind`/`STEP_KINDS`, `'llm' \| 'sfx'` w `StepSetupIssue` + pola `llm?`, `sfx?` i `'openai'` w `provider` + `...xeltoParseAiStep(…)` w `makeStep` i parserze + `'openai'` w parserze + `!xeltoServerSteps()` w `freeOutput` + `\|\| xeltoServerSteps()` przy `start`/`audio` i 2× `case` → `xeltoAiIssue` w `stepSetupIssue` | nowe kroki, równoległe gałęzie, wejście podawane przy uruchomieniu (fork G6.2–G6.4) |
| `electron/src/renderer/src/features/workflows/workflow-step-node.tsx` (G6) | 2 importy + 3 ikony + 3× `case` → `xeltoAiSummary` + `<XeltoNodeResult>` na końcu `workflow-node__body` | stan i wynik na kroku (`xelto/workflow-node-result.tsx`, fork G6.2) |
| `electron/src/renderer/src/features/workflows/workflow-step-palette.tsx` (`GROUPS`, G6) | grupa `['llm', 'isolate', 'sfx']` | fork G6.4 |
| `electron/src/renderer/src/features/workflows/workflow-inspector.tsx` (G6) | 2 importy + `<XeltoAiStepFields>` + `<XeltoStepResult>` | fork G6.2, G6.4 |
| `electron/src/renderer/src/features/workflows/workflow-inputs.tsx` | import + opcja `openai` (LLM) w silniku tłumaczenia + warunek przy `local_translation` | fork G6.4 |
| `electron/src/renderer/src/features/workflows/workflow-title-bar.tsx` (G6) | import + `useXeltoCanvas()` + `<XeltoRunControls>` zamiast przycisku „Uruchom”, gdy jest canvas serwera | fork G6.2 |
| `electron/src/renderer/src/features/workflows/workflows-page.tsx` (G6) | import + `<XeltoCanvasRunProvider document>` wokół `.workflow-page` + `<XeltoCanvasStatus />` w `<ReactFlow>` | uruchamianie z canvasu (`xelto/workflow-canvas-run.tsx`, fork G6.2) |
| `electron/src/renderer/src/features/workflows/workflow-template-picker.tsx` | import + `useXeltoWorkflowTemplates()` przed szablonami upstreamu | szablony (`xelto/workflow-templates.ts`, fork G6.5) |
| `electron/src/renderer/src/features/home/home-page.test.tsx` (`separates three primary creation actions…`) | `'/voice-design'` zamiast `'/design'` w oczekiwanych linkach | fork V4: nowe zachowanie |
| `electron/src/renderer/src/features/settings/settings-page.tsx` (`SettingsPage`) | import + `...XELTO_SETTINGS_PAGES` w liście podanej do `useXeltoVisibleSettings` | strona Ustawienia → Katalog silników (`xelto/engine-catalog/`, fork K4) |
| `electron/src/renderer/src/routes/index.ts` (K4) | `xeltoEngineCatalogRoute` (`/settings/engine-catalog`, `SettingsPage`) + wpis w `addChildren` | fork K4 |
| `tests/fixtures/api_routes.txt` | 4 linie `/xelto/engine-catalog…` | fork K4; przy konflikcie: `uv run python scripts/dump_api_routes.py`, potem LF |
| `tests/test_api_route_inventory.py` (`_ROUTE_FLOOR`) | `410` zamiast `400` | trasy forka podnoszą liczbę tras ponad 10% tolerancji; przy konflikcie: wyższa z wartości |
| `backend/services/sidecar_install.py` (`SPECS`), `backend/services/tts_backend.py` (`_REGISTRY`, `_INSTALL_HINTS`) | **bez zmian w pliku**: `xelto.engine_catalog.registry` dopisuje wpisy w trakcie działania | silniki z manifestów (fork K3); po syncu sprawdzić `tests/xelto_fork/test_engine_catalog.py`, bo zmiana nazwy lub kształtu tych słowników nie da konfliktu |
| `backend/services/model_acceptance.py` (`_registry`) | **bez zmian w pliku**: `xelto.engine_catalog.licences` owija funkcję, dokładając rekordy licencji z manifestów | bramka licencji dla silników z katalogu (fork K3); jak wyżej, pilnuje tego test |

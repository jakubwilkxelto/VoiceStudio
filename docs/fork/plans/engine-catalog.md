# Katalog silników instalowanych z UI (TTS, STT, audio, LLM)

## Context

Etap 2 planu [`voice-engines.md`](voice-engines.md) zakładał dodawanie silników po
jednym według wzoru Wilgi ([`../wilga.md`](../wilga.md)). Każdy taki silnik to
zmiany w kodzie w około 8 miejscach: `SPECS`, `_LAZY_REGISTRY`, `_INSTALL_HINTS`,
`_ENGINE_DOCS`, `models.yaml`, `model_licenses.json`, `docs/features.yaml`
i rejestr haków. Chcemy zamiast tego mechanizmu, w którym **admin instaluje
silniki i LLM-y przez UI**, a nie przez pliki konfiguracyjne i zmienne
środowiskowe.

**Decyzje użytkownika (2026-12-18):**
- serwer ma NVIDIA 24 GB+;
- LLM-y działają w **kontenerze Ollama**;
- najpierw mechanizm, potem 2–3 silniki jako dowód, że działa;
- admin może importować **własny manifest** (tylko admin).

**Reguły forka** (`CLAUDE.local.md`): nowa logika w `backend/xelto/`
i `electron/src/renderer/src/xelto/`, w kodzie upstreamu tylko cienkie haki
`XELTO:` dopisane do rejestru, teksty przez `useXt()`, każdy krok to osobna
gałąź `feat/*` od `dev`.

Stan: plan zatwierdzony 2026-12-18. K1–K4 wdrożone na gałęzi
`feat/engine-catalog` (opis dla administratora: [`../engine-catalog.md`](../engine-catalog.md)).
Chatterbox Multilingual sprawdzony na prawdziwym GPU. Dalej: K5 (Ollama),
XTTS-v2, FireRedTTS3.

**Zmiany względem planu przy wdrożeniu:**
- `probe` przyjmuje listę modułów: `resemble-perth` połyka własny błąd importu
  (brak `pkg_resources` w setuptools 81+), więc Chatterbox sprawdza też moduł
  znaku wodnego i instaluje `setuptools<81`.
- Plik `--overrides` dla uv jest podawany jako URI `file://`: uv dzieli
  ścieżkę z tej opcji po spacjach (`C:\Users\Jan Kowalski`).
- Torch w overrides dostaje ten sam build co wymagania bezpośrednie
  (`+cu128`/`+cpu`); plik jest zapisywany przy sprawdzeniu hosta, przed instalacją.
- Trasy katalogu: `GET /xelto/engine-catalog`, `POST …/validate`,
  `POST …/manifests`, `DELETE …/manifests/{engine_id}`. Zapis manifestu ma
  bramkę `require_desktop` (w multiuser: admin, `FORK_INSTALL_ROUTES`
  w `xelto/engine_install.py`).
- K5 (Ollama) wdrożone: usługa w compose (sieć `llm`, bez portu, obraz po
  digest), trasy `POST …/ollama/{engine_id}/pull` i `DELETE …/ollama/{engine_id}`
  (admin), manifesty Bielik 11B v3, Qwen3 14B, Gemma 3 12B. PLLuM pominięty:
  tylko nieoficjalne konwersje GGUF.
- `openai-http` wdrożone tylko dla TTS (STT z takiego serwera to już
  ustawienie upstreamu), bez klonowania, tylko sieć prywatna.

- XTTS-v2 wdrożony i sprawdzony (PL, klon CS, bramka licencji).
- **FireRedTTS3 wstrzymany** (sprawdzone 2026-12-18, repo `FireRedTeam/FireRedTTS3`,
  wagi HF `dcf1bdcd…`, 20,8 GB razem): nie ma go na PyPI (tylko git + `requirements.txt`,
  bez pakietu), wymaga `flash_attn==2.8.3` wpisanego na sztywno (kompilacja albo
  koło z adresu URL, którego schemat manifestu celowo nie przyjmuje), działa tylko
  na CUDA, Base i Instruct po ~8,5 GB + kodek 3,8 GB (~13–16 GB VRAM na wariant),
  `generate_tts` w Instruct ma niepoprawiony błąd (#5), a klonowanie autorzy
  opisują jako „solely for academic research” (pytania #12, #14, #16 bez
  odpowiedzi). Wymaga rozszerzenia manifestu o źródło git i sprawdzenia na
  serwerze z 24 GB; nie da się go przetestować na laptopie (RTX 4060 8 GB, Windows).

**Decyzje bezpieczeństwa (2026-12-18):**
- Ollama tylko w sieci wewnętrznej, bez opublikowanego portu.
- Endpointy `openai-http` tylko do sieci prywatnej; publiczne adresy,
  localhost i link-local (metadane chmury) odrzucane.
- Kontener jako root: osobny etap utwardzania (ROADMAP → 5); do tego czasu
  ryzyko opisane w `docs/fork/engine-catalog.md`.

## Stan dzisiaj

- **Rejestry są w Pythonie, ale to zwykłe słowniki** i da się je uzupełniać
  w trakcie działania:
  - `tts_backend._LAZY_REGISTRY` / `_REGISTRY`
    (`backend/services/tts_backend.py:4241`, `:4357`), `_INSTALL_HINTS` :4384,
    `_ENGINE_DOCS` :4438. Razem około 23 silników TTS;
  - `sidecar_install.SPECS` (`backend/services/sidecar_install.py:481`,
    dataclass `SidecarSpec` :118). 11 silników z instalacją jednym kliknięciem;
  - `asr_backend._REGISTRY` (`backend/services/asr_backend.py:3342`).
- **Instalator** (`sidecar_install`) ma gotowe kroki: preflight, źródło, venv
  przez uv, pakiety (torch CUDA/CPU/ROCm), weryfikacja, wagi z HF i `_persist`
  bez restartu. Fork dokłada postęp wag (`backend/xelto/weights_progress.py`,
  D4) i instalację przez admina w Dockerze (`backend/xelto/engine_install.py`).
- **Protokół sidecara:** `backend/services/subprocess_backend.py` (JSON
  w ramkach przez stdin/stdout). Podklasa nadpisuje tylko `venv_python()`
  i `sidecar_script()`. Wzory: `backend/engines/indextts/`,
  `backend/engines/moss_sfx/`, testowy `backend/engines/_echo/`.
- **UI:** `features/settings/model-list/engine-family-list.tsx` z `EngineInstall`
  (instalacja, naprawa, usunięcie), licencją i wyborem silnika. Przycisk
  instalacji (`one_click_install`) działa tylko dla TTS (`tts_backend.py:4497`).
- **Licencje:** `backend/services/model_acceptance.py` blokuje **użycie** modelu
  NC aż do akceptacji, a nie samą instalację.
- **LLM:** `backend/services/llm_providers.py` ma dostawcę Ollama
  (`localhost:11434`). Brakuje pobierania modeli i kontenera.
- **Nadal ręcznie:** `VOICESTUDIO_QWEN_CUDA_MODEL`, `OMNIVOICE_SHERPA_MODEL`,
  `OMNIVOICE_RVC_*`, `OMNIVOICE_COSYVOICE_GGUF_DIR`, a silniki ASR instaluje się
  jako extras pip.

## Rozwiązanie

### K1. Manifest silnika (YAML)

- Katalog forka: `backend/xelto/engine_catalog/manifests/*.yaml`.
- Import admina: `<data>/xelto/engine_catalog/custom/*.yaml`.
- Pola:
  - `id`, `kind` (`tts | asr | separation | vc | sfx | music | llm`), `name`,
    `summary: {en, pl}`;
  - `license: {id, commercial, url, gated, terms}`, z którego w trakcie
    działania powstaje rekord licencji;
  - `languages`, `capabilities` (`cloning`, `voice_design`,
    `instruct_vocabulary`, `emotion`, `streaming`);
  - `requirements: {cuda, vram_gb, disk_gb, cpu_ok}`;
  - `runtime`, jeden z wariantów:
    - `sidecar`: `{python, packages[], git{url, commit}?, torch: cuda|cpu,
      weights{repo, revision, allow_patterns}, adapter}`;
    - `openai-http`: `{base_url, model, voice?, api_key_secret?}`. Dowolny
      serwer zgodny z OpenAI (vLLM-Omni, SGLang-Omni, Speaches) w osobnym
      kontenerze: TTS przez `/v1/audio/speech`, STT przez
      `/v1/audio/transcriptions`;
    - `ollama`: `{model}`, np. `SpeakLeash/bielik-11b-v3.0-instruct:Q4_K_M`.
- Walidacja pydantic w `backend/xelto/engine_catalog/schema.py`. Odrzucane są
  pola nieznane, adapter spoza listy oraz URL-e `git`/`weights` inne niż
  `https://`.

### K2. Generyczny sidecar i adaptery

- `backend/xelto/engine_catalog/runner.py`: skrypt sidecara uruchamiany w venv
  silnika, zgodny z protokołem `subprocess_backend.py`. Ładuje adapter po nazwie.
- `backend/xelto/engine_catalog/adapters/<name>.py`: cienka klasa z metodami
  `load(weights_dir, device)`,
  `synthesize(text, language, ref_audio, ref_text, instruct, params)`,
  `transcribe(...)` i `separate(...)`.
- Manifest wskazuje tylko **adapter dostarczony z forkiem**. Własny manifest
  admina może zmienić wersje, pakiety, wagi i fine-tune, ale nie wnosi własnego
  kodu. Nowy rodzaj modelu oznacza nowy adapter, czyli PR do forka.

### K3. Rejestracja bez nowych haków w upstreamie

`xelto.install(app)` (istniejący hak w `backend/main.py`) wywołuje
`engine_catalog.register_all()`, które:
- buduje `SidecarSpec` z manifestu i wstawia go do `sidecar_install.SPECS`;
- tworzy dynamicznie podklasę backendu sidecara z flagami z manifestu i wpisuje
  ją do `tts_backend._REGISTRY`, `_INSTALL_HINTS` i `_ENGINE_DOCS`. ASR trafia
  do `asr_backend._REGISTRY`;
- wpisuje rekord licencji do mechanizmu `model_acceptance`. Jeśli loader czyta
  tylko JSON, potrzebny będzie jeden hak `XELTO:` w loaderze.

Do sprawdzenia przy wdrożeniu:
- czy jakiś konsument kopiuje te słowniki przy imporcie (wtedy hak w tym
  miejscu, dopisany do rejestru);
- `one_click_install` dla ASR: hak w liście silników ASR według wzoru z TTS
  (`tts_backend.py:4497`).

### K4. UI: Ustawienia → „Katalog silników” (tylko admin)

- `electron/src/renderer/src/xelto/engine-catalog/`, strona dodana do ustawień
  przez istniejący hak `useXeltoVisibleSettings`.
- Karty pogrupowane według `kind`. Filtry: „mówi po polsku”, „użytek
  komercyjny”, „mieści się w GPU” (VRAM z `/system`).
- Plakietki: licencja (NC i gated wyróżnione), języki, VRAM, dysk.
- Instalacja, naprawa i usuwanie przez reużycie `EngineInstall`
  i `xelto/engine-install-progress.tsx`.
- „Importuj manifest”: plik YAML z podglądem i walidacją; wymaga potwierdzenia,
  bo uruchamia `pip install`.
- „Dodaj endpoint”: formularz `openai-http`; klucz trafia do sekretów.
- Zainstalowany silnik pojawia się sam w Ustawienia → Modele, w pickerze Mowy
  z tekstu (V1) i w Projektuj (V4).

### K5. LLM przez Ollama

- `deploy/docker-compose.keycloak.yml`: usługa `ollama` (GPU, wolumen na
  modele, tylko sieć wewnętrzna). Backend dostaje
  `OLLAMA_BASE_URL=http://ollama:11434`.
- `backend/xelto/ollama_admin.py` (router, tylko admin):
  - lista modeli (`/api/tags`);
  - pobranie modelu (`/api/pull`, postęp jako zdarzenia SSE);
  - usunięcie modelu;
  - „ustaw jako dostawcę” (`llm.active_provider=ollama` i model).
- Manifesty `kind: llm`: Bielik 11B v3 (PL), PLLuM-12B-instruct, Qwen3 14B
  (CS/DE), Gemma 3 12B.
- Pobieranie z rejestru Ollama tylko po kliknięciu admina (local-first:
  wyraźna zgoda).

### K6. Pierwsza fala silników (dowód działania mechanizmu)

| Silnik | Rodzaj | Licencja | Dlaczego |
|---|---|---|---|
| Chatterbox Multilingual V3 | tts / sidecar | MIT | PL, lekki, suwak ekspresji; repo zarchiwizowane w 2026-08, więc przypinamy commit |
| XTTS-v2 (`coqui-tts`, idiap) | tts / sidecar | CPML (NC), za bramką | PL **i CS**, klon międzyjęzykowy |
| FireRedTTS3 Base + Instruct | tts / sidecar | Apache, ale klon „do badań”, więc za bramką | PL/CS/DE, projektowanie z opisu |
| Bielik 11B v3 | llm / ollama | Apache | tłumaczenie i skrypty po polsku |

VoxCPM2 (najlepszy permisywny model z PL) i Parakeet v3 są już w upstreamie
z instalatorem, więc ich nie dublujemy.

Kontrolki specyficzne dla silnika (np. ekspresja w Chatterbox): pole
`xelto_controls` z manifestu, renderowane generycznie w `VoiceControls` przez
`xelto/engine-controls.tsx` i przekazywane w `extras` do `generate()`.

### K7. Druga fala (osobne PR-y, bez zmian w mechanizmie)

- **STT:** Qwen3-ASR (Apache, PL); diaryzacja pyannote community-1 (gated)
  zamiast 3.1.
- **Separacja:** `audio-separator` (Mel-/BS-RoFormer) jako model do wyboru
  w Izolatorze głosu (fork N2).
- **Efekty dźwiękowe:** MMAudio (MIT); Stable Audio 3 Small (licencja
  community, za darmo do 1 mln $ przychodu).
- **Muzyka:** ACE-Step 1.5 (MIT), nowa strona w grupie „Audio”.
- **Zmiana głosu:** Seed-VC (GPL, tylko jako sidecar).
- **Opcjonalnie, NC za bramką:** Higgs Audio v3, Fish S2 Pro.
- **Qwen3-TTS** (bez PL) tylko jako `openai-http` przez vLLM-Omni. Zastępuje
  ręczne `VOICESTUDIO_QWEN_CUDA_MODEL`.

## Przegląd modeli (stan 2026-12)

Z wyszukiwania z 2026-12-18. Przed dodaniem każdego silnika sprawdzić aktualną
wersję, licencję i listę języków na karcie modelu. Część danych (VRAM, licencje
wag, polski) nie jest potwierdzona.

| Funkcja ElevenLabs | Model | Licencja | Polski |
|---|---|---|---|
| TTS, klon, projektowanie | VoxCPM2 (w upstreamie) | Apache | tak (bez CS) |
| | FireRedTTS3 | Apache, klon „do badań” | tak, także CS i DE |
| | Chatterbox Multilingual V3 | MIT, repo zarchiwizowane | tak (bez CS) |
| | XTTS-v2 | CPML, NC | tak, także CS |
| | Higgs Audio v3, Fish S2 Pro | NC | tak, najlepsza jakość |
| STT i podział na mówców | Whisper large-v3 + WhisperX, Parakeet-TDT v3 (w upstreamie), Qwen3-ASR, pyannote community-1 | MIT, CC-BY, Apache | tak |
| Izolator głosu | `audio-separator` (RoFormer, Demucs), DeepFilterNet | MIT; licencje checkpointów różne | bez znaczenia |
| Efekty dźwiękowe | MMAudio, Stable Audio 3 Small | MIT; community do 1 mln $ | bez znaczenia |
| Muzyka | ACE-Step 1.5, HeartMuLa | MIT, Apache | niepotwierdzone |
| Zmiana głosu | Seed-VC, RVC, OpenVoice v2 | GPL, MIT | bez znaczenia |
| Lip-sync | MuseTalk 1.5, LatentSync 1.6 (18 GB) | MIT, Apache (licencja wag niepewna) | bez znaczenia |
| LLM po polsku | Bielik 11B v3, PLLuM-12B, Qwen3 | Apache | tak |

**Bez polskiego:** Qwen3-TTS, CosyVoice3, IndexTTS2, Kokoro, Dia2, VibeVoice,
Kyutai TTS/STT, Voxtral Realtime. **Odpada:** HunyuanVideo-Foley (licencja
wyklucza UE), TangoFlux i MusicGen (NC).

Rozmowa w czasie rzeczywistym (jak ElevenLabs Agents): dla polskiego tylko
kaskada Parakeet v3 lub faster-whisper → Bielik/Qwen3 → strumieniowy VoxCPM2
lub Chatterbox. Modele end-to-end nie mają potwierdzonego polskiego.

## Pliki krytyczne

- **Nowe:** `backend/xelto/engine_catalog/{schema,registry,runner,router}.py`,
  `adapters/*.py`, `manifests/*.yaml`, `backend/xelto/ollama_admin.py`,
  `electron/src/renderer/src/xelto/engine-catalog/*`.
- **Haki (minimum):** ewentualnie loader licencji w `model_acceptance.py`, lista
  ASR (`one_click_install`), `tests/fixtures/api_routes.txt`,
  `deploy/docker-compose.keycloak.yml`.
- **Dokumentacja:** `ROADMAP.md`, `CHANGES.md` przy wdrożeniu, rejestr haków
  w `CLAUDE.local.md`, `docs/fork/<id>.md` dla silników z pierwszej fali.

## Kolejność PR-ów

1. K1 + K2 + K3: manifest, runner, rejestracja i Chatterbox jako pierwszy adapter.
2. K4: UI katalogu.
3. K5: Ollama.
4. XTTS-v2 i FireRedTTS3.
5. K7, każdy silnik osobno.

## Weryfikacja

- `uv run pytest tests/xelto_fork -q`:
  - walidacja manifestów (złe pola, adapter spoza listy);
  - rejestracja dynamiczna (silnik w `list_backends()`, spec w `SPECS`);
  - instalacja testowego manifestu z adapterem `_echo`;
  - rekord licencji NC blokuje generowanie do akceptacji.
- `bun run test`, `bun run typecheck`, `locale:check` w `electron/` (vitest
  katalogu: filtry, import, instalacja).
- Docker multiuser (komenda z `CLAUDE.local.md`):
  1. admin: Katalog → Chatterbox → Instaluj, pasek postępu wag;
  2. Mowa z tekstu: wybór Chatterbox, tekst PL z głosem z „Moich głosów”;
  3. XTTS-v2: bramka licencji przed pierwszym użyciem;
  4. Ollama: pobranie Bielika, ustawienie jako dostawcy, tłumaczenie dubbingu PL→EN;
  5. import własnego manifestu (inna rewizja wag Chatterbox);
  6. `alice` nie widzi katalogu.

# Wilga TTS (silnik forka XELTO)

[Wilga](https://huggingface.co/lion-ai/wilga) (lion-ai) to mały model TTS
w formacie ONNX: około 6 mln parametrów i 24 MB na język. Działa na CPU, bez
karty graficznej i bez PyTorcha, a generuje dźwięk 24 kHz mono. Polskie liczby,
daty, godziny i skróty czyta słownie, z odmianą („z 5 kotami” → „z pięcioma
kotami”).

| Język | Głosy (pierwszy jest domyślny) |
|---|---|
| polski `pl` | dorota, marta, zosia, nela, tomasz, kuba, jerzy |
| angielski `en` | emma, james, henry |

Wilga nie klonuje głosu i nie projektuje go z opisu. Próbka referencyjna
i polecenia stylu są pomijane, tak jak w KittenTTS.

## Licencja: CC BY-NC 4.0

Wagi są **tylko do użytku niekomercyjnego**. Do pracy komercyjnej albo dla
klientów potrzebna jest zgoda autorów (lion-ai). VoiceStudio pyta o akceptację
licencji przed pierwszym generowaniem, w tym samym oknie co przy innych modelach
niekomercyjnych. Akceptacja jest zapisana lokalnie; jej cofnięcie znowu blokuje
silnik.

## Użycie

1. Katalog modeli → TTS → **Wilga** → **Użyj** (albo `OMNIVOICE_TTS_BACKEND=wilga`).
2. Przy pierwszym generowaniu zaakceptuj licencję. Model danego języka pobiera
   się wtedy z Hugging Face (raz, około 24 MB).
3. Głos wybierasz na liście głosów silnika. Język bierze się z ustawienia
   języka; „Auto” oznacza polski.

W Dockerze (`deploy/docker-compose.keycloak.yml`) model trafia do pamięci
podręcznej HF na wolumenie `voicestudio-data` (`HF_HOME`), więc przetrwa
przebudowę obrazu.

## Jak to jest zbudowane

- `backend/engines/wilga/`: `WilgaBackend` (w procesie backendu) i
  `constants.py` (repo, przypięta rewizja, głosy).
- Pakiet `wilga` z PyPI jest zwykłą zależnością (`pyproject.toml`). Jego
  zależności (numpy, onnxruntime, huggingface_hub) VoiceStudio już ma.
- Rejestracja: jedna linia `XELTO:` w każdym z `_LAZY_REGISTRY`,
  `_INSTALL_HINTS` i `_ENGINE_DOCS` w `backend/services/tts_backend.py`. Do tego
  `- id: wilga` w `docs/features.yaml` (wymaga tego `scripts/check-docs-drift.py`).
- Licencja: rekord `lion-ai/wilga` w `backend/config/model_licenses.json`
  (`engines: ["wilga"]`, `review_status: noncommercial`) i wygenerowany
  `docs/licensing/model-license-data.json`. Bramkę włącza sam rekord, bez kodu.
- Testy: `tests/xelto_fork/test_wilga_backend.py`.

## Nowa wersja modelu

1. Nowy SHA rewizji (`https://huggingface.co/api/models/lion-ai/wilga` → `sha`)
   wpisz w `WILGA_REVISION` (`backend/engines/wilga/constants.py`) **i** w
   `runtime_revision`, `revision` i `evidence_url` rekordu `lion-ai/wilga`.
2. `uv run python scripts/generate_model_license_data.py`, a potem
   przekonwertuj wynik na LF (na Windows generator zapisuje CRLF).
3. Nowa wersja pakietu `wilga` może wymagać nowego modelu, bo sprawdza zgodność
   fonemów (`phoneme inventory differs`). Wersję pakietu i rewizję modelu
   podnoś razem.
4. Zmiana warunków licencji w rekordzie każe zaakceptować licencję ponownie.

## Przy syncu z upstreamem

Konflikt w `model_licenses.json` albo w `model-license-data.json`: weź wersję
upstreamu, dopisz z powrotem rekord `lion-ai/wilga` i zregeneruj plik pochodny.
Pin jest `external`, a nie `central`, żeby nie zmieniać liczby centralnych pinów
w teście upstreamu (`test_all_central_pins_preserved_and_from_one_registry`).
Test `test_production_rows_never_use_synthetic_positive_fixtures` liczy wszystkie
rekordy, więc ma u nas `75 + 1`. Przy konflikcie wpisz liczbę upstreamu `+ 1`.

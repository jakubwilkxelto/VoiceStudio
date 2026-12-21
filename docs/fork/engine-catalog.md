# Katalog silników (fork XELTO)

Silniki i modele, które administrator instaluje z UI: **Ustawienia → Katalog
silników**. Plan i decyzje: [`plans/engine-catalog.md`](plans/engine-catalog.md).

## Dla administratora

- Strona pokazuje silniki pogrupowane według rodzaju (mowa z tekstu,
  transkrypcja, izolacja głosu…), z językami, licencją, wymaganą pamięcią GPU
  i miejscem na dysku. Filtry: „Mówi po polsku”, „Użytek komercyjny”,
  „Mieści się na tym serwerze”.
- **Instaluj** tworzy osobny venv silnika w `<dane>/engines/<id>/`, instaluje
  pakiety z PyPI (torch w wersji dla tego serwera: CUDA 12.8, CPU albo ROCm),
  sprawdza import i pobiera wagi z Hugging Face w przypiętej wersji. Postęp
  widać na karcie. Po instalacji silnik jest w Ustawienia → Modele i w wyborze
  silnika (Mowa z tekstu, Dubbing, Projektuj).
- **Wymaga aktualizacji**: manifest silnika się zmienił (np. nowa wersja
  pakietu). Ponowna instalacja używa istniejącego venv i wag, trwa zwykle
  kilkadziesiąt sekund.
- **Licencja niekomercyjna** (czerwona plakietka): silnik można zainstalować,
  ale nie zadziała, dopóki administrator nie zaakceptuje licencji
  („Sprawdź licencję”). Zmiana warunków w manifeście wymaga ponownej akceptacji.
- W trybie multiuser stronę widzi i używa tylko administrator; zwykły
  użytkownik dostaje 403 i nie widzi pozycji w menu.

## Modele językowe (Ollama)

W compose multiuser działa usługa `ollama` (obraz przypięty po digest). Karty
w grupie „Modele językowe (LLM)” mają **Pobierz** (z postępem), **Usuń model**
i **Użyj jako LLM aplikacji**: zapisuje model w dostawcy Ollama upstreamu
i ustawia go jako aktywny, więc tłumaczenia, workflowy i agent używają go od
razu. Pobrać można tylko model nazwany w manifeście.

Bezpieczeństwo (decyzja z 2026-12-18): Ollama nie ma logowania, dlatego
nie publikuje portu i jest w osobnej sieci `llm`, do której należy tylko
aplikacja (ani Caddy, ani Keycloak jej nie widzą). Adres podaje operator
w `XELTO_OLLAMA_URL`; bez tej zmiennej zarządzanie modelami jest wyłączone.
Ollama łączy się z internetem tylko przy pobieraniu modelu, po kliknięciu admina.

## Serwer TTS w sieci prywatnej (`openai-http`)

Dla modeli, których aplikacja nie zainstaluje sama (np. Qwen3-TTS w vLLM-Omni
w osobnym kontenerze): manifest z `runtime: openai-http` (szablon jest
w oknie importu). Silnik pojawia się w wyborze silnika i mówi gotowymi
głosami serwera; nie klonuje, bo API OpenAI nie przyjmuje nagrania.

Bezpieczeństwo (decyzja z 2026-12-18): serwer wysyła tam teksty użytkowników,
dlatego dozwolone są **tylko adresy z sieci prywatnej** (10.x, 172.16–31.x,
192.168.x, nazwy usług compose). Odrzucane są: internet publiczny, localhost
(sam kontener aplikacji) i adresy link-local, w tym metadane chmury
(169.254.169.254). Reguła działa przy wczytaniu manifestu i przed każdym
żądaniem, na wszystkich adresach, na które rozwiązuje się nazwa hosta
(`backend/xelto/engine_catalog/network.py`). Przekierowania nie są śledzone.

## Import własnego manifestu

„Importuj manifest” przyjmuje plik YAML (do 64 KiB). Serwer najpierw go
sprawdza i pokazuje, co instalacja pobierze: pakiety z PyPI, repozytorium wag,
licencję. Zapis wymaga potwierdzenia, bo **instalacja uruchamia kod tych
pakietów na serwerze**.

Ograniczenia (walidacja w `backend/xelto/engine_catalog/schema.py`):
- adapter, czyli kod obsługujący model, musi pochodzić z forka
  (`backend/xelto/engine_catalog/sidecar/adapters/`); manifest może zmienić
  wersje, pakiety i wagi, ale nie wnosi własnego kodu;
- pakiety to zwykłe wymagania PEP 508 (`nazwa==1.2`, `nazwa>=1,<2`), bez opcji
  pip (`-e`, `--index-url`), adresów URL i znaczników środowiska;
- wagi tylko z Hugging Face, z pełnym hashem commita (bez `main`);
- adresy tylko `https://`; id nie może zająć silnika upstreamu ani silnika
  dostarczanego z forkiem.

Zaimportowane manifesty leżą w `<dane>/xelto/engine_catalog/custom/`.

**Znane ryzyko:** kontener aplikacji działa jako root (`deploy/Dockerfile`
nie ustawia `USER`), więc kod zainstalowanych pakietów ma pełny dostęp do bazy,
danych wszystkich użytkowników i sekretów z environment. Import zakłada, że
administrator jest zaufany. Utwardzenie kontenera to osobny etap w
[`ROADMAP.md`](ROADMAP.md).
Usunąć można tylko manifest silnika, który nie jest zainstalowany.

## Format manifestu

```yaml
schema: 1
id: chatterbox-multilingual          # małe litery i '-', max 48 znaków
kind: tts                            # tts | asr | separation | vc | sfx | music | llm
name: Chatterbox Multilingual
summary: {en: "…", pl: "…"}
homepage: https://github.com/resemble-ai/chatterbox
license:
  id: MIT                            # SPDX; nieznane id = licencja do akceptacji
  commercial: true                   # false = zawsze do akceptacji
  url: https://huggingface.co/ResembleAI/chatterbox
languages: [pl, en, de]
capabilities: {cloning: true, voice_design: false, emotion: false, instruct: none}
requirements: {cuda: recommended, vram_gb: 6, disk_gb: 12}   # cuda: required | recommended | none
runtime:
  type: sidecar
  adapter: chatterbox_ml             # plik w sidecar/adapters/
  python: "3.11"
  packages: [chatterbox-tts==0.1.7, setuptools<81]
  torch: [torch==2.7.0, torchaudio==2.7.0]
  overrides: [torch==2.7.0, torchaudio==2.7.0]   # uv pip --overrides
  probe: [chatterbox.mtl_tts]        # importy sprawdzane po instalacji
  sample_rate: 24000
  weights:
    repo: ResembleAI/chatterbox
    revision: 5bb1f6ee58e50c3b8d408bc82a6d3740c2db6e18
    files: [ve.pt, s3gen.pt]         # allow_patterns; puste = całe repo
    config: grapheme_mtl_merged_expanded_v1.json
    gb: 3.3
  options: {exaggeration: 0.5}       # ustawienia przekazywane adapterowi
```

Pełny przykład: `backend/xelto/engine_catalog/manifests/chatterbox-multilingual.yaml`.

## Dla programisty: nowy adapter

1. `backend/xelto/engine_catalog/sidecar/adapters/<nazwa>.py` z klasą
   `Engine(weights_dir, device, options)` i metodą
   `synthesize(text, request) -> (audio, sample_rate)`. Adapter działa w venv
   silnika, więc nie importuje nic z aplikacji (pomocniki: `adapters/__init__.py`).
2. Manifest w `backend/xelto/engine_catalog/manifests/`.
3. Test w `tests/xelto_fork/test_engine_catalog.py` przechodzi bez instalacji
   (sprawdza manifest i rejestrację); instalację i generowanie sprawdzić ręcznie.

Jak to działa: przy starcie `xelto.install` wczytuje manifesty i dopisuje
silniki do słowników upstreamu (`sidecar_install.SPECS`,
`tts_backend._REGISTRY`, `_INSTALL_HINTS`), a licencje do bramki
(`model_acceptance._registry`). Proces silnika to `sidecar/runner.py`, który
mówi protokołem `services/subprocess_backend.py`.

## Silniki w katalogu

| Silnik | Licencja | Języki | Uwagi |
|---|---|---|---|
| Chatterbox Multilingual | MIT | 23, w tym pl | Sprawdzony 2026-12-18 na RTX 4060: instalacja ok. 3,5 min, PL i klon EN działają. Wynik ma znak wodny PerTh. |
| XTTS-v2 | CPML (niekomercyjna, za bramką) | 17, w tym pl i cs | Sprawdzony 2026-12-18 na RTX 4060: instalacja ok. 1,5 min (torch z cache), PL wbudowanym głosem i klon CS z próbki PL działają; bramka licencji blokuje przed akceptacją. |
| Bielik 11B v3, Qwen3 14B, Gemma 3 12B | Apache-2.0, Apache-2.0, warunki Gemma | LLM | Przez Ollamę; tagi sprawdzone w rejestrze Ollamy, pobieranie nie testowane na prawdziwym serwerze. |

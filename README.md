# Versekare

A local music wallpaper for Windows. It listens to the music playing on your desktop, shows the lyrics in their original language, and pairs every lyric line with a photo from your own archive.

![Versekare preview](wallpaper/preview.jpg)

## Features

- **Music source:** Windows media session (SMTC). Works with the Apple Music web player, Spotify, YouTube, and Windows media apps.
- **Lyrics:** Looks for local `.lrc` files in `lyrics/` first, then searches [LRCLIB](https://lrclib.net). Results are cached in SQLite.
- **Photo matching:** A local vision-language model (Ollama + `qwen3-vl`), scene/image text embeddings, and language-aware keyword overlap work together.
- **Visual flow:** The selected photo's color palette drives the background and lyric effects; line transitions are smooth.
- **Peak effect:** Finds rise/close intervals relative to the track's average loudness; the lyric line glows with the photo palette during each interval. The number and duration of effects are configurable.
- **Lively Wallpaper:** Runs as a web wallpaper inside Lively. It also opens in a browser.
- **Local by design:** Photos, lyrics, and the database stay on your computer; no API key or cloud account is required.

## Requirements

| Component | Notes |
| --- | --- |
| Windows 10/11 64-bit | Required for SMTC and WASAPI |
| Python 3.11+ | Developed with 3.13 |
| [Ollama](https://ollama.com/) | Local vision model server |
| `qwen3-vl:4b-instruct` | ~3.3 GB download; default model |
| [Lively Wallpaper](https://www.rocksdanister.com/lively/) | Optional; the browser works too |
| RAM | 8 GB minimum, 16 GB recommended |
| Disk | ~10 GB (4B model); grows with larger models |

### Model recommendations

**Vision model (VLM)** — photo analysis:

| Model | Download | Recommended system | Notes |
| --- | --- | --- | --- |
| `qwen3-vl:2b-instruct` | ~1.9 GB | 8 GB RAM; no GPU or 4 GB VRAM | Fastest option; descriptions are shallower. |
| `qwen3-vl:4b-instruct` | ~3.3 GB | 16 GB RAM; 4 GB+ VRAM | **Default and tested.** Best quality/speed balance. |
| `qwen3-vl:8b-instruct` | ~6.2 GB | 32 GB RAM; 12 GB+ VRAM | More detailed analysis; slower. Not tested in this project. |
| `qwen3-vl:30b-a3b-instruct` | ~20 GB | 32 GB RAM; 24 GB VRAM | MoE (3B active); strongest option in the 24 GB class. Not tested in this project. |
| `gemma3:12b` | ~8.2 GB | 32 GB RAM; 12 GB+ VRAM | Different model family; 140+ languages. JSON schema not tested in this project. |

**Embedding model** — lyric/photo text matching:

| Model | Dimensions | Notes |
| --- | --- | --- |
| `sentence-transformers/paraphrase-multilingual-mpnet-base-v2` | 768 | **Default and tested.** Multilingual, including Turkish; fast enough on CPU. |
| `jinaai/jina-embeddings-v3` | 1024 | Stronger multilingual retrieval; ~2.3 GB; CC-BY-NC-4.0 (non-commercial). For best results, lyrics should use `query_embed` and photos should use `passage_embed`; the current `Embedder` uses `embed` for both, so a small code change is required. Also run `reembed.py` and bump `MATCHER_VERSION`; not tested in this project. |
| `intfloat/multilingual-e5-large` | 1024 | Strong multilingual model; ~2.2 GB. Requires `query:` / `passage:` prefixes; not a drop-in replacement because the current `Embedder` does not add them. |

**Quick choice:** no GPU / 8 GB RAM → 2B; 16 GB RAM + 4 GB VRAM → 4B (default); 32 GB RAM + 12 GB VRAM → 8B or `gemma3:12b`; 32 GB RAM + 24 GB VRAM → `qwen3-vl:30b-a3b-instruct`.

> `BAAI/bge-m3` is strong for Turkish, but fastembed 0.9.1 does not support it; using it requires a different embedding backend. `paraphrase-multilingual-MiniLM-L12-v2` is not recommended because it performs worse than the current model.
>
> Unqualified `qwen3-vl` tags may point to Thinking variants; this project was developed with the `-instruct` tags.
>
> After changing the VLM, update `ollama.model` in `config.yaml` and re-index photos with `--force`. If you change the embedding model, update `embedding.model` / `embedding.dim`, run `scripts/reembed.py`, and bump `MATCHER_VERSION`.

### Vision output language

The VLM writes photo captions, descriptions, tags, and lyric hooks in English by default. Change `ollama.output_language` in `config.yaml` to use another language:

```yaml
ollama:
  output_language: "en"   # "tr" for fully localized Turkish output
```

- `"en"` and `"tr"` localize both free-text fields and categorical fields (`time_of_day`, `weather`, `season`, `setting`).
- Other language codes or names (for example `"de"` or `"Japanese"`) localize free-text fields; categorical fields stay in English so matching and the editor remain stable.
- Existing analyses are not rewritten automatically. After changing the language, run:
  ```powershell
  .\.venv\Scripts\python.exe scripts\index_photos.py --force
  ```

### Multilingual matching

The default embedding model is multilingual. Photo analysis can be in English while the song lyrics are Turkish, English, Spanish, or another supported language: both sides are mapped into the same vector space, so a Turkish lyric line can match an English photo description. The VLM language and the lyric language do not have to match.

Keyword overlap is strongest when the photo tags and the lyrics share a language; the bulk of cross-language matching comes from the embedding model. This is why the default multilingual embedding model is kept even when the VLM output is English.

## Installation

```powershell
# 1) Clone the repository
git clone https://github.com/BERKASCEK/Versekare.git
cd Versekare

# 2) Create a Python virtual environment
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# 3) Pull the vision model
ollama pull qwen3-vl:4b-instruct

# 4) Put your photos in photos/ (subfolders are allowed)
#    or change paths.photos_dir in config.yaml.

# 5) Index the photos
.\indexle.bat

# 6) Start the server
.\baslat.bat
```

Then open <http://127.0.0.1:8765/wallpaper/> in a browser.

`baslat.bat` starts the server in a minimized window and writes output to `logs\server.log`. To run it from a terminal:

```powershell
.\.venv\Scripts\python.exe scripts\run.py
```

To try the interface without music:

```powershell
.\.venv\Scripts\python.exe scripts\run.py --demo
```

### Lively Wallpaper

1. Open Lively and choose **Add Wallpaper**.
2. Select this repository's `wallpaper/index.html` as a web page/file.
3. Activate the wallpaper.

`wallpaper/LivelyInfo.json` contains the title, preview, and license metadata. After adding the wallpaper to your Lively library, `scripts/sync_lively.py` keeps the Lively copy in sync with the project files whenever the server starts.

### Photo fit

With the server running, `duzenle.bat` opens <http://127.0.0.1:8765/editor/> in your browser. For each photo you can choose **Full Screen** (crops the image to fill the frame) or **Fit** (keeps the whole image visible). The default is Full Screen; only photos you change by hand are shown without cropping.

## Settings

The main values live in `config.yaml`:

| Key | Default | Description |
| --- | --- | --- |
| `paths.photos_dir` | `photos` | Photo archive; relative paths resolve from the project root |
| `paths.lyrics_dir` | `lyrics` | Local `.lrc` folder |
| `paths.data_dir` | `data` | SQLite database and generated thumbnails |
| `server.host` / `server.port` | `127.0.0.1` / `8765` | Local server |
| `lyrics.allow_online` | `true` | Enable/disable LRCLIB queries |
| `ollama.model` | `qwen3-vl:4b-instruct` | VLM used for photo analysis |
| `ollama.output_language` | `en` | VLM output language (`en`, `tr`, or another language name/code) |
| `ollama.num_gpu` | `99` | Offloads VLM layers to the GPU |
| `embedding.model` | `paraphrase-multilingual-mpnet-base-v2` | Text embedding model |
| `peaks.max_peaks` | `9` | Maximum peaks shown per play |
| `peaks.max_peak_s` | `6.0` | Maximum duration of a peak effect (seconds) |
| `peaks.min_gap` | `10.0` | Minimum time between two peak starts (seconds) |

If `embedding.dim` does not match the vector dimensions in the database, the matcher may use fewer photos. After changing the embedding model, run `scripts/reembed.py` and bump `MATCHER_VERSION`.

## Photo indexing

For every photo, the indexer produces:

- a short `caption` and a detailed description,
- people/objects, actions, place, time, weather, and light,
- dominant colors and a perceptual fingerprint,
- concrete images that can match lyrics (`lyric_hooks`), tags, and mood.

Two text embeddings are produced from this analysis: `scene` and `hook`. The matcher enriches each lyric line with neighboring lines and the track theme, then combines scene and image similarity with language-aware keyword overlap.

```powershell
# Only new/changed photos
.\.venv\Scripts\python.exe scripts\index_photos.py

# Re-analyze everything
.\.venv\Scripts\python.exe scripts\index_photos.py --force

# Try a different folder without deleting other database records
.\.venv\Scripts\python.exe scripts\index_photos.py --dir photos\test --no-prune

# Override the VLM output language for one run
.\.venv\Scripts\python.exe scripts\index_photos.py --language tr --force
```

The first index can take hours depending on the number of photos and the model. Indexing is incremental: completed photos are saved, and an interrupted run continues from where it stopped.

## Peak effect

The detector keeps a dB average from the non-silent frames of the track. When the short-term RMS rises above that average by `level_db` and stays there for `confirm_s`, a peak opens. It closes when the level approaches the average within `release_db`, drops by `fall_db` from its top, or reaches `max_peak_s`. The effect is shown exactly during this interval and fades out with the `peak_end` message.

At most `max_peaks` peaks are shown live. Remaining intervals are stored in the `track_analysis` table in `data/app.db`; on later plays, the highest-scoring intervals are selected. Intro rises at the start of a track are skipped with `intro_guard_s`.

## Project structure

```
Versekare/
├─ app/                  Python core (engine, matcher, audio, API)
├─ editor/               Photo fit editor
├─ scripts/              Indexing, preview, and diagnostics tools
├─ tests/                Unit tests
├─ wallpaper/            Lively web wallpaper
├─ photos/               User photos (ignored by git)
├─ lyrics/               Local .lrc files (ignored by git)
├─ data/                 SQLite and generated images (created at runtime)
├─ config.yaml
├─ requirements.txt
├─ baslat.bat
├─ indexle.bat
└─ duzenle.bat
```

`photos/`, `lyrics/`, `data/`, and `logs/` are listed in `.gitignore`. This repository contains no personal photos or lyrics.

## Tests

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m compileall -q app scripts
node --check wallpaper\app.js
```

## Privacy

- Photos, local lyrics, and the database stay on your computer.
- When `lyrics.allow_online` is enabled, only the track title, artist, album, and duration are sent to LRCLIB.
- There is no telemetry or external analytics service.
- Indexing and matching use local models only.

## Known limitations

- Windows-only: media reading uses SMTC, and audio capture uses WASAPI loopback.
- If LRCLIB only returns unsynchronized plain lyrics, line-by-line display is not possible; local `.lrc` files are recommended.
- Lively and Ollama are separate applications with their own installation and license terms.
- The first photo index is slow because of the VLM.
- Cross-language matching is handled mainly by the multilingual embedding model; keyword overlap is strongest when the photo analysis and lyrics use the same language.

## License

Proprietary, non-commercial license. You may inspect and modify the source code for personal, non-commercial purposes; commercial use, redistribution, and publication require prior written permission. See [LICENSE](LICENSE) for the full text and binding terms.

Copyright (c) 2026 BERKASCEK. Third-party components (Lively, Ollama, fastembed, LRCLIB, etc.) retain their own licenses.

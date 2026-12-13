# Developer Map — Versekare

This document is written for developers taking over the project and for AI agents working in the codebase. Its goal is not just to list files; it explains **what each file is responsible for, how data flows, which changes invalidate which cache, and where the traps are** in one place.

> For user installation, Lively integration, and troubleshooting, start with [README.md](README.md).

---

## 1. At a glance

| Layer | Technology | Input | Output |
| --- | --- | --- | --- |
| Media reading | WinRT SMTC (`winrt-Windows.Media.Control`) | Windows media session | `TrackSnapshot` |
| Lyrics | Local `.lrc` + LRCLIB + SQLite cache | Artist/title/album/duration | `Line` list |
| Photo indexing | Ollama VLM + fastembed | Photo files | Rich text + 2 vectors + palette |
| Matching | NumPy cosine similarity + language-aware keyword overlap + penalized selection | Lyric lines + photo vectors | Photo per line (`storyboard`) |
| Presentation | FastAPI + WebSocket + static HTML/CSS/JS | Engine state | Lively web wallpaper |
| Settings | `config.yaml` + dataclass defaults | — | `Config` |

At runtime there is **one Python process**: FastAPI/uvicorn. The VLM is used only during indexing, in a separate CLI process. The text embedding model is loaded in both the indexing and server processes.

The only Windows-specific dependency is SMTC reading. The other layers (lyrics, DB, matching, web) are platform-independent; the project is still designed for Windows + Lively.

---

## 2. Big picture: data flow

### 2.1 Runtime

```
Windows SMTC
    │  (title, artist, album, position, playing, duration)
    ▼
app/nowplaying.py  ──► TrackSnapshot
    │
    ▼
app/engine.py  ── every 250 ms ──► PositionClock (smoothed position)
    │
    ├── track changed ──► app/lyrics.py ──► .lrc / LRCLIB / SQLite
    │                              │
    │                              ▼
    │                        Line[] (start, end, text)
    │
    ├── lyrics ready ──► app/matcher.py
    │                          │
    │                          ├── scene + hook vectors from DB
    │                          ├── line context (neighbors + theme)
    │                          ├── hybrid score + keyword overlap
    │                          └── penalized/diversified selection
    │                              │
    │                              ▼
    │                        storyboard (line → photo_id)
    │
    └── every tick ──► _build_state()
                         │
                         ├── line/prev/next
                         ├── photo (id, url, caption, meta, fit)
                         ├── mood (photo palette)
                         └── lyrics meta
                              │
                              ▼
                        StateHub.broadcast()
                              │
                              ▼
                        WebSocket /ws ──► wallpaper/app.js
```

### 2.2 Indexing (separate CLI process)

```
scripts/index_photos.py
    │
    ▼
app/indexer.py: discover()
    │  file mtime + size same as DB?
    ├── yes ──► skip (only compute embeddings if missing)
    └── no
           │
           ├── Pillow: EXIF orientation, dimensions, dHash, color palette
           ├── app/vision.py: Ollama /api/chat → JSON → normalize_analysis()
           ├── app/db.py: put_photo() → photos
           ├── produce data/thumbs/{id}.jpg
           ├── app/embeddings.py:
           │      scene text → vector
           │      hook text  → vector
           └── app/db.py: put_embedding(kind='scene'|'hook')
```

### 2.3 Storyboard cache

```
matcher.build_for_track(track_key, lines)
    │
    ├── is there a row in storyboards?
    │      signature == current signature?
    │      lines_hash == current lyrics hash?
    │      line count the same?
    ├── yes ──► return directly (fast)
    └── no ──► compute storyboard() → put_storyboard()
```

The storyboard signature includes: photo count, last photo id, maximum `indexed_at`, vector counts by kind, and `MATCHER_VERSION`. **The lyric text hash is checked separately.** When the photo archive changes, the engine checks the signature every 20 seconds and refreshes the current track's storyboard automatically.

---

## 3. Directory map

```
Versekare/
├─ app/                     Python core
│  ├─ __init__.py
│  ├─ config.py
│  ├─ main.py
│  ├─ nowplaying.py
│  ├─ demo.py
│  ├─ engine.py
│  ├─ lyrics.py
│  ├─ lrc.py
│  ├─ util.py
│  ├─ mood.py
│  ├─ state.py
│  ├─ server.py
│  ├─ db.py
│  ├─ vision.py
│  ├─ embeddings.py
│  ├─ indexer.py
│  └─ matcher.py
├─ scripts/                 CLI and diagnostic tools
│  ├─ run.py
│  ├─ index_photos.py
│  ├─ reembed.py
│  ├─ make_preview.py
│  ├─ test_nowplaying.py
│  └─ test_vlm.py
├─ wallpaper/               Lively web wallpaper
│  ├─ index.html
│  ├─ app.js
│  ├─ style.css
│  ├─ LivelyInfo.json
│  ├─ preview.jpg
│  └─ thumbnail.jpg
├─ editor/                  Photo fit editor
│  ├─ index.html
│  ├─ app.js
│  └─ style.css
├─ tests/                   Unit tests
├─ data/                    Created at runtime (SQLite + thumbnails)
├─ photos/                  User photo archive (not in git)
├─ lyrics/                  Local .lrc files (not in git)
├─ logs/                    Runtime logs (not in git)
├─ config.yaml
├─ requirements.txt
├─ baslat.bat
├─ indexle.bat
├─ duzenle.bat
├─ LICENSE
├─ README.md
└─ README-DEVELOPER.md
```

---

## 4. File-by-file map

### 4.1 `app/` — core

| File | Responsibility | Important symbols / notes |
| --- | --- | --- |
| `app/__init__.py` | Package identity | `__version__ = "0.1.0"` |
| `app/config.py` | `config.yaml` → dataclasses; defaults; resolving relative paths from the project root | `Config`, `PathsConfig`, `ServerConfig`, `LyricsConfig`, `OllamaConfig`, `EmbeddingConfig`, `load_config()`, `_apply()`. `OllamaConfig.output_language` defaults to `"en"`. `data_dir` is created automatically. |
| `app/main.py` | CLI arguments, logging, DB + Engine + FastAPI setup, uvicorn | `--config`, `--demo`, `--host`, `--port`, `--log-level`. `create_app()` is called here. |
| `app/nowplaying.py` | Reads the Windows SMTC session; extracts title/artist/album/position/duration/playing state | `TrackSnapshot`, `NowPlaying.read()`, `split_artist_album()`, `_lag()`. Handles Apple Music's "Artist — Album" quirk. `clean_title()` removes suffixes such as "Official Video". |
| `app/demo.py` | Fake player for testing the UI without music | `DEMO_LRC`, `DemoNowPlaying`. Fixed 84-second loop. |
| `app/engine.py` | Async engine: SMTC polling, position smoothing, lyrics/photo tasks, state generation, broadcast | `PositionClock`, `_find_line()`, `Engine.start/stop`, `_tick()`, `_begin_track()`, `_load_lyrics()`, `_schedule_photos()`, `_maybe_refresh_photos()`, `_build_state()`, `_publish()`. `TICK = 0.25`. Photo meta hides both `unknown` and `belirsiz`. |
| `app/lyrics.py` | Local `.lrc` lookup, SQLite cache, LRCLIB get/search | `LyricsResult`, `LyricsService.get()`, `_find_local()`, `_fetch_lrclib()`, `_pick_record()`. Failed searches are cached for 24 hours. |
| `app/lrc.py` | LRC parser | `Line`, `parse_lrc()`. Supports multiple timestamps, `[offset:]`, and inline `<mm:ss.xx>` tags; the final line's `end` may be `None`. |
| `app/peaks.py` | Drop/peak detection | `DropDetector`, `AudioPeakWorker`, `Peak`, `repeated_section_starts()`, `ANALYZER_VERSION`. Extracts RMS/bass ratio/spectral flux from WASAPI loopback; treats a rise above the track's average dB as the start and a return to the average or a fall from the top as the end, producing `start`/`end` intervals. Disabled silently if no audio device is available. |
| `app/util.py` | Text normalization and track keys | `norm()`, `clean_title()`, `track_key()`, `fmt_time()`, `clamp()`. `track_key` = normalized artist + `|` + normalized title. |
| `app/mood.py` | Palette generation and mood placeholders | `palette_from_key()`, `mood_for()`, `idle_mood()`, `photo_palette()`. `energy/brightness/tempo/style` are not real audio analysis yet; the UI only uses `palette`. |
| `app/state.py` | Holds connected WebSocket clients and broadcasts | `StateHub.add()`, `discard()`, `broadcast()`, `count`. Removes dead connections. |
| `app/server.py` | FastAPI application, REST/WS endpoints, static mounts, CORS | `create_app()`, `FitRequest`, `BulkFitRequest`. Mounts `/wallpaper` and `/editor`; `/` redirects to the wallpaper. |
| `app/db.py` | SQLite schema, migration, CRUD, vector BLOBs | `Database`, `_SCHEMA`, `_migrate()`, `put_photo()`, `put_embedding()`, `load_embeddings()`, `set_photos_fit()`, `delete_photos_except()`. WAL + foreign_keys enabled; a single connection is protected by `RLock`. |
| `app/vision.py` | Ollama VLM call, JSON extraction, analysis normalization | `DEFAULT_LANGUAGE`, `LANGUAGE_NAMES`, `FIELD_LABELS`, `FIELD_HINTS`, `MOOD_ALIASES`, `build_prompt()`, `PROMPT`, `normalize_analysis()`, `extract_json()`, `_balance_json()`, `VisionModel.analyze()`. Retries twice on missing/broken JSON; rejects an analysis when both tags and lyric hooks are too sparse. |
| `app/embeddings.py` | fastembed wrapper | `Embedder`, `l2_normalize()`. Model is loaded lazily; empty text is embedded as `"empty"`. |
| `app/indexer.py` | Photo discovery, VLM analysis, thumbnail, palette, dHash, embeddings | `IndexStats`, `photo_text()`, `PhotoIndexer.run()`, `_index_one()`, `_embed_photos()`, `file_signature()`. Incremental; saves embeddings after each photo. Accepts `language=` to override `ollama.output_language`. |
| `app/matcher.py` | The heart of matching: vector loading, context, scoring, selection, cache | `MATCHER_VERSION = 4`, weight constants, `_tokens()`, `_lexical_score()`, `PhotoMatcher.refresh()`, `scores()`, `storyboard()`, `build_for_track()`, `describe()`. Keyword normalization covers Turkish and English. |

### 4.2 `scripts/` — CLI and diagnostics

| File | Responsibility | Note |
| --- | --- | --- |
| `scripts/run.py` | Starts the server | Adds the project root to `sys.path` and calls `app.main.main()`. Also syncs the Lively wallpaper copy. |
| `scripts/index_photos.py` | Photo indexing CLI | `--model`, `--language`, `--dir`, `--force`, `--limit`, `--no-prune`, `--log-level`. Prints progress and ETA; writes failures to `logs/index-error.log`. |
| `scripts/reembed.py` | Recomputes only scene/hook vectors without rerunning the VLM | Used after changing the embedding model. Run it with the server stopped. Calls `_embed_photos()` directly. |
| `scripts/make_preview.py` | Produces `preview.jpg` + `thumbnail.jpg` for Lively | Places a supplied photo in a 1920×1080 composition; otherwise uses the branded gradient background. |
| `scripts/test_nowplaying.py` | SMTC diagnostics | WinRT apartment probe + title/artist/position of the current session. |
| `scripts/test_vlm.py` | Ollama VLM latency/output test | Reuses `app.vision.build_prompt()` and accepts `--language`; prints timings, thinking, and raw content. |

### 4.3 `wallpaper/` — Lively UI

| File | Responsibility | Note |
| --- | --- | --- |
| `wallpaper/index.html` | Wallpaper DOM | Background layers (`photoA/B`, blur, scrim, orbs), top bar, lyrics, bottom card, photo note, connection dot. UI is English (`lang="en"`). |
| `wallpaper/app.js` | WebSocket connection, reconnect, HTTP polling fallback, render | `WS_URL` defaults to `ws://127.0.0.1:8765/ws`; can be overridden with `?ws=`. `API_ORIGIN` is derived from the WS URL and **must be http(s)**. Photo crossfade, `cover/contain`, palette, lyric animation, cover, progress. Badges and clock are English; clock uses `en-GB` 24-hour format. |
| `wallpaper/style.css` | Visual design | CSS variables `--c1/--c2/--c3` come from the palette. Ken Burns, orb animations, glassy bottom card, small-screen and `prefers-reduced-motion` support. |
| `wallpaper/LivelyInfo.json` | Lively web wallpaper manifest | `Type: 1`, `FileName: index.html`, `Preview`/`Thumbnail`. `Desc` is English. |
| `wallpaper/preview.jpg` / `thumbnail.jpg` | Lively library images | Produced by `scripts/make_preview.py`; also works with the branded background when no photo is supplied. |

### 4.4 `editor/` — photo fit editor

| File | Responsibility | Note |
| --- | --- | --- |
| `editor/index.html` | Editor DOM | Search, filters, bulk selection, grid, comparison modal. UI is English (`lang="en"`). |
| `editor/app.js` | Fetches the photo list from `/api/photos`; saves `cover/contain` | Single `POST /api/photos/{id}/fit`, bulk `POST /api/photos/fit`. Optimistic update + rollback on error. Search uses locale-independent folding, so it works for Turkish and English text. |
| `editor/style.css` | Editor appearance | Dark theme; cards, modal, comparison frames. |

### 4.5 `tests/`

| File | Coverage |
| --- | --- |
| `tests/test_matcher_selector.py` | `MATCHER_VERSION == 4`; quota, disabling quota, historical usage penalty. `scores()` is replaced with a fake matrix; the vector model is not loaded. |
| `tests/test_photo_fit.py` | Default `fit` is `cover`; single/bulk update; invalid value; legacy `auto` migration; missing photo. |
| `tests/test_peaks.py` | Peak interval detection and selection. |
| `tests/test_engine_peaks.py` | Engine peak replay/live behavior. |
| `tests/test_vision.py` | English/Turkish prompt categories, language names, normalization, legacy Turkish aliases, unknown fallbacks, setting inference. |

Run:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

### 4.6 Root files

| File | Responsibility |
| --- | --- |
| `config.yaml` | User settings. Defaults live in `app/config.py`. Comments are Turkish by project convention. |
| `requirements.txt` | Python dependencies. **Versions are not pinned**; pinning is recommended for reproducible installs. `soundcard` and `scipy` are currently unused (kept for WASAPI/analysis ideas). |
| `baslat.bat` | Starts the server in a minimized window; appends output to `logs/server.log`. |
| `indexle.bat` | Runs the indexing CLI; keeps the window open on errors. |
| `duzenle.bat` | Opens `http://127.0.0.1:8765/editor/` in the default browser. |
| `README.md` | User documentation (English). |
| `README-DEVELOPER.md` | This file. |

### 4.7 Data and backups

| Path | Contents |
| --- | --- |
| `data/app.db` | Main SQLite database. Runs in WAL mode; `-wal` and `-shm` accompany it. |
| `data/thumbs/{id}.jpg` | JPEG up to 1600 px for the wallpaper and editor. |
| `photos/` | User photo archive; excluded from the repository by `.gitignore`. |
| `lyrics/` | Local `.lrc` files; excluded from the repository by `.gitignore`. |
| `logs/` | `server.log`, `index-*.log`, `index-error.log`, Ollama download logs. No automatic rotation. |

---

## 5. Startup and runtime flow

### 5.1 Server startup

1. `scripts/run.py` adds the project root to `sys.path`.
2. `app.main.main()` reads arguments and calls `load_config()`.
3. `Database(cfg.db_path)` creates the schema and runs migrations.
4. `Engine(cfg, db, demo=...)` is created; `PhotoMatcher` and `LyricsService` are prepared (the embedding model is not loaded yet).
5. `create_app()` sets up the FastAPI application and static mounts.
6. uvicorn lifespan → `engine.start()` → the async `_run()` loop begins.
7. On the first WebSocket connection, the current `engine.state` is sent immediately.

### 5.2 Every tick (250 ms)

1. `NowPlaying.read()` → `TrackSnapshot` or `None`.
2. If `None`, the engine returns to the idle state and broadcasts only if the state changed.
3. If the track key changed, `_begin_track()`: cancels old tasks and loads lyrics.
4. `PositionClock.update()` smooths the position.
5. `_maybe_refresh_photos()` checks the archive signature every 20 seconds.
6. `_build_state()` produces the line, previous/next, photo, palette, and lyrics metadata.
7. `_publish()` skips only idle→idle repeats; otherwise calls `StateHub.broadcast()`.

### 5.3 Position smoothing

`PositionClock` advances SMTC's sparsely updated position using wall-clock time. If the raw position deviates from the last value by more than 0.2 seconds (seek), the base is reset. The base is updated on pause/play transitions; if duration is known, the position is clamped to it. This keeps lyrics moving smoothly across 250 ms ticks.

---

## 6. Database

SQLite, WAL, `foreign_keys=ON`, one connection + `threading.RLock`. The schema is defined in `app/db.py`; `_migrate()` only adds things.

### 6.1 `lyrics_cache`

| Column | Type | Note |
| --- | --- | --- |
| `track_key` | TEXT PK | `norm(artist)|norm(clean_title(title))` |
| `text` | TEXT | LRC or plain lyrics |
| `source` | TEXT | `local:...`, `lrclib`, `lrclib-plain` |
| `synced` | INTEGER | 1/0 |
| `found` | INTEGER | 1/0 |
| `fetched_at` | REAL | Unix time; failed searches are kept for 24 hours |

### 6.2 `photos`

| Column | Type | Note |
| --- | --- | --- |
| `id` | INTEGER PK | AUTOINCREMENT; gaps may appear after deletions |
| `path` | TEXT UNIQUE | Absolute file path |
| `mtime`, `size` | REAL, INTEGER | Incremental indexing key |
| `width`, `height` | INTEGER | Dimensions after EXIF orientation correction |
| `caption` | TEXT | Short summary |
| `description` | TEXT | Detailed scene description |
| `subjects`, `actions` | TEXT (JSON) | People/object and action lists |
| `place`, `time_of_day`, `weather`, `season`, `light` | TEXT | Scene metadata |
| `colors` | TEXT (JSON) | Dominant color names reported by the VLM |
| `symbols` | TEXT (JSON) | Themes |
| `lyric_hooks` | TEXT (JSON) | Concrete images that could appear in lyrics |
| `tags` | TEXT (JSON) | Keywords |
| `palette` | TEXT (JSON) | `#rrggbb` palette extracted from the file |
| `mood` | TEXT (JSON) | Mood adjectives |
| `setting` | TEXT | `sea/city/nature/home/night/day/people/abstract/other`, or Turkish equivalents for `output_language: "tr"` |
| `phash` | TEXT | 64-bit dHash; currently stored only, not used for duplicate detection |
| `indexed_at` | REAL | Successful indexing time |
| `fit` | TEXT | `cover` (default) / `contain`; legacy `auto` becomes `cover` during migration |
| `error` | TEXT | Reason analysis failed; non-empty photos are excluded from matching |

Text columns (`caption`, `description`, tags, hooks, etc.) are written in the VLM output language. With the default `output_language: "en"` they are English. For `"en"` and `"tr"`, categorical fields are localized too; for other languages, categorical fields remain English while free text uses the selected language. Existing rows keep their original language until reindexed.

### 6.3 `photo_embeddings`

| Column | Type | Note |
| --- | --- | --- |
| `photo_id` | INTEGER FK | `photos.id`, `ON DELETE CASCADE` |
| `kind` | TEXT | `scene` or `hook` |
| `dim` | INTEGER | Vector dimension (currently 768) |
| `vector` | BLOB | `array('f')` little-endian float32 |

Primary key is `(photo_id, kind)`. The old single-vector schema is migrated to `scene` during `_migrate()`; `hook` is indexed later. `embedding_ready_ids(("scene","hook"))` returns photos for which both kinds exist.

### 6.4 `storyboards`

| Column | Type | Note |
| --- | --- | --- |
| `track_key` | TEXT PK | Track key |
| `payload` | TEXT (JSON) | `{signature, lines_hash, lines}` |
| `created_at` | REAL | Unix time |

`payload.signature` is the output of `matcher._signature_payload()`; `payload.lines` contains `{line, photo_id, score, hold}` per line. `hold=True` means an instrumental/empty line keeps the previous photo.

### 6.5 `track_analysis`

| Column | Type | Note |
| --- | --- | --- |
| `track_key` | TEXT PK | Track key |
| `analyzer_version` | INTEGER | `ANALYZER_VERSION`; cache is ignored when the version changes |
| `duration` | REAL | Track duration |
| `peaks` | TEXT (JSON) | `[{"at": 32.4, "end": 38.6, "score": 0.91, "kind": "drop"}]` — `at` is the peak start, `end` the close |
| `created_at` | REAL | Unix time |

On the first play, live-detected peak intervals accumulate here; on later plays they fire exactly on time using the interval duration.

### 6.6 Backup

For a consistent copy in WAL mode:

1. Stop the server and indexing.
2. Copy `app.db`, `app.db-wal`, and `app.db-shm` together.
3. Alternative: `sqlite3 data/app.db ".backup data/app.db.bak"`.

Copying only `app.db` can miss the latest transactions in the WAL.

---

## 7. Matching algorithm (`app/matcher.py`)

### 7.1 Constants

| Constant | Value | Meaning |
| --- | --- | --- |
| `SCENE_WEIGHT` | 0.55 | Weight of the scene/atmosphere vector |
| `HOOK_WEIGHT` | 0.45 | Weight of the image/lyric-hook vector |
| `LEXICAL_WEIGHT` | 0.28 | Additional weight for keyword overlap |
| `NEIGHBOR_WEIGHT` | 0.40 | Contribution of the previous/next line to context |
| `THEME_WEIGHT` | 0.20 | Contribution of the whole track's theme |
| `MAX_USES_PER_PHOTO` | 2 | Maximum uses of one photo per track |
| `USAGE_PENALTY` | 0.08 | Penalty added per use |
| `REUSE_WINDOW` | 8 | How many recent lines are penalized for reuse |
| `REUSE_PENALTY` | 0.18 | Base reuse penalty |
| `HISTORY_TRACKS` | 3 | Cross-track history window |
| `HISTORY_WEIGHT` | 0.5 | Historical usage penalty multiplier |
| `HISTORY_CAP` | 2 | Maximum historical uses counted |
| `MATCHER_VERSION` | 4 | Cache/compatibility version |

### 7.2 Photo representation

`app/indexer.py: photo_text(row, kind)`:

- **scene:** `description` (or caption if missing) + `place` + `time_of_day` + `weather` + `season` + `light` + `subjects` + `actions` + `colors` + `mood` + `setting`.
- **hook:** `caption` + `lyric_hooks` + `symbols` + `tags` + `mood`.

Texts are joined with `. `, duplicates removed. The embedding model is `paraphrase-multilingual-mpnet-base-v2` (768 dimensions).

### 7.3 Lyric line context

`_context_vectors(texts)`:

```
raw = L2(embed(texts))
theme = L2(mean(raw[non-empty lines]))
v_i = L2( 2.0*raw_i
        + 0.40*raw_{i-1} (if any)
        + 0.40*raw_{i+1} (if any)
        + 0.20*theme )
```

This reduces the ambiguity of a single line; however, if `THEME_WEIGHT` is too high, all lines move closer to the track average and one "generic" photo wins. The values are therefore kept moderate.

### 7.4 Score

```
score(line, photo) =
    0.55 * cos(v_line, scene_photo)
  + 0.45 * cos(v_line, hook_photo)
  + 0.28 * lexical_score(line, photo_keywords)
```

`lexical_score` is the overlap ratio between meaningful tokens in the line and a weighted keyword dictionary built from the photo's `lyric_hooks`, `symbols`, `tags`, `subjects`, `actions`, `colors`, place/time/weather, `mood`, `light`, caption, and description.

Normalization details:

- `_fold()`: casefold + Turkish character folding + NFKD diacritic cleanup.
- `_stem()`: strips common Turkish inflection suffixes (ler/lar, nin, da/de, dan/den, ...) in two passes.
- `_STOPWORDS`: Turkish and English function words.
- `_similar()`: prefix matching for tokens of 4+ letters.

This is a heuristic, not real morphological analysis. It can over-strip chains such as "evlerden". English is handled without stemming; the lexical boost is mainly useful for Turkish and English, while cross-language matching comes from the multilingual embeddings.

### 7.5 Selection

`storyboard(lines)` takes an `argmax` for each line, but:

1. The `usage` vector tracks uses per photo; `0.08 * usage` is subtracted from the score.
2. `max_uses=2`; photos that reach the usage limit are set to `-inf` (unless all are blocked).
3. Photos used in the last 8 selections receive a `0.18` penalty that decreases with distance.
4. `initial_usage` adds usage from the last 3 tracks as `min(count,2)*0.5` to the starting penalty.
5. Empty lines do not make a new selection; the previous photo is kept with `hold=True`.

This is a greedy selection, not a global optimum. It prevents in-track repetition and domination by one photo, but does not model structural consistency such as "the same photo in the chorus".

### 7.6 Cache and invalidation

`_signature_payload()` returns:

```
{
  count: number of photos without errors,
  ts: MAX(indexed_at) (3 decimals),
  last: MAX(id),
  vectors: {scene: N, hook: N},
  algo: MATCHER_VERSION
}
```

`build_for_track()` validates the cache with `signature` + `lines_hash` + line count. **Note:** the signature does not include the embedding model or vector dimension. If you change the model and run `reembed.py`, `count/ts/last/vectors` can stay the same; old storyboards are not invalidated unless you bump `MATCHER_VERSION`. See section 12 for details.

---

## 8. VLM indexing (`app/vision.py` + `app/indexer.py`)

### 8.1 Prompt schema and language

`build_prompt(language)` requests: `caption`, `description`, `subjects`, `actions`, `place`, `time_of_day`, `weather`, `season`, `light`, `colors`, `symbols`, `lyric_hooks`, `tags`, `mood`, `setting`.

Rules:

- no identity guesses, no details that are not visible,
- describe distance/interaction between people,
- `lyric_hooks` should be concrete, searchable images,
- free-text fields and list items use the selected output language,
- return JSON only,
- use the "unknown"/"other" value (localized for English/Turkish) when unsure.

Language behavior:

- `ollama.output_language` defaults to `"en"`.
- `"en"` and `"tr"` localize **both** free-text fields and the categorical values `time_of_day`, `weather`, `season`, `setting`, plus the known `mood` vocabulary.
- Other codes or names (e.g. `"de"`, `"Japanese"`) localize free-text fields but keep categorical values in English so matching and the editor remain stable.
- `scripts/index_photos.py --language ...` and `scripts/test_vlm.py --language ...` override the config for one run.

The module-level `PROMPT = build_prompt(DEFAULT_LANGUAGE)` remains for compatibility; `VisionModel.analyze()` calls `build_prompt(self.language)` per request.

### 8.2 Call

`VisionModel.analyze()`:

- Orients the image with `ImageOps.exif_transpose`, resizes it to `max_image_px=768`, and base64-encodes it as JPEG quality 84.
- Ollama `/api/chat`; `format: "json"`, `stream: false`, `think: false`.
- `temperature=0.2`, `top_p=0.9`, `num_ctx=4096`, `num_predict=900`.
- HTTP timeout 300 s; 3 attempts total (2 retries).
- The response is extracted with `extract_json()` from raw text, ```json fences```, balanced JSON, and the `thinking` field.
- `normalize_analysis(data, language)` fills missing fields via aliases, limits lists, maps `mood` through the vocabulary, and infers `setting` from text.
- If both tags and `lyric_hooks` have fewer than 4 items, the result is rejected.

### 8.3 Normalization details

- `_string_list`: cleans a string, list, or comma/semicolon-separated text; returns at most the requested number of items.
- `_canonical`: exact label match → hints (`FIELD_HINTS`) → substring label match.
- `mood`: 17 known adjectives in `FIELD_LABELS["mood"]`; aliases (`love → romantic`, `sadness → sad`, ...). English/Turkish outputs are localized; unknown free-form mood words are preserved.
- `setting`: inferred from place/description/tags/subjects when no direct value is present.
- `caption` falls back to the first sentence of `description`; `description` falls back to the caption.
- Last-resort caption is `"Photo"` (English) or `"Fotoğraf"` (Turkish).
- `colors` are the VLM's color names; the actual `palette` is extracted separately from the file.

### 8.4 File processing

`PhotoIndexer._index_one()`:

1. Open with Pillow, fix EXIF orientation, convert to RGB.
2. `width/height`, 64-bit dHash (`_dhash`), 4-color median-cut palette (`_palette`).
3. VLM analysis (using `self.vision.language`).
4. Write all rich fields with `db.put_photo(...)`.
5. Produce `data/thumbs/{id}.jpg` (up to 1600 px, JPEG 84).
6. Compute and save scene + hook vectors with `_embed_photos([id])`.

`run()` is incremental; `photo_is_current()` checks mtime + size. If `error` is set, it retries. If embeddings are missing, only embeddings are computed. At the end, if `prune=True`, records not present in the folder are deleted.

### 8.5 Known indexing traps

- **`--limit` + default prune:** `run()` first truncates the file list to `limit`, then calls `delete_photos_except(files)`. This deletes DB records for photos outside the limit. Always pass **`--no-prune`** when using `--limit` or `--dir`. This is current behavior; the warning is documentation, not a code fix.
- **`--dir` + prune:** For the same reason, use `--no-prune` when trying a different folder so the main archive is not deleted.
- **Large images:** 89 MB / 63 MB PNGs can trigger Pillow `DecompressionBombWarning`; full-resolution decoding stresses memory. `max_image_px` only shrinks the copy sent to the VLM; the original is still opened.
- **Truncated JSON:** If `num_predict` is too low, JSON is cut off; `extract_json` tries to recover a balanced fragment, otherwise a retry is made.
- **Model change:** When the VLM model changes, old rich fields do not reflect the new model's quality; `--force` is required.
- **Language change:** Existing analyses are not rewritten automatically. After changing `ollama.output_language`, run `scripts/index_photos.py --force` to replace old-language captions/tags with the new language. The storyboard signature changes because reindexing updates `indexed_at`, so storyboards are recomputed. If you only change the config and do not reindex, photos keep their old language.
- **One-off language run:** `scripts/index_photos.py --language tr --force` reindexes in Turkish without changing `config.yaml`. Subsequent runs use the config language again; reindex once more if you want them consistent.

---

## 9. API and WebSocket contract

### 9.1 REST

| Method | Path | Body / parameters | Response |
| --- | --- | --- | --- |
| GET | `/health` | — | `{"ok":true,"clients":N,"demo":bool}` |
| GET | `/api/state` | — | Current state JSON |
| GET | `/api/photos` | — | `{"count","indexed","failed","photos":[...]}` |
| GET | `/photos/{id}` | — | JPEG (thumbnail if available, otherwise original) |
| POST | `/api/photos/{id}/fit` | `{"fit":"cover"|"contain"}` | `{"ok":true,"id","fit"}` |
| POST | `/api/photos/fit` | `{"ids":[1,2],"fit":"contain"}` | `{"ok":true,"updated":N,"fit"}` |
| GET | `/wallpaper/` | — | Static wallpaper |
| GET | `/editor/` | — | Static editor |
| GET | `/` | — | Redirect to `/wallpaper/` |
| WS | `/ws` | — | State stream |

`/api/photos` item: `id, name, caption, description, place, time_of_day, weather, season, light, setting, colors[], subjects[], actions[], symbols[], lyric_hooks[], tags[], mood[], fit, error`. If `fit` is empty in the DB, the API returns `"auto"`; the frontend normalizes `auto` to `cover`. New records are expected to be `cover` thanks to migration.

### 9.2 WebSocket behavior

- When a client connects, the server immediately sends `engine.state`.
- The client may periodically send an empty text message; the server swallows it with `receive_text()` (keepalive).
- The engine produces state on every tick; `_publish()` only skips idle→idle repeats. While playing, up to 4 messages per second can be sent.
- If the client disconnects, it reconnects with backoff starting at 400 ms and growing to 8 seconds; during this time, 700 ms HTTP polling takes over.
- In `wallpaper/app.js`, `?ws=ws://...` and `?state=http://...` can override addresses for testing.

### 9.3 Example state

```json
{
  "type": "state",
  "ts": 1796479975.686,
  "track": {
    "key": "coldplay|yellow",
    "title": "Yellow",
    "artist": "Coldplay",
    "album": "Parachutes",
    "duration": 266.0,
    "position": 61.3,
    "playing": true,
    "app_id": "Microsoft.ZuneMusic_..."
  },
  "line": {
    "index": 12,
    "text": "I wrote a song for you",
    "start": 60.2,
    "end": 64.8,
    "progress": 0.25
  },
  "prev": "I came along",
  "next": "And all the things you do",
  "lyrics": {"status": "ready", "source": "lrclib", "synced": true, "line_count": 49},
  "mood": {
    "energy": 0.6,
    "brightness": 0.5,
    "tempo": 0,
    "style": "aurora",
    "palette": ["#406e9d", "#356182", "#8b5734"],
    "source": "photo"
  },
  "photo": {
    "id": 27,
    "url": "/photos/27",
    "caption": "Two figures stand on a quiet terrace under the night sky.",
    "meta": "terrace · night",
    "fit": "cover",
    "score": 0.5041
  }
}
```

Idle: `track=null`, `line=null`, `photo=null`, `mood.source="idle"`, `lyrics.status="idle"`.

---

## 10. Interfaces

### 10.1 Wallpaper (`wallpaper/`)

- `app.js` updates the DOM through a single `render(state)` function.
- The photo layer crossfades between two `<img>` elements (`photoA`, `photoB`); the new image is preloaded with `Image` and assigned when loaded.
- `cover` mode uses `object-fit: cover`; `contain` mode uses `object-fit: contain` plus a blurred background of the same photo.
- `mood.palette` is written to three CSS variables; lyric shadow, orbs, and the progress bar use these colors.
- The photo `caption` and `meta` are shown as a small note in the bottom-right.
- The cover in the bottom card is **not album art**; it is a thumbnail of the selected photo.
- UI text is English: idle state, badges (`live`, `paused`, `finding lyrics`, `plain lyrics`, `no lyrics`, `offline`), connection tooltip, and the `en-GB` 24-hour clock.
- `prefers-reduced-motion` disables orb and lyric animations.

### 10.2 Editor (`editor/`)

- Loads all photos with `GET /api/photos`.
- Search works over name, caption, description, place, time, weather, setting, tags, hooks, and subjects using locale-independent folding (supports Turkish characters).
- Filters: all / cover / contain.
- Single saves are optimistic: the UI updates immediately and rolls back on failure.
- Bulk save uses `POST /api/photos/fit`; selection is cleared afterward.
- The comparison modal shows cover and contain versions of the same image side by side.
- The editor requires the server; static files are served from the `/editor` mount.
- All labels, summaries, toasts, and aria text are English.

### 10.3 Lively manifest

`wallpaper/LivelyInfo.json`:

- `Type: 1` = web wallpaper.
- `FileName: index.html`.
- `Preview` and `Thumbnail` appear in the Lively library.
- Lively opens files from its own local HTTP server; therefore `127.0.0.1:8765` in JS must stay fixed. Using `location.host` would look for the API on the wrong port.

---

## 11. Development workflow

### 11.1 Environment

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
ollama pull qwen3-vl:4b-instruct
```

### 11.2 Quick validation

```powershell
# Syntax
.\.venv\Scripts\python.exe -m compileall -q app scripts

# Unit tests
.\.venv\Scripts\python.exe -m unittest discover -s tests -v

# Frontend syntax
node --check wallpaper\app.js
node --check editor\app.js

# Demo UI
.\.venv\Scripts\python.exe scripts\run.py --demo

# Real server
.\.venv\Scripts\python.exe scripts\run.py --log-level info
```

Check in the browser:

- `http://127.0.0.1:8765/wallpaper/` — lyrics, photo, palette, connection dot.
- `http://127.0.0.1:8765/editor/` — fit selection, search, bulk actions.
- `http://127.0.0.1:8765/api/state` — raw state.
- `http://127.0.0.1:8765/api/photos` — index and rich fields.
- `http://127.0.0.1:8765/health` — client count.

### 11.3 Logs

| Log | When |
| --- | --- |
| `logs/server.log` | Server started with `baslat.bat` |
| `logs/index-error.log` | Traceback if indexing crashes |
| `logs/index-*.log` | Manually redirected indexing output |
| Uvicorn console | When run from a terminal |

UI text and CLI output are English; **log messages and code comments remain Turkish** by project convention. Turkish characters may look broken in a PowerShell console; this is an encoding issue, not a code issue. Use `chcp 65001` or Windows Terminal.

### 11.4 Version control

The repository is versioned with Git; the starting branch is `main`.

`.gitignore` excludes `.venv/`, `__pycache__/`, `data/`, `logs/`, `photos/`, `lyrics/`, `_yedek/`, and `*.pyc`. Photos and lyrics are user data and must not be added to the repository.

### 11.5 Backup before changes

- DB schema/migration: back up `data/app.db` + WAL files.
- VLM prompt/schema or output language: back up the DB before `--force`.
- Embedding model: back up the DB before `reembed.py`.
- Matching weights: bump `MATCHER_VERSION`; update the constant in the test too.

---

## 12. Known risks and technical debt

Priority: **P0** = data loss/wrong results, **P1** = quality/scale, **P2** = maintenance/convenience.

| # | Priority | Risk | Location | Impact / note |
| --- | --- | --- | --- | --- |
| 1 | P0 | `--limit` with default prune deletes DB records for photos outside the limit | `indexer.run()` | `--no-prune` is mandatory when using `--limit` or `--dir`. |
| 2 | P0 | Storyboard signature does not include the embedding model/dimension | `matcher._signature_payload()` | After `reembed.py`, old storyboards may look valid; bump `MATCHER_VERSION`. |
| 3 | P1 | Plain (unsynchronized) lyrics are not displayed | `lyrics.py` + `engine.py` | `plain` text exists in the DB but `Line[]` is empty; the UI only shows a badge. |
| 4 | P1 | Matching weights are hand-tuned; no evaluation set | `matcher.py` | Changes are not objectively measured as better or worse. |
| 5 | P1 | `phash` is stored but unused for duplicate detection | `indexer.py` / `matcher.py` | Duplicates of the same photo can repeat in the storyboard; the current archive has no duplicates. |
| 6 | P1 | `mood.energy/brightness/tempo/style` are placeholders | `mood.py` | The UI only uses `palette`; there is no real audio analysis. |
| 7 | P1 | Dependency versions are not pinned | `requirements.txt` | Future `pip install` runs may bring different versions. |
| 8 | P1 | SQLite has no `busy_timeout` | `db.py` | `database is locked` is possible under heavy concurrent writes. |
| 9 | P1 | `matcher` uses the DB's private `_lock`/`_conn` fields | `matcher.py` | Encapsulation violation; breaks if the DB API changes. |
| 10 | P2 | CORS `allow_origins=["*"]` | `server.py` | Practical for local use; can be tightened. |
| 11 | P2 | No single-instance/port protection | `baslat.bat`, `main.py` | A second launch can fail silently due to a port conflict. |
| 12 | P2 | No log rotation | `logs/` | Long-running installs can accumulate gigabytes of logs. |
| 13 | P2 | No schema version table; migrations are manual | `db.py` | Rollback/forward migration tracking is difficult. |
| 14 | P2 | No automated frontend tests | `wallpaper/`, `editor/` | Regressions are caught manually only. |
| 15 | P2 | Indexing progress is not exposed via API | `index_photos.py` | Only log/CLI output exists. |
| 16 | P2 | `soundcard` and `scipy` are unused | `requirements.txt` | Unnecessary install weight; may be used later for WASAPI. |
| 17 | P2 | `/api/photos` can return `fit="auto"` for old records | `server.py` | The frontend normalizes it, but it is still inconsistent. |
| 18 | P2 | DB connection is not explicitly closed at lifespan shutdown | `main.py` / `server.py` | WAL may remain at process exit; harmless, but a clean shutdown is better. |
| 19 | P2 | `ConnectionResetError` log noise on WebSocket close | `server.py` / asyncio | Cosmetic, not functional. |
| 20 | P2 | No album art | `nowplaying.py` / `wallpaper` | SMTC thumbnail is not read; the bottom card shows a photo thumbnail. |
| 21 | P1 | Existing analyses keep their original language after changing `output_language` | `app/vision.py`, `app/indexer.py` | Run `scripts/index_photos.py --force` to rewrite captions/tags; until then, old and new photos may be in different languages. |
| 22 | P2 | Keyword stemming is Turkish-specific | `app/matcher.py` | English works without stemming; other languages rely mainly on multilingual embeddings. |

---

## 13. Debugging guide

| Symptom | First place to look | Command / check |
| --- | --- | --- |
| Server does not start | Is port 8765 in use? | `Get-NetTCPConnection -LocalPort 8765 -State Listen` |
| No health response | Is the process alive? | `Invoke-WebRequest http://127.0.0.1:8765/health` |
| Music not showing | SMTC session | `scripts\test_nowplaying.py` |
| No lyrics | LRCLIB/local file | `logs\server.log`; `lyrics` field in `/api/state` |
| No photos | Index/vectors | `/api/photos`; `scene` and `hook` counts |
| Matcher finds few photos | Missing vectors | log line `"fotoğraf eşleştirici hazır: N"`; `reembed.py` |
| Wrong match | Storyboard/score | `/api/state` `photo.score`; DB `storyboards` |
| VLM error | Ollama/model | `ollama list`, `ollama ps`, `scripts\test_vlm.py --image ...` |
| Indexing crashed | Traceback | `logs\index-error.log` |
| DB locked | Concurrent process | Stop the server/indexing; run a single instance |
| Lively is blank | Origin/URL | Open in a browser; `127.0.0.1:8765` in JS; Lively cache |
| Turkish characters broken | Terminal code page | `chcp 65001`; files are UTF-8 |
| Photo captions in the wrong language | Output language/reindex | `ollama.output_language`; `scripts\index_photos.py --force` |
| Photo meta shows "unknown" | Old/new categorical values | Check `engine._build_state`; both `unknown` and `belirsiz` are hidden |

### 13.1 Useful SQL

```sql
-- Photo and vector counts
SELECT COUNT(*) FROM photos WHERE error IS NULL;
SELECT kind, COUNT(*) FROM photo_embeddings GROUP BY kind;

-- Failed photos
SELECT id, path, error FROM photos WHERE error IS NOT NULL;

-- Storyboard versions
SELECT track_key, json_extract(payload, '$.signature.algo') AS algo,
       json_array_length(json_extract(payload, '$.lines')) AS lines
FROM storyboards;

-- Photo distribution for one track
SELECT json_extract(value, '$.photo_id') AS photo_id, COUNT(*) AS uses
FROM storyboards, json_each(json_extract(payload, '$.lines'))
WHERE track_key = 'coldplay|yellow' AND json_extract(value, '$.hold') = 0
GROUP BY photo_id ORDER BY uses DESC;
```

SQLite `json1` is usually enabled in Python's standard SQLite build; if not, parse JSON on the Python side.

### 13.2 Resetting a storyboard

To regenerate one track's flow:

```sql
DELETE FROM storyboards WHERE track_key = '...';
```

To reset everything: `DELETE FROM storyboards;`. This does not touch photos or lyrics. If the server is running, it sees the new signature within 20 seconds and recomputes the flow; stopping the server first is safer.

### 13.3 Embedding model change checklist

1. Stop the server.
2. Update `config.yaml` → `embedding.model` and `embedding.dim`.
3. Bump `MATCHER_VERSION` (e.g. 4 → 5) and update the expected value in `tests/test_matcher_selector.py`.
4. Back up the DB.
5. Run `scripts\reembed.py`.
6. Optionally clear the `storyboards` table.
7. Start the server; verify the `"sahne+imge N boyut"` line in the log.
8. Compare old and new matches on a few tracks.

### 13.4 VLM prompt/schema/language change checklist

1. Back up the DB.
2. Update `app/vision.py` prompt/normalization (and `FIELD_LABELS`/`FIELD_HINTS` if adding fields or localizing categories).
3. Update `config.yaml` → `ollama.output_language` if the default language changes.
4. Run `scripts\index_photos.py --force` (whole archive).
5. If new fields were added, update the chain: `db.py` migration + `put_photo` + `/api/photos` + `photo_text` + `matcher._photo_keywords`.
6. Bump `MATCHER_VERSION` (photo text changed, so old storyboards are invalid).
7. Verify tests and the browser UI.
8. Optionally run a one-off language check with `scripts\test_vlm.py --image photos\example.jpg --language en`.

---

## 14. Extension points

### 14.1 Adding new photo metadata

Touch these in order:

1. `app/vision.py`: `build_prompt()` schema + `FIELD_LABELS`/`FIELD_HINTS` + `normalize_analysis()` return.
2. `app/db.py`: `_SCHEMA`, `_migrate()` (new column), `put_photo()` parameters.
3. `app/indexer.py`: `put_photo(...)` inside `_index_one()`.
4. `app/server.py`: `/api/photos` output.
5. `app/indexer.py`: `photo_text()` (if it should enter the vector).
6. `app/matcher.py`: `_photo_keywords()` (if it should enter keyword overlap).
7. Bump `MATCHER_VERSION`; reindex with `--force`.
8. Update README + this map.

### 14.2 Adding a new API endpoint

- Add it inside `server.create_app()`.
- Use a Pydantic model (like the existing `FitRequest`).
- Access DB/matcher through `engine`; do not use `_conn` directly.
- Add error handling in the editor/wallpaper client.
- If the change breaks the `/api/photos` contract, update the frontend together.

### 14.3 Adding a new matching signal

- Add a weighted term inside `scores()`.
- Keep weights explicit; normalizing the total to 1 is not mandatory but makes comparison easier.
- Bump `MATCHER_VERSION`.
- Measure precision@1, coverage, and repeat rate on an evaluation set of at least 10–20 tracks.
- If the new signal is not in the DB, set up the migration + indexer + reembed chain.

### 14.4 Adding a new language / lyric format

- `app/vision.py`: add the language to `LANGUAGE_NAMES`; to localize categorical fields, add labels for that language to `FIELD_LABELS`, extend `_category_language()`, and update `_localize()`. Without labels, free text is localized but categorical values remain English.
- `app/vision.py`: add aliases/hints if the language should normalize into the known vocabulary.
- `app/util.py: norm()`: generalize language-specific folding.
- `app/matcher.py`: `_TR`, `_SUFFIXES`, `_STOPWORDS` are language-specific; add stemming/stopwords for the new language if lexical overlap matters.
- `app/lrc.py` supports standard LRC; enhanced LRC (word timing) requires extending the `Line` model.
- LRCLIB is multilingual; local file matching relies on normalized title/artist.
- Cross-language matching is primarily handled by the multilingual embedding model; lexical overlap is strongest when photo text and lyrics share a language.

### 14.5 Adding a new image source

- `indexer.discover()` scans only a local folder; a cloud/phone source needs a new `discover` layer.
- `path` must be unique in the new source; if `mtime/size` are unavailable, use a content hash.
- Preserve `data/thumbs` and the `/photos/{id}` stream.

---

## 15. Performance profile

Example measurements from this setup:

| Item | Value |
| --- | --- |
| Photos | ~150 |
| Rich-schema 4B indexing | ~1.8–2 min/photo |
| 100 photos | 182 min 22 s, 0 errors |
| 45 photos | 80 min 22 s, 0 errors |
| Embedding | 768 dimensions, CPU (`CPUExecutionProvider`) |
| VLM | 3.9 GB, ~53% CPU / 47% GPU (Ollama offload) |
| Engine tick | 250 ms |
| Storyboards | 11 tracks, 547 lines, 145 unique photos |
| Average match score | ~0.37 (min ~0.14, max ~0.70) |
| Tests | 39 unittest cases, ~0.5 s |

The bottleneck is **VLM indexing**, not matching. For ~150 photos with two 768-dimensional matrices and a 50-line song, cosine operations are negligible; the real cost is model loading and VLM inference.

Improvement ideas:

- Run indexing overnight/idle; use 2B for a first pass and 4B for hard examples.
- Keep the VLM image at 768 px; higher resolution is often unnecessary.
- Tune `num_predict` to the schema length; too high wastes time.
- Run only one indexing process at a time to avoid SQLite write contention.
- Cache line vectors once when lyrics load (future improvement).

---

## 16. Test strategy

Current tests cover several critical behaviors:

- peak detection and engine peak replay/live behavior,
- selection quota/history penalty and `MATCHER_VERSION`,
- the `fit` data model and migration,
- VLM language prompts and normalization (English/Turkish, legacy aliases, fallbacks).

Missing and recommended tests:

| Area | Suggested test |
| --- | --- |
| `vision.normalize_analysis` | Missing fields, aliases, invalid mood, broken JSON, truncated JSON (partially covered) |
| `lrc.parse_lrc` | Multiple timestamps, offset, inline tags, BOM, empty lines |
| `lyrics._find_local` | Exact title, artist+title, wrong match, Turkish characters |
| `engine._find_line` | Before first line, exact boundary, last line, empty list |
| `engine._build_state` | Photo present/absent, intro/outro, fit, palette, `unknown`/`belirsiz` hiding |
| `matcher._context_vectors` | Neighbor/theme weights, empty-line mask |
| `matcher.build_for_track` | Cache hit/miss, line-hash change, algo change |
| `server` | `/api/photos` fields, fit POST, 404 |
| Frontend | Playwright: WS state, photo crossfade, editor save |

Test command is above. There is no CI; if added, a gate of `compileall` + `unittest` + perhaps `ruff`/`pyright` is recommended.

---

## 17. Development protocol with an LLM agent

This codebase was largely developed with an LLM agent. To keep quality high while continuing that approach:

1. **Read the map first.** Do not change anything without this file + README + `config.yaml`.
2. **Small, reversible diffs.** Do not change matching, DB schema, and UI at the same time.
3. **Plan + acceptance criteria + test command.** Write "I will change this, this test will pass, this log will appear" before coding.
4. **Ask first about data-loss risk.** `--force`, `--limit`, prune, DB deletion, and bulk reindex require human approval.
5. **Verify by measuring.** `compileall` alone is not enough; check `/api/state`, `/api/photos`, a browser screenshot, and logs together.
6. **Keep version constants in sync.** When `MATCHER_VERSION` changes, the test constant must change too.
7. **Do not touch private fields.** Add a DB API instead of using `db._conn` / `db._lock`.
8. **Think about the cache key.** New field entering the vector → `MATCHER_VERSION`; VLM schema change → `--force`; embedding model change → `reembed` + version.
9. **Pin dependencies.** `requirements.txt` versions should be pinned; otherwise "it worked on my machine" is a risk.
10. **Update documentation in the same change.** README + this map + config comments.
11. **Expand tests.** At minimum, add a unit test for the module you touched.
12. **Use Git.** Without branch/commit history, rollback is hard; commit each meaningful change separately.

### 17.1 Short context to give an LLM agent

```
Project: Versekare music wallpaper running on Windows SMTC + Lively.
Core: app/engine.py, app/matcher.py, app/vision.py, app/db.py.
Rules:
- Do not touch user photos/lyrics.
- If the DB schema changes: migration + backup + test.
- If matching changes: bump MATCHER_VERSION and update the test.
- If the VLM prompt/schema changes: --force reindex is required; ask first.
- If the VLM output language changes: reindex with --force; old rows keep their old language.
- Do not run --limit/--dir without --no-prune.
- Server is 127.0.0.1:8765; Lively opens from its own origin; keep the API address fixed.
- Verify: compileall + unittest + /api/state + /api/photos + browser.
```

---

## 18. Quick reference: common commands

```powershell
# Server
.\baslat.bat
.\.venv\Scripts\python.exe scripts\run.py --demo

# Indexing
.\indexle.bat
.\.venv\Scripts\python.exe scripts\index_photos.py --force
.\.venv\Scripts\python.exe scripts\index_photos.py --dir photos --no-prune
.\.venv\Scripts\python.exe scripts\index_photos.py --language tr --force

# Embeddings
.\.venv\Scripts\python.exe scripts\reembed.py

# Tests
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m compileall -q app scripts
node --check wallpaper\app.js
node --check editor\app.js

# Diagnostics
.\.venv\Scripts\python.exe scripts\test_nowplaying.py
.\.venv\Scripts\python.exe scripts\test_vlm.py --image photos\ornek.jpg
.\.venv\Scripts\python.exe scripts\test_vlm.py --image photos\ornek.jpg --language tr

# Health
Invoke-WebRequest http://127.0.0.1:8765/health
Invoke-RestMethod http://127.0.0.1:8765/api/state
Invoke-RestMethod http://127.0.0.1:8765/api/photos
```

---

## 19. License and provenance

- `wallpaper/LivelyInfo.json` declares the license as `Proprietary`; the root `LICENSE` file contains the proprietary, non-commercial license text owned by BERKASCEK. The project is not open source.
- The project is built on a local VLM (`qwen3-vl`), fastembed (`paraphrase-multilingual-mpnet-base-v2`), FastAPI, Lively Wallpaper, and LRCLIB. Third-party components retain their own licenses.
- Photos and lyrics belong to the user; they must not be distributed in this repository.

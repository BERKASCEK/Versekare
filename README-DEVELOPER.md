# Geliştirici Haritası — Versekare

Bu doküman projeyi devralacak geliştiriciler ve kod tabanında çalışacak yapay zekâ ajanları için yazıldı. Amacı yalnızca dosyaları listelemek değil; **hangi dosyanın neyden sorumlu olduğunu, verinin nasıl aktığını, hangi değişikliğin hangi önbelleği geçersiz kıldığını ve nerede tuzaklar olduğunu** tek yerden anlatmak.

> Kullanıcı kurulumu, Lively entegrasyonu ve sorun giderme için önce [README.md](README.md) dosyasına bak.

---

## 1. Bir bakışta

| Katman | Teknoloji | Girdi | Çıktı |
| --- | --- | --- | --- |
| Medya okuma | WinRT SMTC (`winrt-Windows.Media.Control`) | Windows medya oturumu | `TrackSnapshot` |
| Söz | Yerel `.lrc` + LRCLIB + SQLite önbelleği | Sanatçı/parça/albüm/süre | `Line` listesi |
| Fotoğraf indeksleme | Ollama VLM + fastembed | Fotoğraf dosyaları | Zengin metin + 2 vektör + palet |
| Eşleştirme | NumPy kosinüs benzerliği + Türkçe kelime örtüşmesi + cezalı seçim | Söz satırları + fotoğraf vektörleri | Satır başına fotoğraf (`storyboard`) |
| Sunum | FastAPI + WebSocket + statik HTML/CSS/JS | Motor durumu | Lively web duvar kağıdı |
| Ayar | `config.yaml` + dataclass varsayılanları | — | `Config` |

Çalışma zamanında **tek bir Python süreci** vardır: FastAPI/uvicorn. VLM yalnızca indeksleme sırasında, ayrı bir CLI sürecinde kullanılır. Metin gömme modeli hem indeksleme hem sunucu sürecinde yüklenir.

Windows'a özgü tek bağımlılık SMTC okumasıdır. Diğer katmanlar (söz, DB, eşleştirme, web) platformdan bağımsız yazılmıştır; yine de proje Windows + Lively hedefiyle tasarlandı.

---

## 2. Büyük resim: veri akışı

### 2.1 Çalışma zamanı

```
Windows SMTC
    │  (title, artist, album, position, playing, duration)
    ▼
app/nowplaying.py  ──► TrackSnapshot
    │
    ▼
app/engine.py  ── her 250 ms ──► PositionClock (yumuşatılmış pozisyon)
    │
    ├── parça değiştiyse ──► app/lyrics.py ──► .lrc / LRCLIB / SQLite
    │                              │
    │                              ▼
    │                        Line[] (start, end, text)
    │
    ├── sözler hazırsa ──► app/matcher.py
    │                          │
    │                          ├── DB'den scene + hook vektörleri
    │                          ├── satır bağlamı (komşu + tema)
    │                          ├── hibrit skor + kelime örtüşmesi
    │                          └── cezalı/çeşitlendirilmiş seçim
    │                              │
    │                              ▼
    │                        storyboard (satır → photo_id)
    │
    └── her tick ──► _build_state()
                         │
                         ├── line/prev/next
                         ├── photo (id, url, caption, meta, fit)
                         ├── mood (fotoğraf paleti)
                         └── lyrics meta
                              │
                              ▼
                        StateHub.broadcast()
                              │
                              ▼
                        WebSocket /ws ──► wallpaper/app.js
```

### 2.2 İndeksleme (ayrı CLI süreci)

```
scripts/index_photos.py
    │
    ▼
app/indexer.py: discover()
    │  dosya mtime + size DB'dekiyle aynı mı?
    ├── evet ──► atla (gömmeler eksikse yalnızca gömme hesapla)
    └── hayır
           │
           ├── Pillow: EXIF yönü, boyut, dHash, renk paleti
           ├── app/vision.py: Ollama /api/chat → JSON → normalize_analysis()
           ├── app/db.py: put_photo() → photos
           ├── data/thumbs/{id}.jpg üret
           ├── app/embeddings.py:
           │      scene metni → vektör
           │      hook metni  → vektör
           └── app/db.py: put_embedding(kind='scene'|'hook')
```

### 2.3 Storyboard önbelleği

```
matcher.build_for_track(track_key, lines)
    │
    ├── storyboards tablosunda kayıt var mı?
    │      signature == güncel imza?
    │      lines_hash == güncel söz hash'i?
    │      satır sayısı aynı mı?
    ├── evet ──► doğrudan döndür (hızlı)
    └── hayır ──► storyboard() hesapla → put_storyboard()
```

Storyboard imzası şunları içerir: fotoğraf sayısı, son fotoğraf id'si, en büyük `indexed_at`, vektör türü sayıları, `MATCHER_VERSION`. **Söz metni hash'i ayrıca kontrol edilir.** Fotoğraf arşivi değişince motor 20 saniyede bir imzayı kontrol eder ve çalan şarkının akışını kendiliğinden tazeler.

---

## 3. Dizin haritası

```
Versekare/
├─ app/                     Python çekirdeği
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
├─ scripts/                 CLI ve tanılama araçları
│  ├─ run.py
│  ├─ index_photos.py
│  ├─ reembed.py
│  ├─ make_preview.py
│  ├─ test_nowplaying.py
│  └─ test_vlm.py
├─ wallpaper/               Lively web duvar kağıdı
│  ├─ index.html
│  ├─ app.js
│  ├─ style.css
│  ├─ LivelyInfo.json
│  ├─ preview.jpg
│  └─ thumbnail.jpg
├─ editor/                  Fotoğraf yerleşim editörü
│  ├─ index.html
│  ├─ app.js
│  └─ style.css
├─ tests/                   Birim testleri
├─ data/                    Çalışma zamanında oluşur (SQLite + küçük fotoğraflar)
├─ photos/                  Kullanıcı fotoğraf arşivi (git dışında)
├─ lyrics/                  Yerel .lrc dosyaları (git dışında)
├─ logs/                    Çalışma zamanı günlükleri (git dışında)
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

## 4. Dosya dosya harita

### 4.1 `app/` — çekirdek

| Dosya | Sorumluluk | Önemli semboller / notlar |
| --- | --- | --- |
| `app/__init__.py` | Paket kimliği | `__version__ = "0.1.0"` |
| `app/config.py` | `config.yaml` → dataclass; varsayılanlar; göreli yolları proje köküne göre çözme | `Config`, `PathsConfig`, `ServerConfig`, `LyricsConfig`, `OllamaConfig`, `EmbeddingConfig`, `load_config()`, `_apply()`. `data_dir` otomatik oluşturulur. |
| `app/main.py` | CLI argümanları, logging, DB + Engine + FastAPI kurulumu, uvicorn | `--config`, `--demo`, `--host`, `--port`, `--log-level`. `create_app()` burada çağrılır. |
| `app/nowplaying.py` | Windows SMTC oturumunu okur; başlık/sanatçı/albüm/pozisyon/süre/çalan durumu çıkarır | `TrackSnapshot`, `NowPlaying.read()`, `split_artist_album()`, `_lag()`. Apple Music'in "Sanatçı — Albüm" tuhaflığını ayırır. `clean_title()` ile "Official Video" gibi ekleri temizler. |
| `app/demo.py` | Müzik olmadan arayüz testi için sahte oynatıcı | `DEMO_LRC`, `DemoNowPlaying`. Sabit 84 saniyelik döngü. |
| `app/engine.py` | Asenkron motor: SMTC yoklaması, pozisyon yumuşatma, söz/fotoğraf görevleri, durum üretimi, yayın | `PositionClock`, `_find_line()`, `Engine.start/stop`, `_tick()`, `_begin_track()`, `_load_lyrics()`, `_schedule_photos()`, `_maybe_refresh_photos()`, `_build_state()`, `_publish()`. `TICK = 0.25`. |
| `app/lyrics.py` | Yerel `.lrc` arama, SQLite önbelleği, LRCLIB get/search | `LyricsResult`, `LyricsService.get()`, `_find_local()`, `_fetch_lrclib()`, `_pick_record()`. Başarısız aramalar 24 saat önbellekte tutulur. |
| `app/lrc.py` | LRC ayrıştırıcı | `Line`, `parse_lrc()`. Çoklu zaman damgası, `[offset:]`, satır içi `<mm:ss.xx>` destekler; son satırın `end` değeri `None` olabilir. |
| `app/peaks.py` | Drop/zirve algılama | `DropDetector`, `AudioPeakWorker`, `Peak`, `repeated_section_starts()`, `ANALYZER_VERSION`. WASAPI loopback'ten RMS/bas oranı/spectral flux çıkarır; şarkı dB ortalamasının üstüne çıkan yükselişi başlangıç, ortalamaya dönüşü/tepeden düşüşü kapanış sayar ve `start`/`end` aralığı üretir. Ses cihazı yoksa sessizce devre dışı kalır. |
| `app/util.py` | Metin normalizasyonu ve parça anahtarı | `norm()`, `clean_title()`, `track_key()`, `fmt_time()`, `clamp()`. `track_key` = normalize sanatçı + `|` + normalize başlık. |
| `app/mood.py` | Palet üretimi ve ruh hali yer tutucuları | `palette_from_key()`, `mood_for()`, `idle_mood()`, `photo_palette()`. `energy/brightness/tempo/style` henüz gerçek ses analizi değil; UI yalnızca `palette` kullanır. |
| `app/state.py` | Bağlı WebSocket istemcilerini tutar ve yayın yapar | `StateHub.add()`, `discard()`, `broadcast()`, `count`. Ölü bağlantıları temizler. |
| `app/server.py` | FastAPI uygulaması, REST/WS uçları, statik mount'lar, CORS | `create_app()`, `FitRequest`, `BulkFitRequest`. `/wallpaper` ve `/editor` mount edilir; `/` wallpaper'a yönlendirir. |
| `app/db.py` | SQLite şeması, migration, CRUD, vektör BLOB'ları | `Database`, `_SCHEMA`, `_migrate()`, `put_photo()`, `put_embedding()`, `load_embeddings()`, `set_photos_fit()`, `delete_photos_except()`. WAL + foreign_keys açık; tek bağlantı `RLock` ile korunur. |
| `app/vision.py` | Ollama VLM çağrısı, JSON çıkarma, analiz normalizasyonu | `PROMPT`, `normalize_analysis()`, `extract_json()`, `_balance_json()`, `VisionModel.analyze()`. Eksik/bozuk JSON'da 2 kez yeniden dener; etiket/imge sayısı çok azsa analizi reddeder. |
| `app/embeddings.py` | fastembed sarmalayıcı | `Embedder`, `l2_normalize()`. Model tembel yüklenir; boş metin "boş" olarak gömülür. |
| `app/indexer.py` | Fotoğraf keşfi, VLM analizi, küçük görsel, palet, dHash, gömmeler | `IndexStats`, `photo_text()`, `PhotoIndexer.run()`, `_index_one()`, `_embed_photos()`, `file_signature()`. Artımlı çalışır; her fotoğraftan sonra gömmeyi kaydeder. |
| `app/matcher.py` | Eşleştirmenin kalbi: vektör yükleme, bağlam, skor, seçim, önbellek | `MATCHER_VERSION = 4`, ağırlık sabitleri, `_tokens()`, `_lexical_score()`, `PhotoMatcher.refresh()`, `scores()`, `storyboard()`, `build_for_track()`, `describe()`. |

### 4.2 `scripts/` — CLI ve tanılama

| Dosya | Sorumluluk | Not |
| --- | --- | --- |
| `scripts/run.py` | Sunucuyu başlatır | Yalnızca proje kökünü `sys.path`'e ekleyip `app.main.main()` çağırır. |
| `scripts/index_photos.py` | Fotoğraf indeksleme CLI'ı | `--model`, `--dir`, `--force`, `--limit`, `--no-prune`, `--log-level`. İlerleme ve kalan süre basar; hatayı `logs/index-error.log`'a yazar. |
| `scripts/reembed.py` | VLM'i tekrar çalıştırmadan yalnızca sahne/imge vektörlerini yeniler | Gömme modeli değişince kullanılır. Sunucu kapalıyken çalıştırılmalı. `_embed_photos()` doğrudan çağrılır. |
| `scripts/make_preview.py` | Lively için `preview.jpg` + `thumbnail.jpg` üretir | Fotoğraf verilirse onu 1920×1080 kompozisyona yerleştirir; verilmezse markalı gradyan arka plan kullanır. |
| `scripts/test_nowplaying.py` | SMTC tanılaması | WinRT apartment probe + mevcut oturumun başlık/sanatçı/pozisyon bilgisi. |
| `scripts/test_vlm.py` | Ollama VLM gecikme/çıktı testi | Eski, daha basit şemayı kullanır; güncel zengin şema için `app/vision.py` esastır. |

### 4.3 `wallpaper/` — Lively arayüzü

| Dosya | Sorumluluk | Not |
| --- | --- | --- |
| `wallpaper/index.html` | Duvar kağıdı DOM'u | Arka plan katmanları (`photoA/B`, blur, scrim, orb'lar), üst bar, sözler, alt bilgi kartı, fotoğraf notu, bağlantı noktası. |
| `wallpaper/app.js` | WebSocket bağlantısı, yeniden bağlanma, HTTP polling yedeği, render | `WS_URL` varsayılan `ws://127.0.0.1:8765/ws`; `?ws=` ile değiştirilebilir. `API_ORIGIN` WS URL'inden türetilir ve **http(s)** olmak zorundadır. Fotoğraf çapraz geçişi, `cover/contain`, palet, söz animasyonu, kapak, ilerleme. |
| `wallpaper/style.css` | Görsel tasarım | CSS değişkenleri `--c1/--c2/--c3` paletten gelir. Ken Burns, orb animasyonları, cam efektli alt kart, küçük ekran ve `prefers-reduced-motion` desteği. |
| `wallpaper/LivelyInfo.json` | Lively web duvar kağıdı manifesti | `Type: 1`, `FileName: index.html`, `Preview`/`Thumbnail`. |
| `wallpaper/preview.jpg` / `thumbnail.jpg` | Lively kitaplık görselleri | `scripts/make_preview.py` üretir; fotoğraf vermeden markalı arka planla da çalışır. |

### 4.4 `editor/` — fotoğraf yerleşim editörü

| Dosya | Sorumluluk | Not |
| --- | --- | --- |
| `editor/index.html` | Editör DOM'u | Arama, filtreler, toplu seçim, ızgara, karşılaştırma modalı. |
| `editor/app.js` | Fotoğraf listesini `/api/photos`'tan çeker; `cover/contain` seçimini kaydeder | Tekil `POST /api/photos/{id}/fit`, toplu `POST /api/photos/fit`. İyimser güncelleme + hata durumunda geri alma. |
| `editor/style.css` | Editör görünümü | Karanlık tema; kart, modal, karşılaştırma çerçeveleri. |

### 4.5 `tests/`

| Dosya | Kapsam |
| --- | --- |
| `tests/test_matcher_selector.py` | `MATCHER_VERSION == 4`; kota, kota kapatma, geçmiş kullanım cezası. `scores()` sahte matrisle değiştirilir; vektör modeli yüklenmez. |
| `tests/test_photo_fit.py` | `fit` varsayılanı `cover`; tekil/toplu güncelleme; geçersiz değer; eski `auto` migrasyonu; olmayan fotoğraf. |

Çalıştırma:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

### 4.6 Kök dosyalar

| Dosya | Sorumluluk |
| --- | --- |
| `config.yaml` | Kullanıcı ayarları. Varsayılanlar `app/config.py` içinde. |
| `requirements.txt` | Python bağımlılıkları. **Sürüm sabitlenmemiş**; tekrarlanabilir kurulum için pinlenmesi önerilir. `soundcard` ve `scipy` şu an kodda kullanılmıyor (WASAPI/analiz fikirleri için duruyor). |
| `baslat.bat` | Sunucuyu küçültülmüş pencerede başlatır; çıktıyı `logs/server.log`'a ekler. |
| `indexle.bat` | İndeksleme CLI'ını çalıştırır; hata olsa bile pencereyi açık tutar. |
| `duzenle.bat` | `http://127.0.0.1:8765/editor/` adresini varsayılan tarayıcıda açar. |
| `README.md` | Kullanıcı dokümantasyonu. |
| `README-DEVELOPER.md` | Bu dosya. |

### 4.7 Veri ve yedekler

| Yol | İçerik |
| --- | --- |
| `data/app.db` | Asıl SQLite veritabanı. WAL modunda çalışır; `-wal` ve `-shm` eşlik eder. |
| `data/thumbs/{id}.jpg` | Duvar kağıdı ve editör için en fazla 1600 px JPEG. |
| `photos/` | Kullanıcı fotoğraf arşivi; `.gitignore` ile depo dışında tutulur. |
| `lyrics/` | Yerel `.lrc` dosyaları; `.gitignore` ile depo dışında tutulur. |
| `logs/` | `server.log`, `index-*.log`, `index-error.log`, Ollama indirme logları. Otomatik rotasyon yok. |

---

## 5. Başlangıç ve çalışma zamanı akışı

### 5.1 Sunucu açılışı

1. `scripts/run.py` proje kökünü `sys.path`'e ekler.
2. `app.main.main()` argümanları okur, `load_config()` çağırır.
3. `Database(cfg.db_path)` şemayı kurar, migration çalıştırır.
4. `Engine(cfg, db, demo=...)` oluşturulur; `PhotoMatcher` ve `LyricsService` hazırlanır (gömme modeli henüz yüklenmez).
5. `create_app()` FastAPI uygulamasını ve statik mount'ları kurar.
6. uvicorn lifespan → `engine.start()` → asenkron `_run()` döngüsü başlar.
7. İlk WebSocket bağlantısında istemciye mevcut `engine.state` hemen gönderilir.

### 5.2 Her tick (250 ms)

1. `NowPlaying.read()` → `TrackSnapshot` veya `None`.
2. `None` ise motor boş duruma döner ve yalnızca durum değiştiyse yayın yapar.
3. Parça anahtarı değiştiyse `_begin_track()`: eski görevleri iptal eder, sözleri yükler.
4. `PositionClock.update()` ile pozisyon yumuşatılır.
5. `_maybe_refresh_photos()` 20 saniyede bir arşiv imzasını kontrol eder.
6. `_build_state()` satır, önceki/sonraki, fotoğraf, palet ve söz meta verisini üretir.
7. `_publish()` yalnızca boşta→boşta tekrarını atlar; aksi halde `StateHub.broadcast()`.

### 5.3 Pozisyon yumuşatma

`PositionClock`, SMTC'nin seyrek güncellenen pozisyonunu duvar saatiyle ilerletir. Ham pozisyon son değerden 0.2 saniyeden fazla saparsa (seek) taban sıfırlanır. Duraklatma/oynatma geçişinde taban güncellenir; süre varsa pozisyon süreyle sınırlanır. Bu, sözlerin 250 ms'lik tick'lerde akıcı ilerlemesini sağlar.

---

## 6. Veritabanı

SQLite, WAL, `foreign_keys=ON`, tek bağlantı + `threading.RLock`. Şema `app/db.py` içinde tanımlı; `_migrate()` yalnızca ekleme yapar.

### 6.1 `lyrics_cache`

| Kolon | Tip | Not |
| --- | --- | --- |
| `track_key` | TEXT PK | `norm(artist)|norm(clean_title(title))` |
| `text` | TEXT | LRC veya düz söz |
| `source` | TEXT | `local:...`, `lrclib`, `lrclib-plain` |
| `synced` | INTEGER | 1/0 |
| `found` | INTEGER | 1/0 |
| `fetched_at` | REAL | Unix zaman; başarısız aramalar 24 saat tutulur |

### 6.2 `photos`

| Kolon | Tip | Not |
| --- | --- | --- |
| `id` | INTEGER PK | AUTOINCREMENT; silinen kayıtlardan sonra boşluk olabilir |
| `path` | TEXT UNIQUE | Tam dosya yolu |
| `mtime`, `size` | REAL, INTEGER | Artımlı indeksleme anahtarı |
| `width`, `height` | INTEGER | EXIF yönü düzeltilmiş boyut |
| `caption` | TEXT | Kısa özet |
| `description` | TEXT | Ayrıntılı sahne betimlemesi |
| `subjects`, `actions` | TEXT (JSON) | Kişi/nesne ve eylem listeleri |
| `place`, `time_of_day`, `weather`, `season`, `light` | TEXT | Sahne meta verisi |
| `colors` | TEXT (JSON) | VLM'in saydığı baskın renk adları |
| `symbols` | TEXT (JSON) | Temalar |
| `lyric_hooks` | TEXT (JSON) | Sözlerde geçebilecek somut imgeler |
| `tags` | TEXT (JSON) | Anahtar kelimeler |
| `palette` | TEXT (JSON) | Dosyadan çıkarılan `#rrggbb` paleti |
| `mood` | TEXT (JSON) | Ruh hali sıfatları |
| `setting` | TEXT | `deniz/şehir/doğa/ev/gece/gündüz/insan/soyut/diğer` |
| `phash` | TEXT | 64-bit dHash; şu an yalnızca saklanıyor, tekrar tespitinde kullanılmıyor |
| `indexed_at` | REAL | Başarılı indeksleme zamanı |
| `fit` | TEXT | `cover` (varsayılan) / `contain`; eski `auto` migration'da `cover` olur |
| `error` | TEXT | Başarısız analiz nedeni; doluysa fotoğraf eşleştirmeye alınmaz |

### 6.3 `photo_embeddings`

| Kolon | Tip | Not |
| --- | --- | --- |
| `photo_id` | INTEGER FK | `photos.id`, `ON DELETE CASCADE` |
| `kind` | TEXT | `scene` veya `hook` |
| `dim` | INTEGER | Vektör boyutu (şu an 768) |
| `vector` | BLOB | `array('f')` little-endian float32 |

Birincil anahtar `(photo_id, kind)`. Eski tek vektörlü şema `_migrate()` sırasında `scene` olarak taşınır; `hook` sonradan indekslenir. `embedding_ready_ids(("scene","hook"))` iki türün de var olduğu fotoğrafları döndürür.

### 6.4 `storyboards`

| Kolon | Tip | Not |
| --- | --- | --- |
| `track_key` | TEXT PK | Parça anahtarı |
| `payload` | TEXT (JSON) | `{signature, lines_hash, lines}` |
| `created_at` | REAL | Unix zaman |

`payload.signature`, `matcher._signature_payload()` çıktısıdır; `payload.lines`, satır başına `{line, photo_id, score, hold}` içerir. `hold=True` enstrümantal/boş satırlarda önceki fotoğrafın korunduğunu belirtir.

### 6.5 `track_analysis`

| Kolon | Tip | Not |
| --- | --- | --- |
| `track_key` | TEXT PK | Parça anahtarı |
| `analyzer_version` | INTEGER | `ANALYZER_VERSION`; sürüm değişince önbellek yok sayılır |
| `duration` | REAL | Parça süresi |
| `peaks` | TEXT (JSON) | `[{"at": 32.4, "end": 38.6, "score": 0.91, "kind": "drop"}]` — `at` zirve başlangıcı, `end` kapanışı |
| `created_at` | REAL | Unix zaman |

İlk çalımda canlı algılanan zirve aralıkları burada birikir; sonraki çalımlarda aralık süresiyle tam zamanında tetiklenir.

### 6.6 Yedekleme

WAL modunda tutarlı kopya için:

1. Sunucuyu ve indekslemeyi durdur.
2. `app.db`, `app.db-wal`, `app.db-shm` dosyalarını birlikte kopyala.
3. Alternatif: `sqlite3 data/app.db ".backup data/app.db.bak"`.

Yalnızca `app.db` kopyalamak, WAL'deki son işlemleri kaçırabilir.

---

## 7. Eşleştirme algoritması (`app/matcher.py`)

### 7.1 Sabitler

| Sabit | Değer | Anlam |
| --- | --- | --- |
| `SCENE_WEIGHT` | 0.55 | Sahne/atmosfer vektörünün ağırlığı |
| `HOOK_WEIGHT` | 0.45 | İmge/söz kancası vektörünün ağırlığı |
| `LEXICAL_WEIGHT` | 0.28 | Kelime örtüşmesinin ek ağırlığı |
| `NEIGHBOR_WEIGHT` | 0.40 | Önceki/sonraki satırın bağlama katkısı |
| `THEME_WEIGHT` | 0.20 | Şarkının tamamının tema katkısı |
| `MAX_USES_PER_PHOTO` | 2 | Bir fotoğrafın şarkı başına en fazla kullanımı |
| `USAGE_PENALTY` | 0.08 | Her kullanımda artan ceza |
| `REUSE_WINDOW` | 8 | Son kaç satırın tekrarı cezalandırılır |
| `REUSE_PENALTY` | 0.18 | Tekrar cezasının tabanı |
| `HISTORY_TRACKS` | 3 | Şarkılar arası geçmiş penceresi |
| `HISTORY_WEIGHT` | 0.5 | Geçmiş kullanım cezası çarpanı |
| `HISTORY_CAP` | 2 | Geçmişte sayılacak en fazla kullanım |
| `MATCHER_VERSION` | 4 | Önbellek/uyumluluk sürümü |

### 7.2 Fotoğraf temsili

`app/indexer.py: photo_text(row, kind)`:

- **scene:** `description` (yoksa caption) + `place` + `time_of_day` + `weather` + `season` + `light` + `subjects` + `actions` + `colors` + `mood` + `setting`.
- **hook:** `caption` + `lyric_hooks` + `symbols` + `tags` + `mood`.

Metinler `. ` ile birleştirilir, tekrarlar ayıklanır. Gömme modeli `paraphrase-multilingual-mpnet-base-v2` (768 boyut).

### 7.3 Söz satırı bağlamı

`_context_vectors(texts)`:

```
raw = L2(embed(texts))
theme = L2(mean(raw[boş olmayan satırlar]))
v_i = L2( 2.0*raw_i
        + 0.40*raw_{i-1} (varsa)
        + 0.40*raw_{i+1} (varsa)
        + 0.20*theme )
```

Bu, tek satırın belirsizliğini azaltır; ancak `THEME_WEIGHT` çok yükselirse bütün satırlar şarkının ortalamasına yaklaşır ve tek bir "genel" fotoğraf kazanır. Bu yüzden değerler ölçülü tutulmuştur.

### 7.4 Skor

```
score(line, photo) =
    0.55 * cos(v_line, scene_photo)
  + 0.45 * cos(v_line, hook_photo)
  + 0.28 * lexical_score(line, photo_keywords)
```

`lexical_score`, satırdaki anlamlı token'ların fotoğrafın `lyric_hooks`, `symbols`, `tags`, `subjects`, `actions`, `colors`, mekân/zaman/hava, `mood`, `light`, caption ve description alanlarından üretilen ağırlıklı anahtar kelime sözlüğüyle örtüşme oranıdır. Türkçe için:

- `_fold()`: casefold + Türkçe karakter katlama + NFKD diakritik temizliği.
- `_stem()`: yaygın çekim eklerini (ler/lar, nin, da/de, dan/den, ...) iki geçişte kırpar.
- `_STOPWORDS`: Türkçe ve İngilizce işlev kelimeleri.
- `_similar()`: 4+ harfli token'larda önek eşleşmesi.

Bu heuristiktir; gerçek bir morfolojik analiz değildir. "evlerden" gibi zincirlerde bazen fazla kırpabilir.

### 7.5 Seçim

`storyboard(lines)` her satır için `argmax` yapar, ancak:

1. `usage` vektörü fotoğraf başına kullanımı tutar; skordan `0.08 * usage` düşülür.
2. `max_uses=2`; kullanım sınırına ulaşan fotoğraflar (hepsi değilse) `-inf` yapılır.
3. Son 8 seçimde kullanılan fotoğraflara, yakınlığa göre azalan `0.18` ceza uygulanır.
4. `initial_usage` ile son 3 şarkının kullanımı `min(count,2)*0.5` olarak başlangıç cezasına eklenir.
5. Boş satırlarda yeni seçim yapılmaz; önceki fotoğraf `hold=True` ile korunur.

Bu açgözlü (greedy) bir seçimdir; global optimum değildir. Şarkı içi tekrarı ve tek fotoğrafın domine etmesini engeller, fakat "chorus'ta aynı fotoğraf" gibi yapısal tutarlılığı modellemez.

### 7.6 Önbellek ve geçersizleştirme

`_signature_payload()` şunları döndürür:

```
{
  count: hatalı olmayan fotoğraf sayısı,
  ts: MAX(indexed_at) (3 ondalık),
  last: MAX(id),
  vectors: {scene: N, hook: N},
  algo: MATCHER_VERSION
}
```

`build_for_track()` önbelleği `signature` + `lines_hash` + satır sayısıyla doğrular. **Dikkat:** imza embedding modelini veya vektör boyutunu içermez. Model değiştirip `reembed.py` çalıştırırsan `count/ts/last/vectors` aynı kalabilir; bu yüzden `MATCHER_VERSION`'ı artırmadan eski storyboard'lar geçersizleşmez. Ayrıntı için bölüm 12.

---

## 8. VLM indeksleme (`app/vision.py` + `app/indexer.py`)

### 8.1 Prompt şeması

`PROMPT` şu alanları ister: `caption`, `description`, `subjects`, `actions`, `place`, `time_of_day`, `weather`, `season`, `light`, `colors`, `symbols`, `lyric_hooks`, `tags`, `mood`, `setting`.

Kurallar:

- kimlik tahmini yok, görünmeyen detay uydurma yok,
- kişiler arası mesafe/etkileşim betimlenir,
- `lyric_hooks` somut ve aranabilir imgelerden oluşur,
- tüm metinler Türkçe,
- yalnızca JSON döner,
- emin olunmayan alanlarda `"belirsiz"` kullanılır.

### 8.2 Çağrı

`VisionModel.analyze()`:

- Görseli `ImageOps.exif_transpose` ile yönlendirir, `max_image_px=768` boyutuna küçültür, JPEG quality 84 ile base64 yapar.
- Ollama `/api/chat`; `format: "json"`, `stream: false`, `think: false`.
- `temperature=0.2`, `top_p=0.9`, `num_ctx=4096`, `num_predict=900`.
- HTTP zaman aşımı 300 sn; toplam 3 deneme (2 retry).
- Yanıt `extract_json()` ile ham metin, ```json fence```, dengelenmiş JSON ve `thinking` alanlarından çıkarılır.
- `normalize_analysis()` eksik alanları alias'larla doldurur, listeleri sınırlar, `mood`'u sözlükle eşler, `setting`'i metinden çıkarır.
- Etiket ve `lyric_hooks` ikisi de 4'ten azsa sonuç reddedilir.

### 8.3 Normalizasyon detayları

- `_string_list`: string, liste veya virgül/noktalı virgülle ayrılmış metni temizler; en fazla belirtilen sayıda öğe döndürür.
- `_choice`: izinli değerler + ipuçları + alt dize eşleşmesi.
- `mood`: yalnızca `MOOD_LEXICON` içindeki 17 sıfat; alias'lar (`aşk → romantik`, `hüzün → hüzünlü`, ...).
- `setting`: doğrudan değer yoksa mekân/açıklama/etiketlerden çıkarım.
- `caption` boşsa `description`'ın ilk cümlesi; `description` boşsa caption.
- `colors` VLM'in renk adlarıdır; gerçek `palette` dosyadan ayrıca çıkarılır.

### 8.4 Dosya işleme

`PhotoIndexer._index_one()`:

1. Pillow ile açar, EXIF yönünü düzeltir, RGB'ye çevirir.
2. `width/height`, 64-bit dHash (`_dhash`), 4 renkli medyan-kesim paleti (`_palette`).
3. VLM analizi.
4. `db.put_photo(...)` ile tüm zengin alanları yazar.
5. `data/thumbs/{id}.jpg` üretir (en fazla 1600 px, JPEG 84).
6. `_embed_photos([id])` ile scene + hook vektörlerini hesaplar ve kaydeder.

`run()` artımlıdır; `photo_is_current()` mtime + size kontrolü yapar. `error` doluysa yeniden dener. Gömmeler eksikse yalnızca gömme hesaplanır. İşlem sonunda `prune=True` ise klasörde olmayan kayıtlar silinir.

### 8.5 Bilinen indeksleme tuzakları

- **`--limit` + varsayılan prune:** `run()` önce dosya listesini `limit` kadar keser, sonra `delete_photos_except(files)` çağırır. Bu, limit dışındaki fotoğrafların DB kayıtlarını siler. `--limit` veya `--dir` kullanırken **`--no-prune`** verilmelidir. Bu davranış mevcut kodda böyledir; dokümantasyon uyarısıdır.
- **`--dir` + prune:** Aynı nedenle farklı klasörle deneme yaparken ana arşivin kayıtlarını silmemek için `--no-prune`.
- **Büyük görseller:** 89 MB / 63 MB PNG'lerde Pillow `DecompressionBombWarning` verebilir; tam çözünürlüklü açma belleği zorlar. `max_image_px` yalnızca VLM'e giden kopyayı küçültür; orijinal yine açılır.
- **Yarım kalan JSON:** `num_predict` yetersizse JSON kesilir; `extract_json` dengeli parçayı kurtarmaya çalışır, olmazsa retry yapılır.
- **Model değişimi:** VLM modeli değişince eski zengin alanlar yeni modelin kalitesini yansıtmaz; `--force` gerekir.

---

## 9. API ve WebSocket sözleşmesi

### 9.1 REST

| Yöntem | Yol | Gövde / parametre | Yanıt |
| --- | --- | --- | --- |
| GET | `/health` | — | `{"ok":true,"clients":N,"demo":bool}` |
| GET | `/api/state` | — | Son durum JSON'u |
| GET | `/api/photos` | — | `{"count","indexed","failed","photos":[...]}` |
| GET | `/photos/{id}` | — | JPEG (thumb varsa thumb, yoksa orijinal) |
| POST | `/api/photos/{id}/fit` | `{"fit":"cover"|"contain"}` | `{"ok":true,"id","fit"}` |
| POST | `/api/photos/fit` | `{"ids":[1,2],"fit":"contain"}` | `{"ok":true,"updated":N,"fit"}` |
| GET | `/wallpaper/` | — | Statik duvar kağıdı |
| GET | `/editor/` | — | Statik editör |
| GET | `/` | — | `/wallpaper/` yönlendirmesi |
| WS | `/ws` | — | Durum akışı |

`/api/photos` öğesi: `id, name, caption, description, place, time_of_day, weather, season, light, setting, colors[], subjects[], actions[], symbols[], lyric_hooks[], tags[], mood[], fit, error`. `fit` DB'de boşsa `"auto"` döner; frontend `auto`'yu `cover`'a normalize eder. Yeni kayıtlarda migration sayesinde `cover` beklenir.

### 9.2 WebSocket davranışı

- Sunucu bağlantı kabul edince `engine.state`ı hemen gönderir.
- İstemci periyodik olarak boş metin gönderebilir; sunucu `receive_text()` ile yutar (keepalive).
- Motor her tick'te durum üretir; `_publish()` yalnızca boşta→boşta tekrarını atlar. Yani çalarken saniyede 4 mesaj gidebilir.
- İstemci bağlantı koparsa 400 ms'den başlayıp 8 saniyeye kadar artan backoff ile yeniden bağlanır; bu sırada 700 ms'lik HTTP polling devreye girer.
- `wallpaper/app.js` içinde `?ws=ws://...` ve `?state=http://...` ile test için adres değiştirilebilir.

### 9.3 Durum örneği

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
    "caption": "İki karakter gece gökyüzünde sessiz bir terasda duruyor.",
    "meta": "teras · gece",
    "fit": "cover",
    "score": 0.5041
  }
}
```

Boşta: `track=null`, `line=null`, `photo=null`, `mood.source="idle"`, `lyrics.status="idle"`.

---

## 10. Arayüzler

### 10.1 Duvar kağıdı (`wallpaper/`)

- `app.js` tek bir `render(state)` fonksiyonuyla DOM'u günceller.
- Fotoğraf katmanı iki `<img>` (`photoA`, `photoB`) arasında çapraz geçiş yapar; yeni görsel `Image` ile önceden yüklenir, yüklenince hedefe atanır.
- `cover` modunda `object-fit: cover`, `contain` modunda `object-fit: contain` + aynı fotoğrafın bulanık arka planı kullanılır.
- `mood.palette` üç CSS değişkenine yazılır; söz gölgesi, orb'lar, ilerleme çubuğu bu renkleri kullanır.
- Fotoğraf `caption` ve `meta`, sağ altta küçük bir not olarak gösterilir.
- Alt karttaki kapak, **albüm kapağı değil** seçili fotoğrafın küçük görüntüsüdür.
- `prefers-reduced-motion` orb ve söz animasyonlarını kapatır.

### 10.2 Editör (`editor/`)

- `GET /api/photos` ile tüm fotoğrafları yükler.
- Arama; ad, caption, description, mekân, zaman, hava, setting, tags, hooks, subjects üzerinde Türkçe locale ile çalışır.
- Filtreler: tümü / cover / contain.
- Tekil kaydetme iyimserdir: arayüz hemen güncellenir, istek başarısızsa eski değere döner.
- Toplu kaydetme `POST /api/photos/fit`; seçim temizlenir.
- Karşılaştırma modalı aynı görselin cover ve contain hâlini yan yana gösterir.
- Editörün çalışması için sunucunun açık olması gerekir; statik dosyalar `/editor` mount'undan gelir.

### 10.3 Lively manifesti

`wallpaper/LivelyInfo.json`:

- `Type: 1` = web wallpaper.
- `FileName: index.html`.
- `Preview` ve `Thumbnail` Lively kitaplığında görünür.
- Lively, dosyaları kendi yerel HTTP sunucusundan açar; bu nedenle JS'deki `127.0.0.1:8765` sabit olmalıdır. `location.host` kullanılırsa API yanlış portta aranır.

---

## 11. Geliştirme iş akışı

### 11.1 Ortam

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
ollama pull qwen3-vl:4b-instruct
```

### 11.2 Hızlı doğrulama

```powershell
# Sözdizimi
.\.venv\Scripts\python.exe -m compileall -q app scripts

# Birim testleri
.\.venv\Scripts\python.exe -m unittest discover -s tests -v

# Demo arayüz
.\.venv\Scripts\python.exe scripts\run.py --demo

# Gerçek sunucu
.\.venv\Scripts\python.exe scripts\run.py --log-level info
```

Tarayıcıda kontrol:

- `http://127.0.0.1:8765/wallpaper/` — söz, fotoğraf, palet, bağlantı noktası.
- `http://127.0.0.1:8765/editor/` — fit seçimi, arama, toplu işlem.
- `http://127.0.0.1:8765/api/state` — ham durum.
- `http://127.0.0.1:8765/api/photos` — indeks ve zengin alanlar.
- `http://127.0.0.1:8765/health` — istemci sayısı.

### 11.3 Loglar

| Log | Ne zaman |
| --- | --- |
| `logs/server.log` | `baslat.bat` ile başlatılan sunucu |
| `logs/index-error.log` | İndeksleme çökerse traceback |
| `logs/index-*.log` | Elle yönlendirilen indeksleme çıktıları |
| Uvicorn konsolu | Terminalden çalıştırınca |

Türkçe karakterler PowerShell konsolunda bozuk görünebilir; bu bir kodlama sorunu değildir. `chcp 65001` veya Windows Terminal kullan.

### 11.4 Sürüm kontrolü

Bu depo Git ile sürümlenir; başlangıç dalı `main`'dir.

`.gitignore`; `.venv/`, `__pycache__/`, `data/`, `logs/`, `photos/`, `lyrics/`, `_yedek/` ve `*.pyc` dosyalarını dışarıda tutar. Fotoğraflar ve sözler kullanıcı verisidir; repoya eklenmemeli.

### 11.5 Değişiklik öncesi yedek

- DB şeması/migration: `data/app.db` + WAL dosyalarını yedekle.
- VLM prompt/şema: `--force` öncesi DB yedeği.
- Gömme modeli: `reembed.py` öncesi DB yedeği.
- Eşleştirme ağırlıkları: `MATCHER_VERSION` artır; testteki sabiti de güncelle.

---

## 12. Bilinen riskler ve teknik borç

Öncelik: **P0** = veri kaybı/yanlış sonuç, **P1** = kalite/ölçek, **P2** = bakım/konfor.

| # | Öncelik | Risk | Yer | Etki / not |
| --- | --- | --- | --- | --- |
| 1 | P0 | `--limit` varsayılan prune ile limit dışı fotoğrafların DB kayıtlarını siler | `indexer.run()` | `--limit` veya `--dir` kullanırken `--no-prune` şart. |
| 2 | P0 | Storyboard imzası embedding modelini/boyutunu içermez | `matcher._signature_payload()` | `reembed.py` sonrası eski storyboard'lar geçerli görünebilir; `MATCHER_VERSION` artırılmalı. |
| 3 | P1 | Düz (senkronsuz) sözler gösterilmiyor | `lyrics.py` + `engine.py` | `plain` metin DB'de var ama `Line[]` boş; UI yalnızca rozet gösterir. |
| 4 | P1 | Eşleştirme ağırlıkları elle ayarlı, ölçüm seti yok | `matcher.py` | Değişikliklerin iyi/kötü olduğu objektif ölçülmüyor. |
| 5 | P1 | `phash` saklanıyor ama tekrar tespitinde kullanılmıyor | `indexer.py` / `matcher.py` | Aynı fotoğrafın kopyaları akışta tekrar edebilir; mevcut arşivde tekrar yok. |
| 6 | P1 | `mood.energy/brightness/tempo/style` yer tutucu | `mood.py` | UI yalnızca `palette` kullanır; gerçek ses analizi yok. |
| 7 | P1 | Bağımlılık sürümleri sabit değil | `requirements.txt` | Gelecekteki `pip install` farklı sürümler getirebilir. |
| 8 | P1 | SQLite `busy_timeout` yok | `db.py` | Yoğun eşzamanlı yazmada `database is locked` olasılığı. |
| 9 | P1 | `matcher` DB'nin özel `_lock`/`_conn` alanlarını kullanıyor | `matcher.py` | Kapsülleme ihlali; DB API'si değişirse kırılır. |
| 10 | P2 | CORS `allow_origins=["*"]` | `server.py` | Yerel kullanım için pratik; yine de sıkılaştırılabilir. |
| 11 | P2 | Tek örnek/port koruması yok | `baslat.bat`, `main.py` | İkinci başlatma port çakışmasıyla sessizce başarısız olabilir. |
| 12 | P2 | Log rotasyonu yok | `logs/` | Uzun ömürlü kurulumda GB'larca log birikebilir. |
| 13 | P2 | Şema sürüm tablosu yok; migration elle | `db.py` | Geri alma/ileri migration izleme zor. |
| 14 | P2 | Frontend için otomatik test yok | `wallpaper/`, `editor/` | Regresyonlar yalnızca elle yakalanıyor. |
| 15 | P2 | İndeksleme ilerlemesi API'den izlenemiyor | `index_photos.py` | Yalnızca log/CLI çıktısı var. |
| 16 | P2 | `soundcard` ve `scipy` kullanılmıyor | `requirements.txt` | Gereksiz kurulum yükü; WASAPI için ileride kullanılabilir. |
| 17 | P2 | `/api/photos` eski kayıtlarda `fit="auto"` dönebilir | `server.py` | Frontend normalize ediyor; yine de tutarsız. |
| 18 | P2 | DB bağlantısı lifespan sonunda açıkça kapatılmıyor | `main.py` / `server.py` | Süreç kapanışında WAL kalabilir; zararsız ama düzenli kapanış daha iyi. |
| 19 | P2 | WebSocket kapanışında `ConnectionResetError` log gürültüsü | `server.py` / asyncio | İşlevsel değil, kozmetik. |
| 20 | P2 | Albüm kapağı yok | `nowplaying.py` / `wallpaper` | SMTC thumbnail okunmuyor; alt kart fotoğrafı gösteriyor. |

---

## 13. Hata ayıklama rehberi

| Belirti | İlk bakılacak yer | Komut / kontrol |
| --- | --- | --- |
| Sunucu açılmıyor | Port 8765 dolu mu? | `Get-NetTCPConnection -LocalPort 8765 -State Listen` |
| Sağlık yanıtı yok | Süreç ayakta mı? | `Invoke-WebRequest http://127.0.0.1:8765/health` |
| Müzik görünmüyor | SMTC oturumu | `scripts\test_nowplaying.py` |
| Söz gelmiyor | LRCLIB/yerel dosya | `logs\server.log`; `lyrics` alanı `/api/state` |
| Fotoğraf yok | İndeks/vektör | `/api/photos`; `scene` ve `hook` sayıları |
| Eşleştirici az fotoğraf buluyor | Eksik vektör | logda "fotoğraf eşleştirici hazır: N"; `reembed.py` |
| Yanlış eşleşme | Storyboard/skor | `/api/state` `photo.score`; DB `storyboards` |
| VLM hatası | Ollama/model | `ollama list`, `ollama ps`, `scripts\test_vlm.py --image ...` |
| İndeksleme çöktü | Traceback | `logs\index-error.log` |
| DB kilitli | Eşzamanlı süreç | Sunucuyu/indekslemeyi durdur; tek örnek çalıştır |
| Lively boş | Origin/URL | Tarayıcıda aç; JS'de `127.0.0.1:8765`; Lively önbelleği |
| Türkçe bozuk | Terminal kod sayfası | `chcp 65001`; dosyalar UTF-8 |

### 13.1 Faydalı SQL

```sql
-- Fotoğraf ve vektör sayıları
SELECT COUNT(*) FROM photos WHERE error IS NULL;
SELECT kind, COUNT(*) FROM photo_embeddings GROUP BY kind;

-- Hatalı fotoğraflar
SELECT id, path, error FROM photos WHERE error IS NOT NULL;

-- Storyboard sürümleri
SELECT track_key, json_extract(payload, '$.signature.algo') AS algo,
       json_array_length(json_extract(payload, '$.lines')) AS lines
FROM storyboards;

-- Bir parçanın fotoğraf dağılımı
SELECT json_extract(value, '$.photo_id') AS photo_id, COUNT(*) AS uses
FROM storyboards, json_each(json_extract(payload, '$.lines'))
WHERE track_key = 'coldplay|yellow' AND json_extract(value, '$.hold') = 0
GROUP BY photo_id ORDER BY uses DESC;
```

SQLite `json1` uzantısı Python'un standart SQLite derlemesinde genellikle açıktır; değilse JSON'u Python tarafında ayrıştır.

### 13.2 Storyboard'u sıfırlama

Bir parçanın akışını yeniden üretmek için:

```sql
DELETE FROM storyboards WHERE track_key = '...';
```

Tümünü sıfırlamak için `DELETE FROM storyboards;`. Bu, fotoğraf ve söz verilerine dokunmaz. Sunucu çalışırken yaparsan motor 20 saniye içinde yeni imzayı görüp akışı yeniden hesaplar; yine de sunucuyu kapatıp yapmak daha güvenlidir.

### 13.3 Gömme modeli değişimi kontrol listesi

1. Sunucuyu durdur.
2. `config.yaml` → `embedding.model` ve `embedding.dim` güncelle.
3. `MATCHER_VERSION`'ı artır (ör. 4 → 5) ve `tests/test_matcher_selector.py` içindeki beklenen değeri güncelle.
4. DB yedeği al.
5. `scripts\reembed.py` çalıştır.
6. İstersen `storyboards` tablosunu temizle.
7. Sunucuyu başlat; logda "sahne+imge N boyut" satırını doğrula.
8. Eski ve yeni eşleşmeleri birkaç şarkıda karşılaştır.

### 13.4 VLM prompt/şema değişimi kontrol listesi

1. DB yedeği al.
2. `app/vision.py` prompt/normalizasyonunu güncelle.
3. `scripts\index_photos.py --force` çalıştır (tüm arşiv).
4. Yeni alanlar eklendiyse `db.py` migration + `put_photo` + `/api/photos` + `photo_text` + `matcher._photo_keywords` zincirini güncelle.
5. `MATCHER_VERSION`'ı artır (fotoğraf metni değiştiği için eski storyboard'lar geçersiz).
6. Testleri ve tarayıcıyı doğrula.

---

## 14. Genişletme noktaları

### 14.1 Yeni fotoğraf metadatası eklemek

Sırayla dokunulacak yerler:

1. `app/vision.py`: `PROMPT` + `normalize_analysis()` dönüşü.
2. `app/db.py`: `_SCHEMA`, `_migrate()` (yeni kolon), `put_photo()` parametreleri.
3. `app/indexer.py`: `_index_one()` içinde `put_photo(...)`.
4. `app/server.py`: `/api/photos` çıktısı.
5. `app/indexer.py`: `photo_text()` (vektöre girecekse).
6. `app/matcher.py`: `_photo_keywords()` (kelime örtüşmesine girecekse).
7. `MATCHER_VERSION` artır; `--force` reindex.
8. README + bu harita.

### 14.2 Yeni API ucu

- `server.create_app()` içine ekle.
- Pydantic modeli kullan (mevcut `FitRequest` gibi).
- `engine` üzerinden DB/matcher'a eriş; doğrudan `_conn` kullanma.
- Editör/duvar kağıdı istemcisinde hata yönetimi ekle.
- `/api/photos` sözleşmesini bozacak değişikliklerde frontend'i birlikte güncelle.

### 14.3 Yeni eşleştirme sinyali

- `scores()` içine ağırlıklı terim ekle.
- Ağırlıkları sabit tut; toplamı 1'e normalize etmek zorunlu değil ama karşılaştırmayı kolaylaştırır.
- `MATCHER_VERSION` artır.
- En az 10-20 şarkılık bir değerlendirme setinde precision@1, coverage, repeat rate ölç.
- Yeni sinyal DB'de yoksa migration + indexer + reembed zincirini kur.

### 14.4 Yeni dil / söz biçimi

- `app/util.py: norm()` dil-özel katlamayı genelleştir.
- `app/matcher.py: _TR`, `_SUFFIXES`, `_STOPWORDS` dil-özel.
- `app/lrc.py` standart LRC'yi destekler; enhanced LRC (kelime zamanlaması) için `Line` modeli genişletilmeli.
- LRCLIB çok dilli çalışır; yerel dosya eşleştirme normalize edilmiş başlık/sanatçıya dayanır.

### 14.5 Yeni görsel kaynak

- `indexer.discover()` yalnızca yerel klasörü tarar; bulut/telefon kaynağı için yeni bir `discover` katmanı gerekir.
- Yeni kaynakta `path` benzersiz olmalı; `mtime/size` yoksa içerik hash'i kullanılmalı.
- `data/thumbs` ve `/photos/{id}` akışı korunmalı.

---

## 15. Performans profili

Bu kurulumdaki örnek ölçümler:

| Öğe | Değer |
| --- | --- |
| Fotoğraf | ~150 |
| Zengin şema 4B indeksleme | ~1,8-2 dk/fotoğraf |
| 100 fotoğraf | 182 dk 22 sn, 0 hata |
| 45 fotoğraf | 80 dk 22 sn, 0 hata |
| Gömme | 768 boyut, CPU (`CPUExecutionProvider`) |
| VLM | 3.9 GB, ~%53 CPU / %47 GPU (Ollama offload) |
| Motor tick | 250 ms |
| Storyboard | 11 parça, 547 satır, 145 benzersiz fotoğraf |
| Ortalama eşleşme skoru | ~0,37 (min ~0,14, max ~0,70) |
| Test | 29 unittest, ~0,5 sn |

Darboğaz eşleştirme değil **VLM indekslemedir**. ~150 fotoğraf × 768 boyutlu iki matris ve 50 satırlık bir şarkı için kosinüs işlemleri önemsizdir; asıl maliyet model yükleme ve VLM çıkarımıdır.

İyileştirme fikirleri:

- İndekslemeyi gece/boşta çalıştır; 2B ile ön eleme + 4B ile zor örnekler.
- VLM görselini 768 px'te tut; daha büyük çözünürlük çoğu zaman gereksiz.
- `num_predict` değerini şema uzunluğuna göre ayarla; çok yüksek değer boşuna bekleme yaratır.
- Aynı anda tek indeksleme süreci çalıştır; SQLite yazma çakışmasını önle.
- Eşleştirme için satır vektörlerini söz yüklendiğinde bir kez hesaplayıp önbelleğe almak (gelecek iyileştirme).

---

## 16. Test stratejisi

Mevcut testler yalnızca iki kritik davranışı kapsıyor:

- seçim kotası/geçmiş cezası,
- `fit` veri modeli ve migration.

Eksik kalan ve eklenmesi önerilen testler:

| Alan | Önerilen test |
| --- | --- |
| `vision.normalize_analysis` | Eksik alan, alias, geçersiz mood, bozuk JSON, kesik JSON |
| `lrc.parse_lrc` | Çoklu timestamp, offset, satır içi etiket, BOM, boş satır |
| `lyrics._find_local` | Tam başlık, sanatçı+başlık, yanlış eşleşme, Türkçe karakter |
| `engine._find_line` | İlk satır öncesi, tam sınır, son satır, boş liste |
| `engine._build_state` | Fotoğraf var/yok, intro/outro, fit, palet |
| `matcher._context_vectors` | Komşu/tema ağırlıkları, boş satır maskesi |
| `matcher.build_for_track` | Cache hit/miss, satır hash değişimi, algo değişimi |
| `server` | `/api/photos` alanları, fit POST, 404 |
| Frontend | Playwright ile WS durumu, fotoğraf geçişi, editör kaydetme |

Test çalıştırma komutu yukarıda. CI yok; eklenirse `compileall` + `unittest` + belki `ruff`/`pyright` kapısı önerilir.

---

## 17. LLM ajanıyla geliştirme protokolü

Bu kod tabanı büyük ölçüde bir LLM ajanıyla geliştirildi. Aynı yaklaşımı sürdürürken kaliteyi artırmak için:

1. **Önce haritayı oku.** Bu dosya + README + `config.yaml` olmadan değişiklik yapma.
2. **Küçük ve geri alınabilir diff.** Aynı anda eşleştirme, DB şeması ve UI'yi değiştirme.
3. **Plan + kabul kriteri + test komutu.** "Şunu değiştireceğim, şu test geçecek, şu log görünecek" yazmadan kod yazma.
4. **Veri kaybı riskini önce sor.** `--force`, `--limit`, prune, DB silme, toplu reindex insan onayı ister.
5. **Ölçerek doğrula.** Sadece `compileall` yeterli değil; `/api/state`, `/api/photos`, tarayıcı ekran görüntüsü ve log birlikte kontrol edilmeli.
6. **Sürüm sabitlerini senkron tut.** `MATCHER_VERSION` değişince testteki sabit de değişmeli.
7. **Özel alanlara dokunma.** `db._conn` / `db._lock` yerine DB API'si ekle.
8. **Önbellek anahtarını düşün.** Yeni alan vektöre giriyorsa `MATCHER_VERSION`; VLM şeması değişiyorsa `--force`; gömme modeli değişiyorsa `reembed` + sürüm.
9. **Bağımlılıkları pinle.** `requirements.txt` sürümleri sabitlenmeli; aksi halde "bende çalışıyordu" riski.
10. **Dokümantasyonu aynı değişiklikte güncelle.** README + bu harita + config yorumları.
11. **Testleri genişlet.** En azından dokunduğun modül için bir birim testi ekle.
12. **Git kullan.** Branch/commit geçmişi olmadan geri dönüş zordur; her anlamlı değişikliği ayrı commit'le.

### 17.1 Bir LLM ajanına verilecek kısa bağlam

```
Proje: Windows SMTC + Lively ile çalışan Versekare müzik duvar kağıdı.
Çekirdek: app/engine.py, app/matcher.py, app/vision.py, app/db.py.
Kurallar:
- Kullanıcı fotoğraflarına/sözlerine dokunma.
- DB şeması değişecekse migration + yedek + test.
- Eşleştirme değişecekse MATCHER_VERSION artır ve testi güncelle.
- VLM prompt değişecekse --force reindex gerekir; önce onay al.
- --limit/--dir kullanırken --no-prune olmadan çalıştırma.
- Sunucu 127.0.0.1:8765; Lively kendi origin'inden açar; API adresi sabit kalmalı.
- Doğrulama: compileall + unittest + /api/state + /api/photos + tarayıcı.
```

---

## 18. Hızlı referans: sık kullanılan komutlar

```powershell
# Sunucu
.\baslat.bat
.\.venv\Scripts\python.exe scripts\run.py --demo

# İndeksleme
.\indexle.bat
.\.venv\Scripts\python.exe scripts\index_photos.py --force
.\.venv\Scripts\python.exe scripts\index_photos.py --dir photos --no-prune

# Gömme
.\.venv\Scripts\python.exe scripts\reembed.py

# Test
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m compileall -q app scripts

# Tanılama
.\.venv\Scripts\python.exe scripts\test_nowplaying.py
.\.venv\Scripts\python.exe scripts\test_vlm.py --image photos\ornek.jpg

# Sağlık
Invoke-WebRequest http://127.0.0.1:8765/health
Invoke-RestMethod http://127.0.0.1:8765/api/state
Invoke-RestMethod http://127.0.0.1:8765/api/photos
```

---

## 19. Lisans ve köken

- `wallpaper/LivelyInfo.json` içinde lisans `Proprietary` olarak belirtilmiştir; proje kökündeki `LICENSE` dosyası BERKASCEK'e ait özel mülk, ticari kullanıma kapalı lisans metnini içerir. Proje açık kaynak değildir.
- Proje, yerel VLM (`qwen3-vl`), fastembed (`paraphrase-multilingual-mpnet-base-v2`), FastAPI, Lively Wallpaper ve LRCLIB üzerine kuruludur. Üçüncü taraf bileşenlerin kendi lisansları geçerlidir.
- Fotoğraflar ve şarkı sözleri kullanıcıya aittir; bu depoda dağıtılmamalıdır.

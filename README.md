# Versekare

Windows'ta çalan müziği dinleyen; sözleri orijinal dilinde duvar kağıdına yazan ve her söz satırını kendi fotoğraf arşivinden seçtiği bir fotoğrafla eşleştiren yerel müzik duvar kağıdı.

![Versekare önizlemesi](wallpaper/preview.jpg)

## Özellikler

- **Müzik kaynağı:** Windows medya oturumu (SMTC). Apple Music web oynatıcı, Spotify, YouTube ve Windows medya uygulamalarıyla çalışır.
- **Sözler:** Önce `lyrics/` klasöründeki yerel `.lrc` dosyalarına, yoksa [LRCLIB](https://lrclib.net) aramasına bakar. Sonuçlar SQLite'ta önbelleğe alınır.
- **Fotoğraf eşleştirme:** Yerel görsel-dil modeli (Ollama + `qwen3-vl`), sahne/imge metin gömmeleri ve Türkçe kelime örtüşmesi birlikte kullanılır.
- **Görsel akış:** Seçilen fotoğrafın renk paleti arka plana ve söz efektlerine taşınır; satır geçişleri yumuşak yapılır.
- **Zirve efekti:** Şarkının ortalama ses seviyesine göre yükseliş/kapanış aralıkları bulunur; söz satırı bu aralık boyunca fotoğraf paletiyle parlar. Efekt süresi ve sayısı yapılandırılabilir.
- **Lively Wallpaper:** Duvar kağıdı Lively içinde web duvar kağıdı olarak çalışır. Tarayıcıda da açılabilir.
- **Yerel çalışma:** Fotoğraflar, sözler ve veritabanı bilgisayarda kalır; API anahtarı veya bulut hesabı gerekmez.

## Gereksinimler

| Bileşen | Not |
| --- | --- |
| Windows 10/11 64-bit | SMTC ve WASAPI için gerekli |
| Python 3.11+ | Bu projede 3.13 ile geliştirildi |
| [Ollama](https://ollama.com/) | Yerel görsel model sunucusu |
| `qwen3-vl:4b-instruct` | ~3,3 GB indirme; varsayılan model |
| [Lively Wallpaper](https://www.rocksdanister.com/lively/) | İsteğe bağlı; tarayıcıda da çalışır |
| RAM | 8 GB minimum, 16 GB önerilir |
| Disk | ~10 GB (4B model); daha büyük modellerde artar |

### Model önerileri

**Görsel model (VLM)** — fotoğraf analizi:

| Model | İndirme | Önerilen sistem | Not |
| --- | --- | --- | --- |
| `qwen3-vl:2b-instruct` | ~1,9 GB | 8 GB RAM; GPU yok veya 4 GB VRAM | En hızlı seçenek; açıklamalar daha yüzeysel. |
| `qwen3-vl:4b-instruct` | ~3,3 GB | 16 GB RAM; 4 GB+ VRAM | **Varsayılan ve test edilen.** Kalite/hız dengesi. |
| `qwen3-vl:8b-instruct` | ~6,2 GB | 32 GB RAM; 12 GB+ VRAM | Daha ayrıntılı analiz; daha yavaş. Bu projede test edilmedi. |

**Gömme modeli** — söz/fotoğraf metin eşleştirmesi:

| Model | Boyut | Öneri |
| --- | --- | --- |
| `sentence-transformers/paraphrase-multilingual-mpnet-base-v2` | 768 | **Varsayılan ve test edilen.** Türkçe dahil çok dilli; CPU'da yeterince hızlı. |
| `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` | 384 | Düşük donanımda daha hızlı ve daha az bellek; eşleşme kalitesi biraz daha düşük. |
| `BAAI/bge-m3` | 1024 | Daha güçlü çok dilli model; daha yavaş ve daha fazla bellek. Gelişmiş kullanım, bu projede test edilmedi. |

**Kısa seçim:** GPU yok / 8 GB RAM → 2B; 16 GB RAM + 4 GB VRAM → 4B (varsayılan); 32 GB RAM + 12 GB VRAM → 8B.

> Ollama'daki süssüz `qwen3-vl` etiketleri Thinking varyantına denk gelebilir; bu proje `-instruct` etiketleriyle geliştirildi.
>
> VLM değiştirdikten sonra `config.yaml` → `ollama.model` değerini güncelleyin ve fotoğrafları `--force` ile yeniden indeksleyin. Gömme modelini değiştirirseniz `embedding.model` / `embedding.dim` değerlerini güncelleyin, `scripts/reembed.py` çalıştırın ve `MATCHER_VERSION` değerini artırın.

## Kurulum

```powershell
# 1) Depoyu klonlayın
git clone https://github.com/BERKASCEK/Versekare.git
cd Versekare

# 2) Python sanal ortamı
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# 3) Görsel model
ollama pull qwen3-vl:4b-instruct

# 4) Fotoğraflarınızı photos/ içine koyun (alt klasörler serbest)
#    veya config.yaml içindeki paths.photos_dir değerini değiştirin.

# 5) Fotoğrafları indeksleyin
.\indexle.bat

# 6) Sunucuyu başlatın
.\baslat.bat
```

Ardından tarayıcıda <http://127.0.0.1:8765/wallpaper/> adresini açın.

`baslat.bat` sunucuyu küçültülmüş bir pencerede başlatır ve çıktıyı `logs\server.log` dosyasına yazar. Terminalden çalıştırmak için:

```powershell
.\.venv\Scripts\python.exe scripts\run.py
```

Müzik olmadan arayüzü denemek için:

```powershell
.\.venv\Scripts\python.exe scripts\run.py --demo
```

### Lively Wallpaper

1. Lively'yi açın ve **Duvar Kağıdı Ekle**'yi seçin.
2. Web sayfası/dosya olarak bu depodaki `wallpaper/index.html` dosyasını gösterin.
3. Duvar kağıdını etkinleştirin.

`wallpaper/LivelyInfo.json` başlık, önizleme ve lisans bilgisini içerir. Lively kütüphanesine ekledikten sonra `scripts/sync_lively.py`, sunucu her açılışında proje dosyalarını Lively kopyasıyla eşitler.

### Fotoğraf yerleşimi

Sunucu açıkken `duzenle.bat` tarayıcıda <http://127.0.0.1:8765/editor/> adresini açar. Her fotoğraf için **Tam Ekran** (görseli kaplayacak şekilde kırpar) veya **Sığdır** (tamamını görünür tutar) seçilebilir. Varsayılan tam ekrandır; yalnızca elle değiştirilen fotoğraflar kırpılmadan gösterilir.

## Ayarlar

Başlıca değerler `config.yaml` içinde:

| Anahtar | Varsayılan | Açıklama |
| --- | --- | --- |
| `paths.photos_dir` | `photos` | Fotoğraf arşivi; göreli yol proje köküne göre çözülür |
| `paths.lyrics_dir` | `lyrics` | Yerel `.lrc` klasörü |
| `paths.data_dir` | `data` | SQLite veritabanı ve üretilen küçük görseller |
| `server.host` / `server.port` | `127.0.0.1` / `8765` | Yerel sunucu |
| `lyrics.allow_online` | `true` | LRCLIB sorgusunu aç/kapat |
| `ollama.model` | `qwen3-vl:4b-instruct` | Fotoğraf analizinde kullanılan VLM |
| `ollama.num_gpu` | `99` | VLM katmanlarını GPU'ya offload eder |
| `embedding.model` | `paraphrase-multilingual-mpnet-base-v2` | Metin gömme modeli |
| `peaks.max_peaks` | `9` | Bir çalımda gösterilecek en fazla zirve |
| `peaks.max_peak_s` | `6.0` | Bir zirve efektinin en uzun süresi (sn) |
| `peaks.min_gap` | `10.0` | İki zirve başlangıcı arası en az süre (sn) |

`embedding.dim` ile veritabanındaki vektör boyutu uyuşmazsa eşleştirici daha az fotoğraf kullanabilir. Gömme modelini değiştirdikten sonra `scripts/reembed.py` çalıştırın ve `MATCHER_VERSION` değerini artırın.

## Fotoğraf indeksleme

İndeksleyici her fotoğraf için şunları üretir:

- kısa `caption` ve ayrıntılı bir açıklama,
- kişiler/nesneler, eylemler, mekân, zaman, hava ve ışık bilgisi,
- baskın renkler ve algısal parmak izi,
- sözlerle eşleşebilecek somut imgeler (`lyric_hooks`), etiketler ve ruh hali.

Bu analizden `scene` ve `hook` adlı iki metin gömmesi çıkarılır. Eşleştirici söz satırını komşu satırlar ve şarkı temasıyla zenginleştirir; sahne ve imge benzerliğini Türkçe kelime örtüşmesiyle birleştirir.

```powershell
# Yalnızca yeni/değişen fotoğraflar
.\.venv\Scripts\python.exe scripts\index_photos.py

# Hepsini yeniden analiz et
.\.venv\Scripts\python.exe scripts\index_photos.py --force

# Farklı bir klasörü dene; veritabanındaki diğer kayıtları silme
.\.venv\Scripts\python.exe scripts\index_photos.py --dir photos --no-prune
```

İlk indeksleme, fotoğraf sayısına ve modele göre saatler sürebilir. İşlem artımlıdır: tamamlanan fotoğraflar kaydedilir, yarıda kalan çalışma sonraki sefer kaldığı yerden devam eder.

## Zirve efekti

Algılayıcı, şarkının sessiz olmayan çerçevelerinden bir dB ortalaması tutar. Kısa vadeli RMS bu ortalamanın `level_db` üstüne çıkıp `confirm_s` boyunca sürerse zirve açılır. Ses ortalamaya `release_db` kadar yaklaşınca, zirve tepesinden `fall_db` kadar düşünce veya `max_peak_s` dolunca zirve kapanır. Efekt tam olarak bu aralıkta gösterilir; kapanışta `peak_end` mesajıyla söner.

Canlıda en fazla `max_peaks` zirve gösterilir. Kalan aralıklar `data/app.db` içindeki `track_analysis` tablosuna yazılır; sonraki çalımlarda en yüksek skorlu aralıklar seçilir. Şarkı başındaki giriş yükselmeleri `intro_guard_s` ile atlanır.

## Proje yapısı

```
Versekare/
├─ app/                  Python çekirdeği (motor, eşleştirici, ses, API)
├─ editor/               Fotoğraf yerleşim editörü
├─ scripts/              İndeksleme, önizleme ve tanılama araçları
├─ tests/                Birim testleri
├─ wallpaper/            Lively web duvar kağıdı
├─ photos/               Kullanıcı fotoğrafları (git dışında)
├─ lyrics/               Yerel .lrc dosyaları (git dışında)
├─ data/                 SQLite ve üretilen görseller (çalışma zamanında oluşur)
├─ config.yaml
├─ requirements.txt
├─ baslat.bat
├─ indexle.bat
└─ duzenle.bat
```

`photos/`, `lyrics/`, `data/` ve `logs/` klasörleri `.gitignore` içindedir. Bu depoda kişisel fotoğraf veya söz bulunmaz.

## Testler

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m compileall -q app scripts
node --check wallpaper\app.js
```

## Gizlilik

- Fotoğraflar, yerel sözler ve veritabanı yalnızca bilgisayarınızda kalır.
- `lyrics.allow_online` açıkken LRCLIB'e yalnızca parça adı, sanatçı, albüm ve süre gönderilir.
- Projede telemetri veya harici analiz servisi yoktur.
- İndeksleme ve eşleştirme tamamen yerel modellerle yapılır.

## Bilinen sınırlamalar

- Windows'a özgüdür: medya okuma SMTC, ses yakalama WASAPI loopback kullanır.
- LRCLIB'den yalnızca senkronsuz düz söz gelirse satır satır gösterim yapılmaz; yerel `.lrc` önerilir.
- Lively ve Ollama ayrı uygulamalardır; kendi kurulum ve lisanslarına tabidir.
- İlk fotoğraf indeksleme VLM nedeniyle yavaştır.

## Lisans

Özel mülk, ticari kullanıma kapalı lisans. Kaynak kodu kişisel, ticari olmayan amaçlarla inceleyebilir ve değiştirebilirsiniz; ticari kullanım, yeniden dağıtım ve yayımlama önceden yazılı izin gerektirir. Metnin tamamı ve bağlayıcı koşullar için [LICENSE](LICENSE) dosyasına bakın.

Telif hakkı (c) 2026 BERKASCEK. Üçüncü taraf bileşenler (Lively, Ollama, fastembed, LRCLIB vb.) kendi lisanslarını korur.

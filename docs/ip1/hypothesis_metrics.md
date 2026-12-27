# H1/H2/H3 ölçüm sözleşmeleri — g1.4.metrics.v1

Bu belge estimand tanımlar; gerçek hipotez testi veya performans üstünlüğü
sonucu içermez. [Offline yardımcılar](../../src/edge_middleware/evaluation/metrics.py)
trusted collector'ın normalize edilmiş kanıtını tüketir. Sentetik örnekler
SYNTHETIC_EXAMPLE etiketlidir; measured-only rapora alınmaz.

## H1 — Görev atama

Birincil `CR = |C|/|O|`. O, `[start_ms,end_ms)` içinde sunulan benzersiz
mantıksal task_id kümesidir. C, O'dan olup `accepted_ms<=end_ms` koşulunda
tek yetkili sonuç kabulüyle tamamlanan görevlerdir. Pencere başlatılmadan
önceki görevin kuyruğu minimum planda boş olmalıdır. Tekrar offer kayıtları
aynı task_id için çatışmayan tek geliş kaydına normalize edilir; çatışma
ölçüm hatasıdır. Cutoff'ta başlayan yeni görev O'ya girmez; tam cutoff'ta
commit edilen sonuç C'ye girer. Başarısız, atanamamış, iptal edilmiş veya
pencere sonunda çalışan görev O'da kalır. İptal, paydadan çıkarma gerekçesi
değildir. Task deadline ihlali ayrıca on-time metriğidir; ana CR'nin deney
cutoff'u sonradan task bazında değiştirilmez. O boşsa oran null/UNDEFINED;
0 veya 1 atanmaz, stratum tasarımı gözden geçirilir.

Kimlikler: task_id mantıksal; `(task_id,execution_id)` girişim anahtarı;
`event_id` collector tarafından kanonikleştirilen kabul olayıdır. Başlama,
SUCCEEDED, bayt doğrulaması ve yetkili result_accepted ayrı olaylardır.
Aynı kabul olayının tam tekrarı tekilleşir; aynı event_id farklı payload veya
aynı göreve iki farklı otorite kabulü helper tarafından reddedilir. Böyle
bir invariant ihlali task sayısını şişirmez; koşu integrity failure olarak
saklanır. Yerel motorun tek kabul noktası sınırı, global uzlaştırma uygulanmış
gibi yorumlanmaz. Kolektör hangi kabul/uzlaştırma noktasını izlediğini açıklar.
Kabul gecikmesi aynı kolektörün commit anından ölçülür; düğümler arası UTC
zaman farkı çıkarılmaz.

Örnek: 4 sunulan görevin biri retry ile kabul, biri doğrudan kabul, biri
başarısız ve biri atanmamışsa CR=2/4=0.50. İlk görevin üç girişimi tek görev
tamamlanmasıdır. Worker'ın SUCCEEDED raporu olup kabul yoksa C'ye eklenmez.

| İkincil metrik | Tanım / birim | Kaynak, başlangıç→bitiş ve aggregation | Edge case / sentetik örnek |
| --- | --- | --- | --- |
| Completion latency | accepted_ms − offered_ms, ms | Offer→yetkili commit, başarılar için run içi dağılım; başarısızlar ayrı oran | 10→70=60 ms; başarısız latency null |
| P50/P95/P99 latency | Sıralı başarılı latency'nin doğrusal ampirik quantile'ı, ms | Her run ayrı; rank=(n−1)p, komşular arası lineer interpolasyon | [10,30]: P50=20, P95=29, P99=29.8; boş küme null, n raporlanır |
| Makespan | max(accepted_ms) − start_ms, ms | Bütün kohort tamamlandıysa son kabul; eksikse right-censored=end−start, complete=false | Son kabul 80, start=0: 80; eksik 100 ms horizon censored |
| Throughput | |C| / window_seconds, task/s | Sabit measurement window, run düzeyinde | 2/0.1=20 task/s; sıfır pencere reddedilir |
| Reassignment latency | replacement_claim_commit − expiry_detection, ms | Claim/timeout collector eşleşmesi; run medyan/P95 | 30→35=5 ms; reassign yoksa null ve count=0 |
| Duplicate execution count | Σ_task max(0,n_started_attempts−1), adet | Pencerede başlayan girişimler; tamamlanmadan bağımsız | 3 girişim→2; retry de bu ek icra yüküne dahildir, overlap ayrı etiketlenir |
| Duplicate execution rate | Ek girişim / tüm started girişimler, oran | Run toplamı; failure retry ve eşzamanlı overlap alt kırılımları saklanır | 2/3; hiç start yoksa null |
| Accepted result count | |C|, adet | Tekilleştirilmiş authority commit | Aynı event üç kez gelirse 1 |
| Communication overhead | kontrol/retry/coordination/security wire bytes, byte | Gerçek paket/adapter byte counter, pencere delta; data bytes ayrı | 20 kontrol+80 data: overhead=20, toplam=100 |
| Message count | Yönlendirilmiş gönderim denemeleri, adet | Her link send bir olay; broadcast link başına, retry yeni deneme | 1 mesaj 3 link+1 retry=4; alım tekrarları ikinci kez send sayılmaz |
| Transferred bytes | Tüm link TX wire delta, byte | Pencere boyunca veri+kontrol; RX ile toplayıp çift sayma yok | 100 byte aynı payload iki hop=200 network byte |
| CPU consumption | Σ düğüm cgroup CPU usage delta, s | Başlangıç→cutoff, algoritma/çalışan ayrımı ikincil | 0.2+0.3=0.5 s; duvar süresi değildir |
| Peak memory | Düğüm başına peak ve toplam anlık kullanımın peak'i, byte | cgroup sayaçları+senkron örnekleme; sampling period saklanır | Farklı zamandaki node peak'leri toplanıp global peak denmez |
| Assignment decision latency | decision_end − trigger_ms, ms | Aynı yerel clock; acquisition beklemesi dahil toplam ve solver-only ayrı | Trigger 10, solver 12→15: toplam5, solver3 ms |

Başarılı görev latency'leri üzerinde sonuç seçimi yapılmaz. Latency'yi
başarı oranıyla birlikte raporla; sadece kolay tamamlanan alt kümenin daha
hızlı olması H1 desteği değildir. Execution overlap, CPU ve toplam byte
hesaplayacak gelecekteki adapter telemetry'si henüz mevcut değildir.

## H2 — Kısa bağlantıda girdi hazırlığı

Temas penceresi `[contact_start_ms,contact_end_ms]`; başlangıç cohort'u,
önceden bağlanmış gerekli girdilerinden en az biri yerelde eksik olan görevlerdir.
`IRR = contact_end'den geç olmadan tüm eksik blokları doğrulanan başlangıç
cohort'u / başlangıç cohort'u`. Başlangıçta hazır görevler pay ve paydaya girmez.
Temasta yeni gelen görevler ayrı secondary cohort olarak saklanır. Üretici
sonucu/input binding'i hiç sabitlenemeyen görevler varsa minimum H2 koşulunun
başlangıç hazırlığı başarısız sayılır; zor görevi sessizce çıkarıp denominator
küçültülmez. Bu koşulun dışı ayrı, önceden ilan edilmiş bir stratum gerektirir.

Her karşılaştırıcı aynı binding, content manifest/layout, chunk boyutu, eksik
blok listesi ve ilk node cache snapshot'ından başlar. Hash biçimi kontrolü
bayt doğrulaması değildir. G-1.2 ContentManifest/verify_content ile doğrulanan
blok için trusted collector `hash_valid=true` üretir. Kısmi veya bozuk içerik
hazırlık sağlamaz. Sıfır boyutlu blok kaydı geçersizdir.

Temas başında her görevin hedefi `task_targets[task_id]` ile sabitlenir.
Blok olayındaki `node_id` alıcı cihazı gösterir. Hazırlık ve faydalı baytlar
`(node_id, block_hash)` başına hesaplanır. Farklı cihazlardaki iki görev aynı
bloğu bekliyorsa yalnız ilk cihaza teslimat oranı 1/2 yapar. Tüm girdileri
hazır olan görev, öncül sonucu kabul edilene kadar çalıştırılamaz.
Transfer devam ederken cutoff'ta partial snapshot alınır;
sonradan biten paket pencere öncesi tamamlanmış gibi sayılmaz.

Örnek olarak aynı cihazda A ve B görevleri aynı 10 byte bloğu bekliyor.
Blok tam doğrulanırsa IRR=2/2=1 ve useful=10 byte. Tekrar aktarımı useful'i
20 yapmaz. Yalnız 5 byte gelirse IRR=0, partial ilerleme ayrı raporlanır.
Boş başlangıç cohort'u null/UNDEFINED'dır.

| İkincil metrik | Tanım / birim | Kaynak, pencere ve aggregation | Edge case / örnek |
| --- | --- | --- | --- |
| Useful bytes | Başlangıç eksiklerini karşılayan doğrulanmış blok baytları | Temas bitimine kadar alıcı ve blok hash'i başına ilk tam doğrulama | 10 bayt aynı alıcıda iki görev için 10, iki ayrı alıcıya teslimde 20 |
| Redundant/unusable bytes | Payload byte − useful byte, byte | Retry, bozuk, kısmi veya cohort dışı payload ayrı alt etiketlerle | 10 ilk+10 retry→10 redundant; wire header ayrıca |
| Sync completion time | Bütün başlangıç eksikleri hazır anı − contact start, ms | Contact kolektörü; tüm cohort hazır değilse right-censored | start0,end100,sonready70→70; eksikse100,censored |
| Newly runnable tasks | Yeni input-ready AND accepted-dependencies görev sayısı, adet | Girdi ve yetkili dependency snapshot birleşimi | İki ready görevden biri predecessor bekliyorsa runnable1 |
| Ready tasks / transferred MiB | Newly input-ready / (contact payload byte / 2^20) | Her run; wire/payload kapsamı açık | 2 görev/1MiB=2; sıfır byte varsa null |
| Partial transfer ratio | Eksik kümenin henüz tam doğrulanmamış kısmi alınan byte / başlangıç eksik byte | Cutoff partial snapshot, hash/manifest boyutlarına göre tekil | 5/10=0.5; başlangıç eksik byte0→null |
| Contact utilization | Veri/kontrol ile dolu link süresi / kullanılabilir contact süresi, oran | tc/link adapter zaman örnekleri; çakışan intervaller union | 6s/10s=0.6; sıfır contact reddedilir |

H2 policy ayrıntıları: Fixed Priority görev önceliği, ardından content_hash;
Adaptive Priority marjinal runnable görev kazanımı, ardından öncelik/hash;
Deadline-based tanımlı en erken deadline (bilinmeyen en sonda), hash tie;
Utility per Byte marjinal tamamlanabilir görev faydası/eksik byte, pozitif
boyut ve ortak snapshot gerektirir. Bütün policy'ler block sınırında yeniden
karar verir; hash doğrulamasını veya kritik yetki trafiğini erteleme hakkı yoktur.

## H3 — Güvenli yeniden bağlantı

`T_secure = secure_data_ms − request_ms`. İstek yerel bağlantı başlatma
çağrısından önce; bitiş transport/key kurulması, gerekli karşı taraf kimliği,
sertifika politikası ve güncel iptal kontrolü tamamlanıp güvenli uygulama
payload'ının gönderilebilir olduğu noktadır. Tek collector clock ve ms
birimi kullanılır. Negatif süre, ters sıralama ve cutoff sonrası success
reddedilir. Başarısız/timeout bağlantı latency'si null; başarı oranının
paydasından çıkarılmaz. İki kolun da başarılı olduğu eşlerde
`ΔT = T_full − T_resumption`; pozitif fark resumption lehinedir.
Örnek full120/resumed80→Δ40 ms; full120/resumed160→−40 ms.

İki kolda da aynı, boş olmayan `pair_id` (deneme çifti) ve `peer_id` (karşı
uç) kullanılır. Olayın `mode` alanı manifestteki `handshake_mode` ile aynı
olmalıdır. Yalnız `resumption` girişimi `fallback_full` ile sonuçlanabilir.

CRL güncelliği doğrulanamıyorsa oturum sürdürme ve yeniden katılım bekletilir.
Güncel imzalı CRL elde edildiğinde kimlik ve iptal durumu yeniden doğrulanır,
iptal edilmiş kimlik reddedilir. Geçerli kimlikle yeniden katılım için tam
el sıkışma (full handshake) uygulanır. Bu sonuç başarılı oturum sürdürme
olarak sayılmaz.

İlk PQC ölçümleri güçlü Linux edge düğümlerinde yapılır. ESP32-C6 ayrıca
korunan gateway bağlantısıyla katılır. Doğrudan ESP32-C6 üzerinde PQC
ikincil fizibilite deneyidir. [Donanım rolleri](hardware_requirements.md)
uyarınca gateway ve MCU ölçümleri ayrı raporlanır.

Profil içi karşılaştırmada kimlik doğrulama seviyesi, revocation snapshot ve
geçerlilik politikası, cipher/authentication parametreleri, ticket yaşamı,
peer kimliği, kaynak, ağ izi ve contact bütçesi aynıdır. Resumption için
geçerli ticket ve session ön koşulu teyit edilir; forced-full kolu aynı
hazırlanmış ortamda ticket kullanımını zorla kapatır. Soğuk/sıcak başlangıç
ayrı stratum'dur. Sertifikayı her resumption'da yeniden iletmek zorunlu bir
ölçüm varsayımı yapılmaz; projenin kimlik/iptal politikası hangi kontrolde
sağlanıyorsa milestone'dan önce aynı güvenceyle tamamlanır.

[RFC 8446](https://www.rfc-editor.org/rfc/rfc8446.html) resumption/PSK ile
0-RTT'yi ayırır. Bu protokolde early_data=false; replay hassas 0-RTT karşılaştırmaya
katılmaz. Resumption reddedilip full handshake'e düşülürse fallback_full
ayrı outcome'dur; gerçek maliyet ve başarısı raporlanır, başarılı resumption
çifti gibi ΔT'ye karıştırılmaz. H3'te sadece complete çift latency farkı
seçim yanlılığı doğurabileceğinden başarısız/fallback oranları birlikte sunulur;
hata başına sıfır latency atanmaz.

Classical/Hybrid/PQC-only her biri ayrı profil ve applicability kapısıdır.
ML-KEM ortak sır, ML-DSA imza standardıdır; isimlerin birlikte yazılması
çalışan bir TLS kombinasyonu sağlamaz. Library/provider, negotiated group,
imza/sertifika zinciri, MCU bellek sınırı ve resumption desteği gerçek cihazda
teyit edilene kadar ilgili hücre SUPPORT_PENDING; çalışma sonucu yoktur.

| İkincil metrik | Tanım / birim | Olay/veri kaynağı ve aggregation | Edge case / örnek |
| --- | --- | --- | --- |
| Handshake bytes | Handshake request→secure milestone arası TX byte | İki yönde link toplamı bir kez, retry dahil | 600+400=1000 byte; failed cutoff'a kadar ayrıca |
| CPU time | Endpoint CPU sayaç farkı, s | Request→milestone/timeout; run ve profil bazında | 0.01+0.02=0.03 s |
| Peak memory | Endpoint peak, byte | Request→son outcome, allocator/cgroup kapsamı açık | MCU heap ve Linux RSS ayrı seriler; toplanıp eşdeğer denmez |
| Reconnection success rate | Güvenli milestone'a ulaşan istek / başlatılan istek | Profil ve mode bazında, fallback ayrı alt sınıf | 8 success/10=0.8; istek yoksa null |
| Remaining contact duration | max(0,contact_end−secure_data_ms), ms | Aynı contact clock; failure için usable=0, latency null | End1000,secure120→880 ms |
| Secure payload bytes | Milestone→contact end arası doğrulanmış uygulama byte | Şifreli wire overhead ayrı; failed=0 | 700 payload/1000 wire: payload700 |

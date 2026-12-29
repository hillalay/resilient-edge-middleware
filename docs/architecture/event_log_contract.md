# G-3.1/2 — Olay günlüğü sözleşmesi

Olay günlüğü, `AuthorityEvent` kayıtlarını silmeden ve değiştirmeden biriktirir.
Cihazlar bağlantı kurduklarında ellerindekileri karşılaştırır ve yalnız eksikleri
gönderir. `AuthorityEvent` modeli değişmez, numara ve özet `LogEntry` içinde taşınır.
[Yetki olayları](authority_event_contract.md) · [Kayıt özeti](json_schema_contract.md#kanonik-biçim-ve-kayıt-özeti) ·
[Model](../../src/edge_middleware/models/log_entry.py) · [Arayüz ve bellekteki sürüm](../../src/edge_middleware/sync/event_log.py) ·
[SQLite sürümü](../../src/edge_middleware/sync/sqlite_event_log.py)

## Kayıt

| `LogEntry` alanı | Anlamı ve doğrulama |
| --- | --- |
| `issuer_node_id` | Olayı üreten ve numarayı veren cihaz. `event.issuer_node_id` ile aynı olmalıdır. |
| `log_id` | Log ilk oluşturulduğunda üretilen rastgele kimlik. |
| `sequence` | Bu log içindeki konum. `1` ile `2^53 − 1` arasındadır. |
| `record_digest` | Olayın özeti. İçerikle uyuşmazsa kurucu `ValueError` üretir. |
| `event` | `AuthorityEvent`. |

`log_id` ile `source_incarnation_id` farklıdır. `source_incarnation_id` her süreç
açılışında değişir. `log_id` normal yeniden başlamada aynı kalır, yalnız log
kaybolduğunda veya eski bir yedekten döndüğünde değişir.

**Özet göndereni doğrulamaz.** Uyuşan özet yalnız içeriğin bozulmadığını gösterir.
Herkes geçerli bir özet hesaplayabilir. Göndereni doğrulamak imza gerektirir.

## Kararlar ve nedenleri

| Karar | Neden |
| --- | --- |
| Her cihaz yalnız kendi olaylarını numaralar, ortak sıra yoktur. | Bağlantısız cihazlar ortak bir numara üzerinde anlaşamaz. |
| Fiziksel saat sıralamada kullanılmaz. | Cihaz saatleri kayabilir ve geri alınabilir. |
| Log kaybolunca `log_id` değişir. | Yeni log `1`'den başlar. Eski kimlik kalsaydı aynı konumda iki farklı kayıt olurdu. |
| Eldekiler kesintisiz kısım ve ek aralıklar olarak bildirilir. | Yalnız en büyük numara bildirilseydi aradaki eksikler görünmezdi. |
| Çakışan kayıt eldekinin üzerine yazılmaz. | Hangisinin doğru olduğu numaradan, saatten veya geliş sırasından anlaşılamaz. |

`1,2,3,5,6,7,9` için `LogCoverage`, `contiguous_through=3` ve
`extra_ranges=((5, 7), (9, 9))` olur. Aralıkların uçları dahildir ve aralarında en az
bir eksik konum bulunur. İlk ek aralık en erken `contiguous_through + 2`
konumundan başlar. `contiguous_through=3` ile `(4, 6)` reddedilir, doğru yazım
`contiguous_through=6` değeridir. Böylece aynı kapsamın tek bir yazımı vardır.

## Karşıdan gelen kayıt

| Durum | Sonuç |
| --- | --- |
| Aynı konum, aynı özet | `DUPLICATE` |
| Aynı konum, farklı özet | `CONFLICT` |
| Aynı `(issuer_node_id, event_id)`, farklı özet | `CONFLICT`, farklı `log_id` altında olsa da |
| Aynı log içinde aynı olay, farklı numara | `CONFLICT` |
| Cihazın kendi güncel log'unda bilmediği bir kayıt | `CONFLICT`. Bu log'a yalnız cihazın kendisi yazar. |
| Aynı olay ve özet, farklı `log_id` | `STORED`. Cihazın log'u kaybolmuş olabilir. |
| Cihazın teyitsiz tuttuğu konum | `STORED`. [Yedekten dönüş](#eski-yedekten-dönüş) bölümüne bakın. |
| Diğer yeni kayıtlar | `STORED`, önünde boşluk olsa da |

Çakışan kayıt karantinada tutulur ve listelenebilir. Eldeki kayıt sayılmaz, bu
nedenle summary'de görünmez ve başka cihazlara gönderilmez. Özeti içeriğiyle
uyuşmayan veri `LogEntry` oluşturamaz ve karantinaya ulaşmaz.

Cihaz kendi olayını yeniden eklerse aynı log içinde yeni numara verilmez. Olay
yalnız kaybolan eski bir log altında biliniyorsa yeni log'da yeni numara alır,
çünkü eski kayıt hiç kapanmayacak bir boşluğun arkasında kalmış olabilir.

## Uygulanabilir kayıtlar ve sıra

`applicable_entries()` her log'un yalnız ilk boşluktan önceki kısmını döner.
Boşluktan sonraki kayıt saklanır ve başka cihazlara gönderilebilir, ama boşluk
kapanana kadar burada görünmez. Uygulanabilir olmak olayın yetkili olduğunu
göstermez.

**Sıra garantisi yalnız aynı log içindedir.** Farklı cihazların log'ları arasında
sıra yoktur ve dönen listedeki göreli yerlerinin anlamı yoktur. Farklı cihazların
bağlı olayları `predecessor_claim`, `predecessor_authorization` ve
`predecessor_lease_id` referanslarıyla ilişkilendirilir. Bu iş tüketicinindir.
Önceki kayıt henüz gelmemişse ne yapılacağına da tüketici karar verir.

Aynı olay iki `log_id` altında bulunuyorsa listede iki kez görünür. Tüketici
`(issuer_node_id, event_id)` ile tekilleştirir.

## Önce diske yaz, sonra gönder

Cihaz bir kaydı göndermeden veya summary'sinde bildirmeden önce kalıcı olarak
diske yazmalıdır. Önce gönderip sonra çöken cihaz o numarayı unutur ve başka bir
olaya verir. Karşı tarafta aynı konumda iki farklı kayıt oluşur. Kalıcı sürümde
`append` ve `receive` yalnız yazma tamamlandıktan sonra döner.

`InMemoryEventLog` kalıcı değildir ve bu kuralı karşılamaz. Süreç kapanınca bütün
kayıtlar kaybolur. Bu nedenle her örnek yeni bir `log_id` ile başlar.

## SQLite sürümü

`SqliteEventLog(path, node_id)` Python'un `sqlite3` modülünü kullanır, ek bağımlılık
yoktur. Yeniden açılışta `log_id`, kayıtlar, teyitsiz kayıtlar ve karantina korunur,
numara diskteki son konumdan devam eder.

| Karar | Neden |
| --- | --- |
| `journal_mode=DELETE`, `synchronous=EXTRA` | Bu journal modunda `FULL`, elektrik kesilince son yazmanın geri alınmasına izin verebilir. `EXTRA` journal silindikten sonra klasörü de diske yazdırır. |
| WAL kullanılmaz | WAL daha hızlıdır, ama son kayıtlar ayrı bir `-wal` dosyasında durur. Yalnız ana dosyayı kopyalayan yedek bu kayıtları kaçırır. |
| Her değişiklik tek transaction'dır | Süreç yarıda ölürse eski durum kalır, yarım kayıt oluşmaz. |
| Konum birincil anahtardır | Kodda hata olsa da veritabanı aynı konuma ikinci kaydı kabul etmez. |
| Açılışta bütün kayıtlar yeniden doğrulanır | Bozuk kayıt `CorruptEventLogError` üretir, sessizce atlanmaz. Sonraki okumalar da doğrulanır. |
| Dosya cihazın `node_id` değerini taşır | Başka cihazın dosyası `ValueError` ile reddedilir. |

`append` ve `receive` döndüğünde kayıt elektrik kesintisine karşı da kalıcıdır. Bu
garanti diskin yazma isteğine uymasına bağlıdır. Bazı USB bellekler ve hafıza kartları
yazmadan "yazdım" der. Testler süreç ölümünü sınar, gerçek elektrik kesintisini sınamaz.

Geliştirme bilgisayarında (Windows, SQLite 3.45) ölçülen süreler:

| Kayıt sayısı | Açılış ve doğrulama (5 açılışın ortancası) | Dosya |
| --- | --- | --- |
| 1.000 | 0,035 sn | 0,6 MB |
| 10.000 | 0,47 sn | 5,7 MB |

Tek kayıt eklemek 3,3–5,5 ms sürer ve kayıt sayısıyla belirgin biçimde büyümez. Edge cihazlarda
ve hafıza kartında ölçüm yapılmadı.

## Eski yedekten dönüş

Yedekten dönen cihaz son kararlarını unutur ve eski `log_id` ile aynı numaraları
yeniden verebilir. Bu nedenle yeni bir log başlatılır. İki yol vardır:

1. **Yedeği geri yükleyen kişi** cihaz çalışmadan önce şu komutu verir:
   `python -m edge_middleware.sync.sqlite_event_log new-log DOSYA --node-id CİHAZ`.
   Tercih edilen yol budur.
2. **Cihaz kendisi fark eder.** Komut unutulduysa `recover_if_rolled_back(peer_summary)`
   karşı cihazın bu log'da daha ileri bir konum bildirdiğini görür ve aynı işlemi
   yapar. Her eşitlemede `missing_for` öncesinde çağrılır. Çağrılmazsa `missing_for`
   `ValueError` üretir. Aynı summary ile ikinci çağrı yeni log açmaz.

Yedek yalnız log kapalıyken kopyalanır. Yazma sırasında alınan kopya bozuk olabilir.

Yeni log başlarken cihazın güncel log'undaki kendi kayıtları aynı konumlarla yeni
`log_id` altına geçer. Eski log'daki kopyaları **teyitsiz** olur, çünkü cihaz bunlardan
hangilerinin dönüşten sonra yanlış numarayla yazıldığını bilemez. Teyitsiz kayıt:

- summary'de görünmez, uygulanmaz ve gönderilmez,
- karşıdan aynısı gelirse normal kayda dönüşür,
- karşıdan farklısı gelirse gelen kayıt saklanır, cihazın kendi kaydı karantinaya
  gider. Çakışan kaydın eldekinin yerini aldığı tek durum budur.

Bütün işlem tek transaction'dır. Süreç ortasında ölürse ya eski ya yeni durum kalır.

Örnek: A, 7 kayıtla yedeklenir, 10'a ulaşır ve hepsini B'ye gönderir. Yedekten dönen
A yeni bir karar yazar.

| | Komut verildi | B'nin summary'sinden fark edildi |
| --- | --- | --- |
| Yeni kararın yeri | Yeni log, 8 | Önce eski log 8, sonra yeni log 8 |
| B yeni kararı alır mı? | Evet | Evet, yeni log üzerinden |
| A eski 8, 9, 10'u geri alır mı? | Evet | Evet |
| Eski log'un 8. konumu | Çakışma yok | B'nin kaydı kalır, A'nın yanlış numaralı kaydı A'da karantinaya gider |

## Bilinen sınırlar ve açık konular

- **Yedekten dönüş her zaman fark edilmez.** Cihaz kimseyle konuşmadan eski en
  yüksek numaraya ulaşır veya onu geçerse summary'ler geri dönüşü göstermez. İki
  cihaz aynı konumlarda farklı kayıt tutar ve bunu bilmez. Koruma, komutun
  verilmesidir.
- **Yanlış numaralı kayıt yayılabilir.** Cihaz geri dönüşü fark etmeden önce bu kaydı
  üçüncü bir cihaza gönderdiyse o cihaz eski log'da farklı kayıt tutmaya devam eder.
- **Aynı işin iki sahibi olabilir.** Yedekten dönen cihaz unuttuğu kararları
  öğrenmeden yeni karar verirse, örneğin devrettiği bir işi yeniden sahiplenirse, iki
  karar da geçerli kayıt olarak yayılır. Log bunu engellemez. Bu, sahiplik
  kurallarının işidir.
- **Teyitsiz kayıt kalıcı boşluk bırakabilir.** Bir eski log kaydı yalnız yedekten
  dönen cihazda varsa kimse onu teyit edemez ve cihaz onu göndermez. Örneğin B eski
  log'dan yalnız `1, 2, 3, 8` kayıtlarını aldıysa `4–7` hiçbir cihazda tamamlanmaz.
  `1–7` olayları yeni log ile yine ulaşır. `8` ise bütün cihazlarda saklanır ama
  hiçbirinde uygulanabilir olmaz. **Karar:** Bunun için şimdi kural eklenmez, çözüm
  snapshot adımında kararlaştırılacak.
- **Geri dönüş bilgisi doğrulanmaz.** Yanlış summary gönderen bir cihaz gereksiz yeni
  log açtırabilir.
- **Unutulan `event_id` yeniden kullanılırsa** ve içeriği farklıysa eski kayıt geri
  alınırken çakışır ve eski log o konumda durur. `event_id` rastgele üretilmelidir.
- **Bozulma denetimi sınırlıdır.** Kayıt özeti `log_id` ve `sequence` alanlarını
  kapsamaz. Başka cihazların log'larında bu alanların geçerli başka bir değere
  dönüşmesi fark edilmez.
- **Her kayıt ayrı yazılır.** Çok sayıda kaydın ilk eşitlemesi yavaş diskte uzun
  sürebilir.
- **Çakışmada cihazlar ayrışabilir.** İlk gelen kayıt kaldığı için iki cihaz aynı
  konumda farklı kayıt tutabilir. Geliş sırasından bağımsızlık yalnız çakışma
  olmadığında geçerlidir. Summary özet taşımadığından bu fark orada görünmez.
- **Karantina bir log'u durdurabilir.** Karantinadaki kaydın konumu boş kalırsa
  o log'un devamı uygulanamaz ve kayıt her eşitlemede yeniden gönderilir. Diğer
  log'lar etkilenmez. Çözüm yolu tanımlı değildir.
- **Kalıcı boşluk.** Kaybolan log'un eksik kaydı hiçbir cihazda yoksa sonraki
  kayıtlar hep bekler.
- **Karantinanın üst sınırı yoktur.** Gönderen doğrulanmadığı için hatalı veya kötü
  niyetli bir cihaz depolamayı doldurabilir.

## Kapsam dışı

Ağ aktarımı, mesaj zarfı, JSON şeması, imza, snapshot ve eski
kayıtların silinmesi, sahiplik ve yetki kuralları.

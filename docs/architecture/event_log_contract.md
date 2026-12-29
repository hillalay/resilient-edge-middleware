# G-3.1/2 — Olay günlüğü sözleşmesi

Olay günlüğü, `AuthorityEvent` kayıtlarını silmeden ve değiştirmeden biriktirir.
Cihazlar bağlantı kurduklarında ellerindekileri karşılaştırır ve yalnız eksikleri
gönderir. `AuthorityEvent` modeli değişmez, numara ve özet `LogEntry` içinde taşınır.
[Yetki olayları](authority_event_contract.md) · [Kayıt özeti](json_schema_contract.md#kanonik-biçim-ve-kayıt-özeti) ·
[Model](../../src/edge_middleware/models/log_entry.py) · [Arayüz](../../src/edge_middleware/sync/event_log.py)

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
kaybolduğunda değişir.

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

## Bilinen sınırlar ve açık konular

- **Eski yedekten dönen disk.** Disk eski bir yedekten dönerse cihaz eski `log_id`
  ile aynı numaraları yeniden verebilir. SQLite adımında ele alınacak.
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

SQLite sürümü, ağ aktarımı, mesaj zarfı, JSON şeması, imza, snapshot ve eski
kayıtların silinmesi, sahiplik ve yetki kuralları.

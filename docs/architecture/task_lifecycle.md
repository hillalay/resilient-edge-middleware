# G-1.2 / Phase 1 — Görev yaşam döngüsü sözleşmesi

Bu aşama yalnızca görev durumlarını ve yapısal geçiş uygunluğunu tanımlar.
Çalışan bir dağıtık görev yönetim sistemi veya yürütme motoru değildir.

## Durumlar ve geçişler

`TaskStatus`, Python 3.12 ile uyumlu standart `StrEnum` kullanır. Serileştirilmiş
değerler sırasıyla `created`, `assigned`, `running`, `completed`, `cancelled`'dır.
`COMPLETED` ve `CANCELLED` terminaldir. Ek yaşam döngüsü durumu yoktur.

| Başlangıç / Hedef | CREATED | ASSIGNED | RUNNING | COMPLETED | CANCELLED |
| --- | --- | --- | --- | --- | --- |
| CREATED | — | NORMAL | — | — | CANCEL |
| ASSIGNED | — | REASSIGN | NORMAL | — | CANCEL |
| RUNNING | — | REASSIGN | — | NORMAL | CANCEL |
| COMPLETED | — | — | — | — | — |
| CANCELLED | — | — | — | — | — |

`—`, tüm niyetlerde reddedilen geçiştir. Diğer hücreler yalnızca belirtilen
niyetle yapısal olarak uygundur. `TransitionIntent` değerleri görev durumu değil,
istenen işlemi tanımlayan ayrı bir sözleşmedir:

- `NORMAL`: varsayılan normal ilerleme.
- `CANCEL`: açık iptal isteği; yalnızca terminal olmayan durumlardan `CANCELLED`'a.
- `REASSIGN`: açık yeniden atama isteği; yalnızca `ASSIGNED` veya `RUNNING`'den `ASSIGNED`'a.

Aynı durumun tekrar bildirilmesi yeni geçiş değildir. Tek istisna olan
`ASSIGNED → ASSIGNED`, sıradan bildirim olarak reddedilir; yalnızca açık
`REASSIGN` niyetiyle aday yeniden atama olarak değerlendirilir. Terminal
durumların tekrar bildirimi de yeni geçiş sayılmaz. Tekrar bildirimlerini
karşılama ve idempotency politikası bu aşamada uygulanmaz.

## Saf doğrulama ve yetkilendirme sınırı

```python
from edge_middleware.models.task_lifecycle import (
    TaskStatus,
    TransitionIntent,
    is_valid_transition,
)

assert is_valid_transition(TaskStatus.CREATED, TaskStatus.ASSIGNED)
assert not is_valid_transition(TaskStatus.ASSIGNED, TaskStatus.ASSIGNED)
assert is_valid_transition(
    TaskStatus.ASSIGNED,
    TaskStatus.ASSIGNED,
    intent=TransitionIntent.REASSIGN,
)
```

`is_valid_transition(current, target, *, intent=TransitionIntent.NORMAL) -> bool`
yalnızca enum üyelerini kabul eder; başka tipler için `False` döndürür.
Serileştirilmiş girdilerin enum'a dönüştürülmesi çağıranın sorumluluğudur.
Fonksiyon sabit ve değiştirilemez bir geçiş kümesine bakar; girdilerini,
görev durumunu veya sahibini değiştirmez. Saat okumaz, ağ veya veri tabanı
kullanmaz ve görev çalıştırmaz. Aynı girdiler her zaman aynı sonucu verir.

`True`, yalnızca yapısal uygunluk demektir. İşlemin güvenli biçimde
yetkilendirildiğini, quorum/lease/fencing kontrolü yapıldığını, girdilerin
hazır olduğunu veya bir sonucun yetkili kabul edildiğini göstermez. Açık niyet
de tek başına izin sağlamaz. Sahiplik, yetkilendirme ve güvenli uygulama sonraki
koordinasyon katmanlarının ayrı sorumluluklarıdır.

## Dağıtık sistem kuralları

- Bağlantının kesilmesi doğrudan görev durumunu değiştirmez.
- Görev durumu, düğüm bağlantı durumu, görev sahipliği ve yürütme girişimi farklı
  kavramlardır. Bir görevin farklı yürütme girişimleri olabilir; bu sözleşme
  girişim veya sahiplik kaydı tutmaz.
- Bir görevin atanmış olması, gerekli girdilerin hazır olduğu anlamına gelmez.
- Bir görevin tamamlandığının bildirilmesi, sonucun yetkili olarak kabul edildiği
  anlamına gelmez. Yapısal `RUNNING → COMPLETED` uygunluğu sonuç onayı değildir.
- Rutin görevlerde ağ bölünmesi sırasında mükerrer yürütme mümkündür. Bu sözleşme
  tam bir kez yürütme garantisi vermez.
- Kritik görevlerde geçerli quorum onayı ve fencing olmadan yeni sahiplik
  verilmez. Bu kural ilk atama ve yeniden atama için de geçerlidir; bu modül
  sahiplik vermez ve bu kontrolleri uygulamaz.
- Manuel onay quorum yerine geçmez.
- Kritik iptal yalnızca bir durum değişikliğiyle gerçekleştirilemez. Güvenli
  durdurma ve yetki kontrolleri sonraki aşamalarda tasarlanmalıdır; `CANCEL`
  niyeti yürütmenin durduğunu kanıtlamaz.

## Sonraki aşamalarla entegrasyon

- Zamanlayıcı, aday geçişin yapısını bu fonksiyonla kontrol edebilir. Atama
  kararı için bağlantı, kaynak ve girdi erişilebilirliğini ayrıca değerlendirmelidir.
- Koordinasyon katmanı sahiplik değişimini, kritik görev quorum onayını,
  lease ve fencing kontrollerini ayrıca tasarlamalıdır. Yapısal uygunluk ile
  durumun uygulanması arasında oluşabilecek eşzamanlı değişimler de burada
  ele alınmalıdır; bu fonksiyon atomik güncelleme sağlamaz.
- Yürütme katmanı yürütme girişimlerini, girdi hazırlığını ve güvenli durdurmayı
  ayrı tutmalıdır. Sonuç kabul katmanı, tamamlanma bildirimini kabul etmeden
  önce sahiplik ve yürütme girişiminin yetkisini doğrulamalıdır.
- Senkronizasyon katmanı tekrar bildirimlerini ve mükerrer sonuçları ele alan
  idempotency/uzlaştırma politikasını ayrıca tanımlamalıdır.

REST API/FastAPI, atama algoritması, yürütme motoru, CRDT, quorum, lease yönetimi,
fencing token üretimi, idempotency motoru, PQC, veri tabanı ve gerçek ağ
haberleşmesi bu aşamada uygulanmamıştır.

## G-2.1 rutin görev sözleşmesi

### Atama ve yürütme

`assign_initial`, çağıranın uygunluğunu ve erişilebilirliğini doğruladığı
`LocalBid` tekliflerini görev kimliğine göre süzer. Geçici koordinatörün önerdiği
işçi uygun teklifler arasındaysa seçilir. Aksi halde işçi kimliğine göre büyük
ve küçük harfe duyarlı sözlüksel sıralamadaki ilk aday seçilir. Teklif sırası
ve tekrarları seçimi etkilemez. Aday yoksa görev `CREATED` kalır. İlk atama
`CREATED → ASSIGNED` geçişini ve bir `RoutineOwnershipClaim` kaydını oluşturur.
Atama tekrarı, eski bir `CREATED` bilgisiyle de mevcut claim'i döndürür.

Motor güncel claim'i ve gerçekten başlamış eski girişimlerin claim'lerini ayrı
tutar. `start_execution`, süresi dolmamış güncel claim için bir
`execution_id` oluşturur. Claim geçerli kaldığı ve girdi bağları eşleştiği
sürece başlatma tekrarı mevcut kimliği döndürür.
Zaman aşımı yerel monoton saatle değerlendirilir. Zamanında gelen heartbeat
güncel girişimin süresini uzatır. `reassign_expired`, `RESTART` politikasında
süre dolduğunda ve başka bir uygun işçi varsa yeniden atar. Yeni claim'in
`predecessor_claim` alanı bir önceki claim'i gösterir. Başlamamış claim'lerin
tam kayıtları geçmişe alınmaz.

### Girdi bağları

`bind_input`, G-1.2 `validate_input_binding` ile her mantıksal girdi için
tek bir bağı sabitler. Üreticiye bağlı girdi için aynı motorun kabul ettiği
üretici olayı ve manifesti gerekir. Başlatma ve sonuç gönderimi bütün
bildirilen bağların sabitlenmiş bağlarla eşleşmesini gerektirir. Çalışanın
gerçekte hangi girdi baytlarını okuduğunu doğrulamak yürütme katmanına aittir.

### Koşullu ve atomik sonuç kabulü

`accept_result` yalnızca bilinen ve başlamış bir rutin girişimin `SUCCEEDED`
bildirimini işler. Gönderici, işçi, görev, girişim ve sahiplik referansları
eşleşmelidir. Süre dolduğunda veya görev yeniden atandığında eski girişim
sonuç gönderebilir. Bir ağ kesintisinde iki işçi aynı görevi yürütebilir ve
kabul noktasında ilk geçerli sonuç kazanır.

Yapısal kontroller kilit altında yapılır. `verify_content`, adayın her farklı
çıktı hash'i için verilen `ContentManifest` ve sıralı chunk baytlarını kilit
dışında doğrular. Eksik veya geçersiz kanıt ilk kabulü engeller. Kilit yeniden
alındığında iptal, mevcut kabul ve ilk kabul için yapısal geçiş uygunluğu
değerlendirilir. Motor, `ResultAcceptance` taşıyan `result_accepted` olayını,
kazanan manifesti ve `COMPLETED` durumunu aynı işlemde kaydeder. Eski girişim
kazanır ve yeni claim henüz başlamamışsa, bilinen eski yürütmeye dayanarak
`ASSIGNED → RUNNING → COMPLETED` aynı atomik sınırda uygulanır.

### Manifest anahtarı, parmak izi ve yanıt

Manifest anahtarı `(task_id, output_manifest_id)` çiftidir. Karşılaştırma
parmak izi `execution_id` ve sıralamadan bağımsız
`output_id → content_hash` eşleşmelerinden oluşur. Chunk sırası, bayt
doğrulamasında ilgili `ContentManifest` sözleşmesine tabidir.

| Gönderim | `outcome` |
| --- | --- |
| Kazanan yok ve aday ilk kabul koşullarını sağlıyor | `accepted` |
| Kayıtlı anahtar ve aynı parmak izi, kazananın kendi tekrarı dahil | `duplicate` |
| Kayıtlı anahtar ve farklı girişim kimliği veya çıktı eşleşmeleri | `conflict` |
| Kazanan var ve yapısal kontrolleri geçen aday farklı bir anahtar taşıyor | `duplicate` |
| Yapısal kontrol, görev durumu veya ilk kabul için gerekli bayt kanıtı başarısız | `rejected` |

İlk kabulün anahtarı kazananla birlikte kaydedilir. Kazanan oluştuğunda yapısal
kontrolleri geçen farklı anahtarın ilk `duplicate` yanıtı, adayın bayt kanıtı
eksik veya geçersiz olsa da parmak izini kaydeder. Çakışma mevcut izi değiştirmez.
İlk kabulden önce reddedilen aday bir anahtarı ayırmaz.

`accepted_status` değeri `accepted` ise `event` ve `manifest` saklanan kazananı
gösterir. Aday yapısal kontrolden geçmeden reddedilirse bu alanlar boş kalır.
`outcome` mevcut gönderimi, `candidate_verification` onun bayt kanıtını gösterir.
`duplicate` ve `conflict` kazanan olayı ve orijinal manifesti değiştirmez.

| `candidate_verification` | Anlamı |
| --- | --- |
| `not_checked` | Aday bayt kontrolünden önce reddedildi. |
| `not_required` | Yapısal olarak geçerli paket veri çıktısı içermiyor. |
| `missing` | En az bir çıktı için bayt kanıtı eksik. |
| `invalid` | Kanıtın biçimi, manifesti veya baytları geçersiz. |
| `verified` | Adayın bütün farklı çıktı içerikleri bayt düzeyinde doğrulandı. |

### İptal ve kaybeden girişimler

`cancel_task` atanmamış bir rutin görevi de iptal edebilir. Bağdaştırıcı,
yetkili yerel komutu veya doğrulanmış iptal kararını bu işleme yönlendirir.
`assign_initial` üzerinden gelen `CANCELLED` gözlemi görev durumunu
değiştirmez. İptal, kabul ve devir aynı motor kilidini paylaşır. İptal önce
kaydedilirse sonuç reddedilir. Kabul önce kaydedilirse sonraki iptal
`COMPLETED` döndürür. Terminal görevlerde yeni sahiplik, başlatma ve
heartbeat engellenir.

`get_stop_execution_ids(task_id)` kabulden önce boş döner. Kabulden sonra
yalnız başlamış ve kazanmamış girişimlerin kimliklerini kararlı bir liste
olarak verir. Bağdaştırıcı bu listeyi kabul olayıyla birlikte motor kilidinin
dışında kullanabilir. İşbirlikçi durdurma isteği
`(task_id, event_id, execution_id)` ile tekilleştirilebilir. Gerçek işçi
durdurma, ağ iletimi ve onay mekanizması bağdaştırıcıya aittir. Bağlantısız
işçilerin yerel süre ve kaynak bütçesi yürütme katmanında yönetilir.

### Bellek ve mimari sınırlar

Motor görev başına durum, güncel claim ve sabit girdi bağlarını tutar.
Geçmişte yalnız başlamış girişimlerin claim'leri saklanır. Tamamlanan her görev
için bir kabul olayı ve kazanan manifest tutulur. Her benzersiz
`duplicate` anahtarının maliyeti anahtarın yanı sıra girişim kimliği ve çıktı
kimliği/hash eşleşmeleridir. Kayıt maliyeti bu anahtarlarla büyür. Motor
çıktı baytlarını ve kaybeden manifest nesnelerini saklamaz.

Tekilleştirme tek mantıksal kabul noktası ve motorun süreç ömrüyle sınırlıdır.
Kalıcı kayıt ve küresel tam bir kez kabul bu sözleşmenin kapsamı dışındadır.
Quorum ve kritik fencing G-2.2'ye, dağıtık uzlaştırma, δ-CRDT, Canonical JSON
ve kayıt özeti G-3.1'e aittir. G-2.1 parmak izi süreç içi bir eşitlik
karşılaştırmasıdır. `sender_node_id` çağıranın taşıma veya yerel bağlamdan
sağladığı kimlik, `issuer_node_id` kabul olayını üreten motorun kimliğidir.
Bu kimliklerin kriptografik doğrulaması ve PQC G-5 kapsamındadır.

## Testler

Repo kökünden:

```powershell
.\.venv\Scripts\python.exe -m pytest tests/models/test_task_lifecycle.py -q -p no:cacheprovider
.\.venv\Scripts\python.exe -m pytest tests/test_routine_assignment.py -q -p no:cacheprovider
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
```

Bu komutlar mevcut Python 3.12 sanal ortamını kullanır; `-p no:cacheprovider`,
ortamdaki önbellek dizini erişim hatasını önlemek için yalnızca pytest önbelleğini
kapatır. Pytest yapılandırması `src` dizinini import yoluna ekler. Testler beş enum
değerini ve JSON serileştirmesini, 25 durum çiftini üç niyetin her biriyle
(75 kombinasyon), varsayılan niyeti, terminal durumları, tekrar bildirimlerini
ve geçersiz tipleri doğrular. Tüm kombinasyonlar tekrar çalıştırılarak
determinizm ve girdilerin değişmediği kontrol edilir; dosya, ağ, veri tabanı
erişimi ve yaygın saat okuma çağrıları engellenirken de aynı sonuçlar beklenir.
Yan etkisizlik sınırı ayrıca modülün yalnızca `enum` bağımlılığı ve sabit geçiş
kümesi üzerinden incelenebilir.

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

## G-2.1 / Rutin görevlerde yerel ilk atama

`RoutineAssignmentEngine.assign_initial` görev tanımını, güncel `TaskStatus`
değerini ve yerel `LocalBid` tekliflerini alır. Çağıran taraf, teklifleri
iletmeden önce işçilerin ilgili görev için uygunluğunu ve erişilebilirliğini
doğrular. Motor yalnızca eşleşen görev kimliğine ait teklifleri değerlendirir.

Geçici koordinatörün isteğe bağlı önerisi, işçi kimliği bu teklifler arasında
yer alıyorsa seçilir. Diğer durumlarda motor, işçi kimliğine göre büyük ve
küçük harfe duyarlı sözlüksel sıralamada ilk adayı seçer. Tekliflerin geliş
sırası ve aynı işçinin teklifini yinelemesi seçimi değiştirmez.

Geçerli teklif yoksa görev `CREATED` kalır. İlk atama, normal
`CREATED → ASSIGNED` geçişini uygular ve işçi için bir `RoutineOwnershipClaim`
oluşturur. Motor, görev başına ilk kaydı bellekte tutar. Aynı motor örneğinde
tekrarlanan istek, eski `CREATED` durumuyla gelse bile mevcut kaydı döndürür.
Bu güvence motor örneğinin ömrüyle sınırlıdır. Kritik görevler sahiplik
verilmeden çağıranın bildirdiği durumda kalır.

## G-2.1 / Koşullu eski sonuç kabulü

Rutin görevde zaman aşımı, güncel atamanın heartbeat ve devir kararlarını
etkiler. Başlamış bir girişimin sonucu, süre dolduktan veya görev başka bir
işçiye atandıktan sonra da kabul edilebilir. Örneğin ağ kesintisi sırasında
ilk işçi çıktıyı üretmiş, ikinci işçi de aynı mantıksal görevi başlatmış olabilir.
İlk geçerli kabul görevi tamamlar. Kazananı kabul noktasındaki atomik kayıt
belirler.

- Motor görev başına güncel claim'i ve önceki claim'leri ayrı tutar. Başlayan
  girişimin kimliği kendi claim'inde bulunur. Yalnızca atanmış bir claim sonuç
  gönderemez. Eski girişimin sonucu, yeni claim henüz başlamamışken gelirse
  motor bilinen eski yürütmeye dayanarak `ASSIGNED → RUNNING → COMPLETED`
  geçişlerini aynı işlemde uygular. Yeni claim başlatılmaz.
- `bind_input` mevcut G-1.2 girdi doğrulayıcısıyla görev başına bir mantıksal
  bağı sabitler. Üreticiye bağlı girdi için aynı motorda seçilmiş üretici sonucu
  ve onun manifesti gerekir. Başlatma ve sonuç gönderimi, bildirilen bütün
  bağların sabitlenmiş bağlarla eşleşmesini gerektirir. Bu kontrol mantıksal
  bağları kapsar. Çalışanın gerçekte hangi girdiyi okuduğunu doğrulamak, çalışanın
  yürütme ortamının sorumluluğudur.
- `accept_result`, gönderici ve işçinin eşleşmesini, bilinen sahipliği, başarılı
  girişim gözlemini ve `OutputManifest` içindeki görev, girişim ve sahiplik
  referanslarını kontrol eder. Yeni kabul için her farklı çıktı hash'ine
  karşılık gelen `ContentManifest` ve sıralı chunk baytları gerekir. Yapısal
  eşleşme ayrı değerlendirilir ve `verify_content` gerçek baytları doğrular.
  Eksik veya geçersiz bayt kanıtı yeni kabulü engeller. Boş çıktı paketi açıkça
  veri çıktısı olmayan bir sonucu temsil eder.
- İçerik doğrulaması kilit dışında yapılır. Aynı kilit altında motor iptali ve
  mevcut sonucu yeniden kontrol eder, `ResultAcceptance` taşıyan
  `result_accepted` olayını ve kazanan manifesti kaydeder, ardından görevi
  `COMPLETED` yapar. Aynı kabul edilmiş manifestin tekrarı aynı kararı döndürür.
  Kabul edilmiş `(task_id, output_manifest_id)` anahtarı farklı bir manifestle
  gelirse sonuç `conflict` olur. Diğer uygun girişimler `duplicate` alır ve
  kazanan kayıt korunur.
- `cancel_task` henüz atanmamış bir görevi de `CANCELLED` yapabilir. Sonuç
  kabulü, iptal ve yeniden atama aynı eşzamanlılık sınırını paylaşır. İptal önce
  kaydedilirse bekleyen sonuç reddedilir. Geçerli sonuç önce kabul edilirse
  sonraki iptal `COMPLETED` durumunu döndürür. Terminal görevlerde yeni
  sahiplik, başlatma ve heartbeat engellenir.

Bellek maliyeti görev başına bir durum kaydı, sahiplik başına bir claim, girdi
başına bir mantıksal bağ ve tamamlanan görev başına bir kabul olayı ile bir
çıktı manifestidir. Bağlar girişim başına kopyalanmaz. Motor doğrulanan çıktı
baytlarını ve kaybeden manifestleri saklamaz.

Tekilleştirme tek mantıksal kabul noktası ve motorun süreç ömrüyle sınırlıdır.
Dağıtık uzlaştırma, δ-CRDT, Canonical JSON ve kayıt özeti G-3.1 kapsamındadır.
Quorum ve kritik fencing G-2.2 kapsamındadır. `sender_node_id` çağıranın taşıma
veya yerel bağlamdan sağladığı kimliktir. Olay bildiricisi motorun
`issuer_node_id` ayarından gelir. Bu sınırlar G-5'te doğrulanmış kimliğin
kullanılmasına izin verir. Kalıcı kayıt ve küresel tam bir kez kabul garantisi
eklenmemiştir.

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

# G-1.2 / Phase 6.2 — Girdi bağı ve çıktı manifesti

`InputBinding` bir mantıksal görev girdisine içerik bağlar. `OutputManifest`
bir yürütme girişiminin bildirdiği adlandırılmış çıktıları taşır. Her iki kayıt
da içeriğe Phase 6.1'de tanımlanan ham baytların SHA-256 özetiyle başvurur.
Çıktının bildirilmesi, baytların doğrulanması ve sonucun yetkili kabulü ayrı
işlemlerdir. [İçerik manifesti ve chunk sözleşmesi](content_manifest_contract.md)

## Alanlar ve kimlik kapsamları

| Model | Alan | Tip, birim ve kapsam |
| --- | --- | --- |
| `ProducerOutputRef` | `producer_task_id` | `str`. Doğrudan önkoşul görevin mantıksal kimliği. |
| `ProducerOutputRef` | `output_id` | `str`. Üretici görev içindeki mantıksal çıktı adı. Başvuru anahtarı `(producer_task_id, output_id)` çiftidir. |
| `InputBinding` | `task_id`, `input_id` | `str`. `binding_key`, tüketici görev ve görev kapsamındaki girdi kimliğinden oluşur. |
| `InputBinding` | `content_hash` | `str`. Girdi olarak seçilen içeriğin SHA-256 özeti. |
| `InputBinding` | `producer_output_manifest_id` | `str` veya `None`. Bağımlı girdide seçilen üretici paketinin opak kimliği. Üretici görevin kapsamı `ProducerOutputRef` üzerinden gelir. Doğrudan girdide `None`. |
| `OutputEntry` | `output_id` | `str`. Paket içinde benzersiz mantıksal çıktı adı. Aynı görev türünün yeniden denemeleri aynı adı kullanabilir. |
| `OutputEntry` | `content_hash` | `str`. Bu çıktının ham baytlarının SHA-256 özeti. Boyut ve chunk düzeni ilgili `ContentManifest` üzerinden okunur. |
| `OutputManifest` | `output_manifest_id`, `task_id` | `str`. `manifest_key`, mantıksal görev ve çağıranın verdiği opak çıktı paketi kimliğinden oluşur. |
| `OutputManifest` | `execution_id`, `worker_node_id` | `str`. Görev kapsamındaki yürütme girişiminin ve bildirimi yapan çalışanın kimliği. |
| `OutputManifest` | `ownership_ref` | `RoutineClaimRef` veya `CriticalAuthorizationRef`. Aynı göreve ilişkin sahiplik kaydının referansı. |
| `OutputManifest` | `outputs` | `OutputEntry` dizisi. Kurucu `output_id` değerine göre sıralı tuple olarak saklar. Boş tuple, veri çıktısı olmayan açık bir paketi temsil eder. Çıktılar `output_id` ile seçilir. |

Kimlikler boş olmayan metin olarak ve olduğu gibi saklanır. Hash'ler öneksiz
64 ASCII hex hane olarak alınır ve küçük harfe normalleştirilir. Bilinen
`InputRequirementRef.size_bytes` kısıtı ham bayt cinsindendir. Modeller
Python 3.12'de `frozen=True` ve `slots=True` dataclass'larıdır.

## Girdi bağı

`InputRequirementRef.producer_output` son ve isteğe bağlı alandır. Mevcut
konumsal çağrılar geçerlidir. `TaskDefinition`, belirtilen üreticinin doğrudan
`dependency_task_ids` içinde olmasını ister. Tam görev grafiğinde üreticinin
varlığı ve döngüler mevcut DAG doğrulamasıyla denetlenir. Bu aşamada henüz
üretilmemiş bir çıktı için `content_hash` ve `size_bytes` bilinmeyebilir.
[Görev tanımı ve DAG](task_definition_and_dependencies.md)

`resolve_input_binding`, görev tanımından `input_id` ile ilgili gereksinimi
bulur. Doğrudan girdide çağıran içeriği seçer ve manifesti sağlar. Üretici
manifesti ve kabul kaydı bu girdi türünde geçersizdir. Bağımlı girdide çağıran,
yetki katmanının üretici görev için geçerli saydığı kabul olayını
`accepted_result` olarak ve bu olayın referansladığı paketi `producer_manifest`
olarak sağlar. Ham bir `AuthorityEvent`, kabul bildirimi olarak kaydedilebilir.
Bağ çözümlemesine yalnız yetki katmanının geçerli sonuç olarak seçtiği olay
verilir. Çözümleyici, sağlanan olayın paketle yapısal eşleşmesini ve pakette
istenen `output_id` değerini kontrol eder.

Her iki girdi türünde, verilmiş hash ve boyut kısıtları karşılanmalıdır.
Sağlanan `ContentManifest.layout_key`, seçilen içerik hash'i ile çağıranın
protokol veya deney yapılandırmasından verdiği `chunk_size_bytes` çiftine
eşleşmelidir. `InputBinding` yalnız içerik kimliğini taşır. Aynı içerik daha
sonra başka bir yapılandırmada uygun düzeniyle kullanılabilir.

Gerekli kayıtlar eksikse çözümleyici `None` döndürür. Manifest ve kabul olayı
her iki sırada da gelebilir. Çağıran, kayıtlar tamamlandığında tekrar çözer.
Sağlanan kayıtlar çelişirse veya eşleşen pakette istenen çıktı adı yoksa
`ValueError` üretilir. Bir paketin yapısal olarak boş olması geçerlidir. O
paketten belirli bir çıktı isteyen girdi çözümlenemez.

`validate_input_binding`, verilen bağı aynı kayıtlardan türetilen adayla
karşılaştırır. Mevcut bağın görev ve girdi kimlikleri, içerik hash'i ve varsa
üretici paket kimliği eşleşmelidir. İçerik aynı olsa da üretici paket kimliğinin
değişmesi bağ çakışmasıdır. Yeniden yürütmeler, mantıksal görev için kaydedilmiş
bağı kullanır. Immutable dataclass tek bir nesnenin değişmesini önler. Dağıtık
ortamda tekil ve değişmez bağ için çalışma zamanı aynı anahtarda atomik kayıt
ve çakışma kontrolü uygulamalıdır. Saf fonksiyonlar kayıt tutmaz.

## Çıktı, yürütme ve kabul

- `validate_output_execution`, paket ile `ExecutionState` arasındaki görev,
  girişim ve çalışan kimliklerini eşleştirir. Yürütme durumu değerlendirmenin
  parçası değildir.
- `validate_output_acceptance`, `result_accepted` olayındaki görev kimliği ile
  `ResultAcceptance` içindeki paket, girişim ve sahiplik referansını eşleştirir.
  `AuthorityEvent.issuer_node_id` kabulü bildiren tarafın kimliğidir ve çalışan
  kimliğinden bağımsızdır. [Yetki olayları](authority_event_contract.md)
- İlk sürümde çalışan ve sahip düğüm aynı kabul edilir. Rutin referans sahip
  düğümü taşıdığı için kurucu eşitliği denetler. Kritik referans sahip düğümü
  taşımaz. Çağıran dışarıdaki yetki kaydını çözerek `validate_output_ownership`
  ile referansı ve sahip–çalışan eşitliğini karşılaştırır. Aynı fonksiyon,
  çözümlenmiş rutin claim'de girişim kimliği varsa onu da karşılaştırır.

Çıktı paketinin veya olayın yapısal eşleşmesi, kararın geçerli olduğunu veya
gerçek baytların doğrulandığını göstermez. Çağıran, Phase 6.1 bütünlük
doğrulaması ve yetki katmanının güvenilir kararını ayrı girdiler olarak ele
alır. Sonuç tekilleştirmesi mantıksal görev kapsamındadır. İki girişim aynı
baytları üretebilir ve ayrı paketler bildirebilir. Yetki ve kayıt katmanı aynı
paket anahtarıyla farklı kayıtlar geldiğinde çakışmayı ele alır. Geçerli
yetki geçmişi, quorum, lease, fencing ve tekilleştirme bu saf kontrollerin
çalışma zamanı önkoşullarıdır.

## Test sınırı ve Phase 6.3

Testler kayıtların yapısal eşleşmesini, çelişen bağı, iki kayıt geliş sırasını
ve temiz çözümleme sonucunu denetler. Yetki katmanının seçtiği olay testte
çağıran tarafından sağlanır. Eşzamanlı düğümlerde atomik bağ sabitleme, yetki
doğrulaması ve kalıcı sonuç seçimi bu testlerin dışındadır.

Phase 6.3, mevcut `InputBinding` üzerinden içeriği seçilen tam manifest ve
hedef düğüm gözlemiyle eşleştirir. Doğrulanmış chunk konumları ve eksik baytlar
bu kapsamda hesaplanır. Ölçüm biliniyorsa `InputAvailabilityObservation`
özeti türetilebilir. Bağımlı girdi, üretici çıktısı yetkili kabul aldıktan ve
içerik tüketici düğümünde tam doğrulandıktan sonra veri açısından hazırdır.
[Düğümde içerik erişilebilirliği ve girdi hazırlığı](node_content_availability_contract.md)

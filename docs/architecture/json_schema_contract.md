# G-1.2 / Phase 7 — JSON Schema ve serileştirme sözleşmesi

TÜBİTAK önerisinin §2.5 bölümündeki dört veri türü v1 şema ailelerine
eşlenmiştir. Görev tanımı ve alt modeller bu ailelerin kullandığı sabit
bağlamı sağlar. Şemalar Python 3.12 domain modellerinin JSON temsillerini
doğrular. [TÜBİTAK proje önerisi](<../../TUBITAK_2209A_Edge_Proje_Onerisi (2).docx>) · [Veri sözlüğü](data_dictionary.md)

## Kapsam matrisi

| Veri türü | Kayıtlar ve yardımcı modeller | Sonraki senkronizasyon sınırı |
| --- | --- | --- |
| Görev durumu | `TaskStateObservation`, `ExecutionState`. `TaskDefinition` ve `ResourceRequirements` statik bağlamı, `InputAvailabilityObservation` görev girdisi için eski uyumlu bayt özetini sağlar. | Kaynak ve gözlem kapsamı doğrulandıktan sonra birleştirilebilir durum için δ-CRDT adayı. Görev tanımı ve DAG kuralları uygulamada denetlenir. [Görev durumu şeması](../../schemas/v1/task-state.schema.json) |
| Sahiplik ve yetki olayları | `AuthorityEvent` ve yedi payload eşleşmesi. Sahiplik kayıtları ve referansları, `Lease`, `ResultAcceptance` ve iptal isteği/onayı. | Olay günlüğü, yetkili sahiplik geçmişi ve kabul kararı. Quorum, lease ve fencing koordinasyon katmanında doğrulanır. [Yetki şeması](../../schemas/v1/authority.schema.json) |
| Görev girdileri | `InputRequirementRef`, `ProducerOutputRef`, `InputBinding`, `NodeContentAvailability`. `InputReadiness` ve yedi durumu yerel olarak türetilir. | İçerik adresli bloklar. Düğüm raporlarının güncelliği ve mantıksal girdi bağının tekilliği çalışma zamanına aittir. [Girdi şeması](../../schemas/v1/task-input.schema.json) |
| Görev çıktıları | `OutputManifest`, `OutputEntry`. Yetkili sonuç `ResultAcceptance` ile görev kapsamındaki pakete başvurur. | İçerik adresli bloklar ve girişim bazlı çıktı bildirimi. Mantıksal görev başına kabul kararı yetki olaylarıyla izlenir. [Çıktı şeması](../../schemas/v1/task-output.schema.json) |

`ContentManifest` ve `ChunkDescriptor` hem girdiler hem çıktılar tarafından
kullanılır. Tekrar eden kimlik, SHA-256, tamsayı, UTC ve güvenlik sınıfı
tanımları ortak şemadadır. `TransitionIntent`, `TaskPolicyRequirements` ve
`InputReadiness` için `$defs` girişleri yerel doğrulama ve tanı içindir.
[İçerik şeması](../../schemas/v1/content.schema.json) · [Ortak tipler](../../schemas/v1/common.schema.json)

## Şema organizasyonu ve sürüm

Draft 2020-12, ortak `$defs` ve `$ref` ile ayrık model ailelerini, `oneOf`
ile tipli sahiplik referanslarını, `if` ve `then` ile olay ve payload
eşleşmelerini ifade eder. Her dosya kendi `$schema` ve v1 `$id` değerini
taşır. `schemas.resilient-edge-middleware.invalid` ad alanı kararlı bir
tanımlayıcıdır. Tüketici altı dosyayı yerel bir registry'ye `$id` ile
kaydeder ve `$ref` çözümlemesini çevrimdışı yapabilir. Model bazında
`…/v1/<aile>.schema.json#/$defs/<Model>` seçilir. `common` yalnız ortak
tipler içindir. Aile kökleri, kapsam matrisindeki dış kayıtları kabul eder.
Sürüm, kayıt gövdesine alan eklemeden seçilen şema kimliğinden belirlenir.
v1, cihazlar arasında gerçek mesaj alışverişi başlayana kadar taslaktır ve
değişebilir. Ondan sonra uyumsuz değişiklikler yeni sürüm gerektirir. Bir alanın
değiştirilmesi veya eski tüketicinin reddedeceği yeni bir kayıt üretilmesi
uyumsuz değişikliktir. [Draft 2020-12 Core](https://json-schema.org/draft/2020-12/json-schema-core) · [Draft 2020-12 Validation](https://json-schema.org/draft/2020-12/json-schema-validation)

## Serileştirme kuralları

| Konu | v1 JSON temsili |
| --- | --- |
| Enum | Python `StrEnum.value` metni. Büyük harfli üye adları kabul edilmez. |
| Koleksiyon | Tuple'lar JSON dizisi olur. `chunks` konumsal sırayı korur. `required_capabilities`, `verified_chunk_hashes` ve `known_execution_ids` küme anlamı taşır ve sıralı yazılır. `outputs`, `output_id` değerine göre sıralı yazılır. Sıralama Unicode kod noktasına göredir. Şema bu dizilerde tekrarı denetler, sıralamayı uygulama yapar. |
| Tarih-saat | UTC `YYYY-MM-DDTHH:MM:SS[.ffffff]Z`. Kesir isteğe bağlı, verilirse 1–6 hane. Ofsetli Python zamanları UTC'ye çevrilir. Takvim geçerliliği için `format: date-time` denetimi etkinleştirilir. |
| SHA-256 | Öneksiz 64 küçük ASCII onaltılık hane. Python kurucuları büyük harfi de alıp normalleştirebilir. v1 JSON küçük harfli biçimi ister. |
| Tamsayı | JSON `integer` ve alanın sayı sınırları. JSON Schema `30.0` gibi matematiksel tamsayıları kabul edebilir. Python `int` alanları `float` ve `bool` kabul etmez. Üretici tamsayıyı ondalıksız yazar. |
| Alan politikası | Kayıtlar bilinmeyen alanları reddeder. Zorunlu alanın yokluğu hatadır. Python varsayılanı olan alanlar isteğe bağlı olabilir. `default` bir açıklamadır ve doğrulayıcı alan eklemez. |
| Eksik, `null`, `[]`, `0` | Eksik isteğe bağlı alan Python varsayılanını kullanır. `null` yalnız izin verilen alanlarda bilinmeyen veya yok ilişkiyi ifade eder. `[]` bilinen boş koleksiyondur. `0` gerçek bir sayısal değerdir. Örneğin `outputs: []` geçerli bir boş çıktı paketi, `outputs` alanının yokluğu hatadır. |
| Sahiplik | `RoutineClaimRef` için `kind: "routine_claim"`, `CriticalAuthorizationRef` için `kind: "critical_authorization"` zorunlu. `kind` taşıma alanıdır. Python sınıfına dönüştürülürken ayrıştırılır. |
| Kimlik ve düzen | Kimlikler opak metindir, v1 boşluk kümesi dışında en az bir karakter içerir ve olduğu gibi karşılaştırılır. `layout_key` ayrı alan olarak yazılmaz. `(content_hash, chunk_size_bytes)` çiftinden türetilir. Python varsayılanı olsa da `chunk_size_bytes` manifestin JSON temsilinde zorunludur. |
| Düğüm gözlemi | `NodeContentAvailability.manifest` tam manifest nesnesidir. `content_hash` ve akış anahtarı türetilir. Revizyon `(node_id, content_hash, chunk_size_bytes, source_incarnation_id)` kapsamındadır. |
| Durum gözlemleri | `TaskStateObservation`, `ExecutionState` ve `InputAvailabilityObservation` için `source_incarnation_id` zorunludur. Alanı taşımayan taslak v1 kayıtları reddedilir, alıcı kimlik üretmez. `source_stream_key` ayrı alan olarak yazılmaz, kayıt alanlarından türetilir. |
| Girdi hazırlığı | `unresolved_input`, `manifest_unknown`, `observation_unknown`, `no_verified_chunks`, `partial`, `awaiting_content_verification`, `verified`. Yerel tanı şeması bilinen ve bilinmeyen alanları ayırır. `data_ready` Python'da durumdan türetilir. |

Kimlikler için v1 boşluk kümesi `U+0009–U+000D`, `U+001C–U+0020`, `U+0085`,
`U+00A0`, `U+1680`, `U+2000–U+200A`, `U+2028–U+2029`, `U+202F`, `U+205F` ve
`U+3000` karakterlerinden oluşur. Küme Python 3.12–3.13'teki önceki
`str.strip()` davranışını korur. Tek başına `U+0085` geçersiz, `U+FEFF`
geçerlidir. Başta veya sonda bulunan karakterler olduğu gibi saklanır.

Olayın `event_type` ve `security_class` alanları payload tipini belirler.
Rutin grant ve transfer `RoutineOwnershipClaim`, kritik grant ve transfer
`CriticalOwnershipEvidence` taşır. Lease yenileme bir önceki lease kimliğini
gerektirir. Release ve revoke doğrudan sahiplik referansı, sonuç kabulü
`ResultAcceptance`, iptal onayı `CancellationConfirmation` taşır. İptal
isteği bağımsız kayıttır. [Yetki olayları sözleşmesi](authority_event_contract.md)

Uygulama sınırı JSON'u ayrıştırır, seçilen şemayı doğrular, enum, UTC zaman ve
tipli referansları Python değerlerine dönüştürür, ardından domain kurucularını
ve nesneler arası doğrulayıcıları çağırır. v1 için üretim serileştirme
çerçevesine ihtiyaç yoktur. Testlerde kapsanan modeller açık alan eşlemeleriyle
çift yönlü doğrulanır. `jsonschema` ve `pytest` geliştirme bağımlılıklarıdır.
Üretimde kullanılacak JSON ayrıştırıcı yinelenen anahtar ve sayısal hassasiyet
politikasını açıkça belirlemelidir. JSON sayıları alıcı dilin hassasiyetinden
büyük olabileceği için sayaç ve fencing token'ları kayıpsız okunmalıdır.
[Doğrulayıcı API'si](https://python-jsonschema.readthedocs.io/en/stable/validate/)

## Kanonik biçim ve kayıt özeti

`record_digest(record)`, kaydın v1 JSON temsilinin RFC 8785 (JCS) baytları
üzerinden hesaplanan SHA-256 değeridir. Sonuç öneksiz 64 küçük onaltılık hanedir.
[Uygulama](../../src/edge_middleware/models/record_digest.py) · [RFC 8785](https://www.rfc-editor.org/rfc/rfc8785)

- Özet, Python modelinin normalleştirdiği değerlerden hesaplanır. Farklı saat
  dilimiyle verilen aynı an aynı özeti üretir. Varsayılan değerli alanlar açıkça
  yazılır, sahiplik referanslarına `kind` eklenir. Alınan ham JSON baytları
  doğrudan özetlenmez, önce modele dönüştürülür.
- Özet hesaplanırken zamanın saniye kesri sıfırsa yazılmaz, değilse tam 6 hane
  yazılır. Örneğin `.5Z` olarak alınan zaman özette `.500000Z`, `.000000Z` olarak
  alınan zaman `Z` olur. Şema 1–6 haneyi kabul ettiği için özeti kendi hesaplayan
  her cihaz önce bu biçime çevirir.
- Metin UTF-8 olarak yazılır ve Unicode normalleştirmesi yapılmaz. UTF-8 karşılığı
  olmayan metin `ValueError` üretir.
- `float` değerler `TypeError` üretir.
- `±(2^53 − 1)` dışındaki tamsayılar `ValueError` üretir, çünkü RFC 8785 sayıları
  IEEE 754 double kabul eder. Modeller daha büyük sayaçları kabul etse de bu
  kayıtların özeti yoktur. Nanosaniye zaman damgası sayaç olarak kullanılamaz.
- Diziler modeldeki sırasıyla yazılır. `verified_chunk_hashes`,
  `required_capabilities`, `known_execution_ids` ve `outputs` sıralandığı için
  giriş sırası özeti etkilemez. `ContentManifest.chunks` sırası anlam taşır ve
  özeti değiştirir.
- **Açık karar.** `TaskDefinition.dependency_task_ids` ve `input_refs` için giriş
  sırası şu anda özeti değiştirir. Bu alanların sıralanıp sıralanmayacağı
  belirlenmedi.

Aynı `event_id` ile farklı özet, içeriğin farklı olduğunu gösterir. Özet kayıtları
sıralamaz, göndereni doğrulamaz ve yetki sağlamaz. Çakışmada izlenecek yol olay
günlüğüne aittir. G-1.3 workload fingerprint'i ayrı bir değerdir.

## Doğrulama sınırları

| Katman | Kontroller |
| --- | --- |
| JSON Schema | Nesne biçimi, tip, zorunluluk, `null`, bilinmeyen alan, aralık, enum, hash yazımı, UTC gösterimi, seçili dizi tekrarları, boş içerik biçimi, olay–payload ve sahiplik türü, predecessor alanının varlığı ve hazırlık durumuyla uyumlu temel şekil. |
| Python | Kesin `int` tipi. DAG'da döngü, kendine bağımlılık, eksik görev ve doğrudan üretici kenarı. Girdi veya çıktı adının alan bazında benzersizliği. Deadline sırası, chunk toplamı, sabit parça düzeni, aynı hash için tutarlı boyut, gözlem chunk üyeliği ve doğrulama kapsamı. `InputReadiness` kurucusunda kaynak düğüm ve manifest eşleşmesi, durum, konum ve bayt toplamlarının yeniden hesaplanması. Diğer nesneler arası kimlik eşleşmeleri. |
| Çalışma zamanı | Aynı düzen anahtarıyla çelişen manifestlerin saptanması ve raporlanması, girdi bağının dağıtık tekilliği, kaynak güveni ve gözlem güncelliği, gerçek SHA-256 bütünlüğü, quorum kanıtı ve üyelik geçmişi, lease ve fencing geçerliliği, geçerli sonuç kabulü ve tekilleştirme. |

Şema doğrulamasından geçen bir `result_accepted` nesnesi biçimsel bir kabul
bildirimidir. Yetki katmanı olayın geçerli karar olup olmadığını ayrıca
belirler. Eski bir `content_verified` raporu kullanılmadan önce güncel yerel
erişim kontrol edilir. [Phase 6.3 sözleşmesi](node_content_availability_contract.md)

## Örnek kayıtlar ve doğrulama

[`schemas/v1/examples`](../../schemas/v1/examples) içindeki dosyalar adlandırılmış
kayıt kümeleridir. Her değer kendi şemasıyla doğrulanır. `collect-1` rutin görevi
`events` çıktısını üretir. `aggregate-1` kritik görevi o çıktıyı girdi olarak
kullanır. Örnek içerikler `abc` ve `xyz` ham bayt dizileridir. Gözlemler aynı
girdinin kısmi, tam doğrulanmış ve başka bir hedefte bilinmeyen durumlarını
gösterir. Quorum ve kabul kayıtları örnek referanslar taşır. Testler bunların
yapısal uyumunu denetler.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest -q
```

## G-1.2 teslim karşılığı

| Teslim kalemi | Repository çıktısı |
| --- | --- |
| Görev durumları ve güvenlik sözleşmesi | Phase 1–2 geçiş ve politika modelleri, `task-state` şeması ve yerel politika tanımları. |
| Görev tanımı, yürütme ve dağıtık gözlemler | Phase 3–4 görev/DAG ve gözlem modelleri, durum şeması ve bağlantılı örnekler. |
| Yetki olayları ve içerik adresli girdi/çıktı | Phase 5–6.3 model aileleri, yetki, girdi, çıktı ve içerik şemaları. |
| Nihai JSON Schema, veri sözlüğü ve testler | Altı v1 şema, alan veri sözlüğü, örnek kayıt kümeleri, Draft 2020-12 ve Python round-trip testleri. |

Koordinasyon, olay günlüğü, δ-CRDT, blok aktarımı, görev atama, ağ ölçümü ve
güvenli oturum çalışma zamanı sonraki iş paketlerine aittir.

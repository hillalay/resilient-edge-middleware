# G-1.2 v1 veri sözlüğü

Her model başlığındaki kategori, senkronizasyon yaklaşımı ve çalışma zamanı
sorumluluğu tablonun tüm alanlarına uygulanır. `Z` zorunlu, `İ` isteğe bağlı,
`N` açık `null` kabul eden alanı belirtir. `—` varsayılan veya fiziksel birim
bulunmadığını gösterir. Aksi belirtilmedikçe zorunlu alanlar `null` kabul
etmez. `ID` v1 boşluk kümesi dışında en az bir karakter içeren ve olduğu
gibi karşılaştırılan metin, `SHA-256` küçük
harfli 64 hex hane, `UTC` ise `Z` son ekli tarih-saat metnidir. `int` JSON
tamsayısı ve Python'da kesin `int`, `bool` JSON `true` / `false` değeridir.
Şema, Python ve çalışma zamanı doğrulamasının sınırları serileştirme
sözleşmesinde tanımlanır. [JSON Schema sözleşmesi](json_schema_contract.md)

## Görev durumu ve statik görev bağlamı

### `TaskDefinition`

**Kategori ve senkronizasyon.** Görev durumu için statik referans. Görev
tanımı ve DAG bağı, tanım dağıtılırken denetlenir. Çalışma zamanı görevi ve
bilinen kısıtları çözer, kaynak ve yetki uygunluğunu ayrıca değerlendirir.

| Alan | Tip | Zorunluluk / null / varsayılan | Birim | Kimlik kapsamı, anlam ve doğrulama |
| --- | --- | --- | --- | --- |
| `task_id` | ID | Z / — | — | Mantıksal görev anahtarı. Tam DAG snapshot'ında benzersiz. **H1** tamamlanan benzersiz görevlerin sayımı. |
| `task_type` | ID | Z / — | — | Çağıranın iş türü kimliği. İş yükü katmanı türü çözer. |
| `security_class` | `TaskSecurityClass` | Z / — | — | Rutin veya kritik politika seçimi. Sahiplik kuralları yetki katmanında uygulanır. |
| `transferability` | `TaskTransferability` | Z / — | — | Yeniden başlatma, checkpoint veya devredilemezlik politikası. Gerçek devir koordinasyon ve yürütme katmanındadır. |
| `resource_requirements` | `ResourceRequirements` | Z / — | — | Göreve özgü statik asgari kaynaklar ve süre girdisi. **H1**. |
| `priority` | int | Z / — | puan | `0–100` dahil. Büyük sayı yüksek önceliktir. **H1/H2** politika girdisi. |
| `created_at` | UTC | Z / — | tarih-saat | Çağıranın mantıksal görevi oluşturma zamanı. |
| `input_refs` | `InputRequirementRef[]` | İ / `[]` | — | Görev kapsamındaki girdi gereksinimleri. `input_id` benzersiz. |
| `dependency_task_ids` | ID dizisi | İ / `[]` | — | Doğrudan önkoşullar. Tekrarsız, kendine referans yok. Tam snapshot'ta referanslar var olmalı ve DAG döngüsüz olmalı. |
| `deadline_at` | UTC | İ, N / `null` | tarih-saat | Opsiyonel son teslim zamanı. `created_at` öncesinde olamaz. **H2** deadline karşılaştırması. |

### `ResourceRequirements`

**Kategori ve senkronizasyon.** Görev durumunun statik yardımcı kaydı.
`TaskDefinition` ile taşınır. Zamanlayıcı bunları ölçülen aday düğüm
kaynaklarıyla karşılaştırır. Alanların tamamı **H1** girdisidir.

| Alan | Tip | Zorunluluk / null / varsayılan | Birim | Kimlik kapsamı, anlam ve doğrulama |
| --- | --- | --- | --- | --- |
| `min_cpu_millicores` | int | Z / — | millicore | Göreve ayrılacak minimum CPU kapasitesi, pozitif. |
| `min_ram_bytes` | int | Z / — | bayt | Görev için minimum RAM, pozitif. |
| `estimated_compute_ms` | int | Z / — | ms | Referans hesaplama süresi, pozitif. Gerçek girişim süresi deneyde ölçülür. |
| `required_capabilities` | ID dizisi | İ / `[]` | — | Düğüm yetenek kümesi. V1 dizi tekrarsız ve yazımda sıralıdır. Python kurucusu girdiyi `frozenset` olarak tutar. |

### `TaskStateObservation`

**Kategori ve senkronizasyon.** Görev durumu. Düğüm gözlemi, kaynak akışı
doğrulandıktan sonra δ-CRDT adayıdır. Yetki ve geçerli mantıksal tamamlanma
ayrı olay kaydında değerlendirilir.

| Alan | Tip | Zorunluluk / null / varsayılan | Birim | Kimlik kapsamı, anlam ve doğrulama |
| --- | --- | --- | --- | --- |
| `task_id` | ID | Z / — | — | Gözlemin mantıksal görevi. |
| `observer_node_id` | ID | Z / — | — | Raporlayan düğüm. Akışın kaynak kapsamı. |
| `observed_status` | `TaskStatus` | Z / — | — | Düğümün yerel görev görünümü. **H1** için gözlemsel veri. |
| `source_incarnation_id` | ID | Z / — | — | Gözlemci süreç örneği. Yeniden başlatma ayrı örnek oluşturur. |
| `source_revision` | int | Z / — | sayaç | `(task_id, observer_node_id, source_incarnation_id)` akışında `≥ 0`. |
| `observed_at` | UTC | Z / — | tarih-saat | Fiziksel gözlem zamanı. Global sıralama için kullanılmaz. |
| `known_execution_ids` | ID dizisi | İ / `[]` | — | Görev kapsamındaki bilinen girişimler. Tekrarsızdır ve kısmi olabilir. Geliş sırası anlamsızdır, Python kurucusu sıralar. |

### `ExecutionState`

**Kategori ve senkronizasyon.** Görev durumu içindeki girişim gözlemi.
Akış kendi çalışanın ve girişiminin sınırında değerlendirilir. Girişim
sonucu ve mantıksal kabul kararı farklı kayıtlar üzerinden izlenir.

| Alan | Tip | Zorunluluk / null / varsayılan | Birim | Kimlik kapsamı, anlam ve doğrulama |
| --- | --- | --- | --- | --- |
| `task_id` | ID | Z / — | — | Girişimin ait olduğu mantıksal görev. **H1**. |
| `execution_id` | ID | Z / — | — | Görev içindeki yürütme girişimi. **H1** mükerrer yürütmeyi saymaya yardımcı olur. |
| `worker_node_id` | ID | Z / — | — | Yürütme gözlemini bildiren çalışan. |
| `status` | `ExecutionStatus` | Z / — | — | Girişim durumu. **H1** gözlemsel veri. |
| `source_incarnation_id` | ID | Z / — | — | Çalışan süreç örneği. Yeniden başlatma ayrı örnek oluşturur. |
| `source_revision` | int | Z / — | sayaç | `(task_id, execution_id, worker_node_id, source_incarnation_id)` akışında `≥ 0`. |
| `observed_at` | UTC | Z / — | tarih-saat | Raporun fiziksel gözlem zamanı. |
| `progress_bps` | int | İ, N / `null` | baz puan | `0–10000` dahil. `10000` yüzde yüz, `null` bilinmeyen. |
| `started_at` | UTC | İ, N / `null` | tarih-saat | Girişim başlangıcı. Bilinmiyorsa `null`. **H1** teşhis verisi. |
| `finished_at` | UTC | İ, N / `null` | tarih-saat | Girişim bitişi. Başlangıçtan bağımsız olabilir. **H1** teşhis verisi. |
| `failure_code` | ID | İ, N / `null` | — | Girişim kapsamındaki isteğe bağlı hata kodu. |

### `InputAvailabilityObservation`

**Kategori ve senkronizasyon.** Görev girdisinin durum ailesindeki Phase 4
özeti. Düğüm ve içerik sürümü ayrı tutulur. Çalışma zamanı revizyona, süreç
örneğine ve gözlem güncelliğine bakar. Tam doğrulama durumu Phase 6.3'te
ayrı hesaplanır.

| Alan | Tip | Zorunluluk / null / varsayılan | Birim | Kimlik kapsamı, anlam ve doğrulama |
| --- | --- | --- | --- | --- |
| `node_id` | ID | Z / — | — | Bayt raporunu sağlayan yerel düğüm. |
| `task_id` | ID | Z / — | — | Tüketici görev kimliği. |
| `input_id` | ID | Z / — | — | Görev kapsamındaki girdi. |
| `available_verified_bytes` | int | Z / — | bayt | Girdinin yerelde doğrulanmış mantıksal baytı, `≥ 0`; bilinen toplamı aşamaz. **H1/H2**. |
| `source_incarnation_id` | ID | Z / — | — | Bu özetin sayacını tutan süreç örneği. Yeniden başlatma ayrı örnek oluşturur. |
| `source_revision` | int | Z / — | sayaç | `(node_id, task_id, input_id, expected_content_hash, source_incarnation_id)` akışında `≥ 0`. |
| `observed_at` | UTC | Z / — | tarih-saat | Kaynak gözlem zamanı. Phase 6.3 dönüşümü bu zamanı taşır. |
| `expected_content_hash` | SHA-256 | İ, N / `null` | — | Beklenen içerik sürümü. `null` içerik kimliğinin bilinmediğini gösterir. |
| `expected_size_bytes` | int | İ, N / `null` | bayt | Toplam beklenen boyut `≥ 0`. `null` bilinmeyen, `0` boş veri. **H1/H2**. |

### `TaskPolicyRequirements`

**Kategori ve senkronizasyon.** Görev durumuna yardımcı yerel politika.
`TaskSecurityClass` ve `TaskTransferability` değerlerinden tekrar
hesaplanır. Aşağıdaki bool değerleri gereken çalışma zamanı kontrollerini
bildirir. Yetki kararları koordinasyon katmanına aittir.

| Alan | Tip | Zorunluluk / null / varsayılan | Birim | Kimlik kapsamı, anlam ve doğrulama |
| --- | --- | --- | --- | --- |
| `duplicate_execution_tolerated` | bool | Z / — | — | Politika kombinasyonunda mükerrer yürütmenin hoşgörülmesi. |
| `result_deduplication_required` | bool | Z / — | — | Mantıksal sonuç tekilleştirmesi gereksinimi. |
| `quorum_required_for_new_ownership` | bool | Z / — | — | İlk veya sonraki sahiplik için quorum gereksinimi. |
| `result_fencing_required` | bool | Z / — | — | Sonuç kabul noktasında fencing gereksinimi. |
| `resource_fencing_required` | bool | Z / — | — | Yan etki yapan kaynakta fencing gereksinimi. |
| `inter_node_transfer_supported` | bool | Z / — | — | Düğümler arası devir desteği. |
| `checkpoint_required_for_transfer` | bool | Z / — | — | Devir için geçerli checkpoint gereksinimi. |
| `safe_restart_required_for_transfer` | bool | Z / — | — | Devirde güvenli yeniden başlatma gereksinimi. |

`TaskDependencyError`, yerel DAG doğrulama hatasıdır. Birim ve varsayılanı
olmayan `reason` alanı `duplicate_task_id`, `missing_dependency`,
`self_dependency` veya `cycle` alır. Çağıran okunabilir hata metnini
Python istisnasından alır. Bir senkronizasyon kaydı olarak taşınmaz.

## Sahiplik ve yetki olayları

### `AuthorityEvent`

**Kategori ve senkronizasyon.** Sahiplik ve yetki olayları. Sonraki olay
günlüğü tekrarları, aynı kimlikte çakışan payload'ları ve geçmişi çözer.
Çalışma zamanı kaynak güveni, olay kapsamı ve geçerli kararları denetler.

| Alan | Tip | Zorunluluk / null / varsayılan | Birim | Kimlik kapsamı, anlam ve doğrulama |
| --- | --- | --- | --- | --- |
| `event_id` | ID | Z / — | — | Bildirilen olay kimliği. Global tekillik varsayılmaz. |
| `task_id` | ID | Z / — | — | Olayın görevi. Payload'daki görev referanslarıyla eşleşir. |
| `security_class` | `TaskSecurityClass` | Z / — | — | Görevin güvenlik sınıfı. Yetki referans tipini belirler. |
| `event_type` | `AuthorityEventType` | Z / — | — | Payload türünü belirleyen işlem. |
| `issuer_node_id` | ID | Z / — | — | Kararı bildiren düğüm. Gönderici ve çalışan kimlikleri ayrı roller. |
| `issued_at` | UTC | Z / — | tarih-saat | Bildirilen fiziksel karar zamanı. Global sıra veya geçerlilik kanıtı sayılmaz. |
| `payload` | `AuthorityPayload` | Z / — | — | `event_type` ve `security_class` ile uyumlu olay verisi. |

### `RoutineClaimRef`

**Kategori ve senkronizasyon.** Rutin yetki referansı. Olay, lease veya
çıktı paketi içinde taşınır. Çalışma zamanı düğüme ait claim'i çözer.

| Alan | Tip | Zorunluluk / null / varsayılan | Birim | Kimlik kapsamı, anlam ve doğrulama |
| --- | --- | --- | --- | --- |
| `kind` | sabit metin | Z / — | — | JSON'da `routine_claim`. Python tipi üzerinden üretilir. |
| `task_id` | ID | Z / — | — | Claim'in mantıksal görevi. |
| `owner_node_id` | ID | Z / — | — | Yerel claim kimliğinin kapsamını belirleyen düğüm. |
| `claim_id` | ID | Z / — | — | `(task_id, owner_node_id, claim_id)` ile çözülen claim. |

### `CriticalAuthorizationRef`

**Kategori ve senkronizasyon.** Kritik yetki referansı. Olay veya bağlı kayıt
içinde taşınır. Koordinasyon katmanı dış yetki kaydını ve sahibini çözer.

| Alan | Tip | Zorunluluk / null / varsayılan | Birim | Kimlik kapsamı, anlam ve doğrulama |
| --- | --- | --- | --- | --- |
| `kind` | sabit metin | Z / — | — | JSON'da `critical_authorization`. Python tipi üzerinden üretilir. |
| `task_id` | ID | Z / — | — | Kritik kaydın görevi. |
| `authorization_id` | ID | Z / — | — | `(task_id, authorization_id)` ile çözülen yetki kaydı. |

### `RoutineOwnershipClaim`

**Kategori ve senkronizasyon.** Rutin sahiplik iddiası. Grant ve transfer
olaylarında tutulur. Yerel claim geçmişi ve girişim bağlantısı çalışma
zamanında çözümlenir.

| Alan | Tip | Zorunluluk / null / varsayılan | Birim | Kimlik kapsamı, anlam ve doğrulama |
| --- | --- | --- | --- | --- |
| `claim_id` | ID | Z / — | — | Görev ve sahip düğüm kapsamında claim kimliği. |
| `task_id` | ID | Z / — | — | Sahiplik iddiasının görevi. |
| `owner_node_id` | ID | Z / — | — | İddiayı taşıyan sahip düğüm. |
| `execution_id` | ID | İ, N / `null` | — | Biliniyorsa bu claim'e bağlanan görev içi girişim. |
| `predecessor_claim` | `RoutineClaimRef` | İ, N / `null` | — | Önceki aynı görev claim'i. Grant'te boş, transferde zorunlu ve ayrı kayıt olmalı. |

### `CriticalOwnershipEvidence`

**Kategori ve senkronizasyon.** Kritik sahiplik kaydı. Yetki olay günlüğünde
taşınır. Koordinasyon, üyelik ve quorum kanıtını, güncel sahipliği ve token
monotonluğunu doğrular. Fencing sonuç ve kaynak sınırlarında uygulanır.

| Alan | Tip | Zorunluluk / null / varsayılan | Birim | Kimlik kapsamı, anlam ve doğrulama |
| --- | --- | --- | --- | --- |
| `authorization_id` | ID | Z / — | — | Kritik kaydın görev içi kimliği. |
| `task_id` | ID | Z / — | — | Yetki kaydının mantıksal görevi. |
| `owner_node_id` | ID | Z / — | — | Kritik kayıtta bildirilen sahip. Çıktıdaki çalışanla karşılaştırılabilir. |
| `membership_configuration_id` | ID | Z / — | — | Quorum üyelik yapılandırmasının referansı. |
| `fencing_token` | int | Z / — | sayaç | Kritik görev sahipliği için pozitif token. Artış yetkili geçmişte denetlenir. |
| `scope` | `CriticalOwnershipScope` | Z / — | — | İlk sahiplik veya devir. Olay türüyle uyumlu olmalı. |
| `quorum_decision_ref` | `QuorumDecisionRef` | Z / — | — | Dış doğrulanabilir quorum kararına başvuru. |
| `predecessor_authorization` | `CriticalAuthorizationRef` | İ, N / `null` | — | Grant'te boş. Transferde zorunlu, aynı görevde farklı kayıt. |

### `QuorumDecisionRef`

**Kategori ve senkronizasyon.** Yetki olayına yardımcı dış referans. Quorum
kararı ve kanıtı kendi koordinasyon sözleşmesiyle yönetilir.

| Alan | Tip | Zorunluluk / null / varsayılan | Birim | Kimlik kapsamı, anlam ve doğrulama |
| --- | --- | --- | --- | --- |
| `decision_id` | ID | Z / — | — | Dış quorum kaydının opak kimliği. Kapsam ve kanıt koordinasyonda doğrulanır. |

### `Lease`

**Kategori ve senkronizasyon.** Sahipliğe yardımcı süreli yetki kaydı.
Yenileme olay günlüğünde taşınır. Lease yönetimi süre, saat, geçmiş ve
önceki kaydın varlığını çalışma zamanında doğrular.

| Alan | Tip | Zorunluluk / null / varsayılan | Birim | Kimlik kapsamı, anlam ve doğrulama |
| --- | --- | --- | --- | --- |
| `lease_id` | ID | Z / — | — | Sahiplik bağlamındaki lease kaydı. |
| `ownership_ref` | `OwnershipReference` | Z / — | — | Lease'in ait olduğu rutin claim veya kritik yetki. |
| `issuer_node_id` | ID | Z / — | — | Lease'i veren düğüm. |
| `issued_at` | UTC | Z / — | tarih-saat | Veren düğümün bildirilen fiziksel zamanı. |
| `duration_ms` | int | Z / — | ms | Bildirilen lease süresi, pozitif. |
| `predecessor_lease_id` | ID | İ, N / `null` | — | Önceki farklı lease. `lease_renewed` payload'ında zorunlu. |

### `ResultAcceptance`

**Kategori ve senkronizasyon.** Yetki olayı payload'ı. Kabul geçmişi görev
başına tekilleştirilir. Çalışma zamanı yetkiyi, gerçek bütünlüğü ve çıktı
eşleşmesini değerlendirir.

| Alan | Tip | Zorunluluk / null / varsayılan | Birim | Kimlik kapsamı, anlam ve doğrulama |
| --- | --- | --- | --- | --- |
| `execution_id` | ID | Z / — | — | Olayın görevindeki kabul edilen girişim. |
| `output_manifest_id` | ID | Z / — | — | Olayın `task_id` alanıyla çıktı paketini çözen opak kimlik. **H1** kabul edilen benzersiz görevin takibi. |
| `ownership_ref` | `OwnershipReference` | Z / — | — | Görev güvenlik sınıfıyla ve bildirilen paketle eşleşen sahiplik referansı. |

### `CancellationRequest`

**Kategori ve senkronizasyon.** Yetki katmanına iptal isteği. Çalışma zamanı
isteyen düğümü ve iptal koşullarını denetler.

| Alan | Tip | Zorunluluk / null / varsayılan | Birim | Kimlik kapsamı, anlam ve doğrulama |
| --- | --- | --- | --- | --- |
| `request_id` | ID | Z / — | — | İptal isteği kimliği. Onay bu kimliğe başvurur. |
| `task_id` | ID | Z / — | — | İptali istenen mantıksal görev. |
| `requester_node_id` | ID | Z / — | — | İstekte bulunan düğüm. |
| `requested_at` | UTC | Z / — | tarih-saat | Çağıranın bildirdiği istek zamanı. |

### `CancellationConfirmation`

**Kategori ve senkronizasyon.** İptal onayı payload'ı. Olay günlüğünde
tutulur. Geçerli onay ve girişimin güvenli durdurulması çalışma zamanındadır.

| Alan | Tip | Zorunluluk / null / varsayılan | Birim | Kimlik kapsamı, anlam ve doğrulama |
| --- | --- | --- | --- | --- |
| `request_id` | ID | Z / — | — | Olayın görevine ait iptal isteğinin referansı. |
| `ownership_ref` | `OwnershipReference` | İ, N / `null` | — | Varsa olayın görev ve güvenlik sınıfıyla eşleşen sahiplik kaydı. |

`OwnershipReference` kapalı `RoutineClaimRef` veya
`CriticalAuthorizationRef` birliğidir. `AuthorityPayload`, olay türüne göre
`RoutineOwnershipClaim`, `CriticalOwnershipEvidence`, `OwnershipReference`,
`Lease`, `ResultAcceptance` veya `CancellationConfirmation` alır. Bu
birliklerin ayrı alanı, birimi veya varsayılanı yoktur. Yetki kategorisindeki
kayıtla birlikte taşınır ve çalışma zamanında çözümlenir.

## Görev girdileri

### `InputRequirementRef`

**Kategori ve senkronizasyon.** Girdi tanımına yardımcı statik referans.
Görev tanımıyla taşınır. Girdi çözümleyicisi hash ve boyut kısıtlarını
seçilen manifestle, üretici referansını doğrudan DAG kenarıyla karşılaştırır.

| Alan | Tip | Zorunluluk / null / varsayılan | Birim | Kimlik kapsamı, anlam ve doğrulama |
| --- | --- | --- | --- | --- |
| `input_id` | ID | Z / — | — | Görev içinde benzersiz mantıksal girdi kimliği. |
| `content_hash` | SHA-256 | İ, N / `null` | — | Biliniyorsa beklenen içerik kimliği. Doğrudan veya bağımlı girdiyi kısıtlar. |
| `size_bytes` | int | İ, N / `null` | bayt | Beklenen toplam `≥ 0`. `0` boş içerik, `null` bilinmeyen. **H2**. |
| `producer_output` | `ProducerOutputRef` | İ, N / `null` | — | Varsa doğrudan önkoşulun adlandırılmış çıktısı. `null` doğrudan girdi. |

### `ProducerOutputRef`

**Kategori ve senkronizasyon.** Girdi tanımının bağımlı görev referansı.
Tanımla taşınır. Çalışma zamanı yetkili kabul edilmiş üretici paketinde
adlandırılmış çıktıyı çözer.

| Alan | Tip | Zorunluluk / null / varsayılan | Birim | Kimlik kapsamı, anlam ve doğrulama |
| --- | --- | --- | --- | --- |
| `producer_task_id` | ID | Z / — | — | Tüketicinin `dependency_task_ids` listesinde olması gereken üretici. |
| `output_id` | ID | Z / — | — | Üretici görev kapsamındaki mantıksal çıktı adı. Henüz üretilmemiş olabilir. |

### `InputBinding`

**Kategori ve senkronizasyon.** Görev girdisinin sabit içerik bağı.
Çalışma zamanı bir anahtar için bağın tekilliğini ve atomik kaydını korur.
Bağımlı girdi ancak yetki katmanının seçtiği sonuçla çözülür. Bloklar içerik
adresiyle paylaşılır.

| Alan | Tip | Zorunluluk / null / varsayılan | Birim | Kimlik kapsamı, anlam ve doğrulama |
| --- | --- | --- | --- | --- |
| `task_id` | ID | Z / — | — | Girdiyi tüketen mantıksal görev. |
| `input_id` | ID | Z / — | — | `(task_id, input_id)` bağ anahtarının görev içi bileşeni. |
| `content_hash` | SHA-256 | Z / — | — | Seçilen ham içerik. Aynı bağ görevin yeni girişimlerinde korunur. **H1/H2** içerik sürümü. |
| `producer_output_manifest_id` | ID | İ, N / `null` | — | Üretici görev kapsamında seçilen paketin opak kimliği. Doğrudan girdide boş. |

### `NodeContentAvailability`

**Kategori ve senkronizasyon.** Görev girdisindeki içerik ve düğüm gözlemi.
Bir hedef ve düzen kapsamındaki raporlar seçilir. Çalışma zamanı gözlemin
kaynağını, güncelliğini ve gerçek yerel erişimi doğrular. Tahliye ve yeniden
başlatma sonrası mevcut veri azalabilir. **H1/H2** erişilebilirlik girdisi.

| Alan | Tip | Zorunluluk / null / varsayılan | Birim | Kimlik kapsamı, anlam ve doğrulama |
| --- | --- | --- | --- | --- |
| `node_id` | ID | Z / — | — | Yerel erişimi bildiren düğüm, değerlendirmede hedefle eşleşir. |
| `manifest` | `ContentManifest` | Z / — | — | İçerik ve düzen için tam sıralı kayıt. V1 iç içe nesne olarak taşır. |
| `verified_chunk_hashes` | SHA-256 dizisi | Z / — | — | Manifestte hash ve boyutuyla mevcut olduğu bildirilen benzersiz parçalar. Sıralı yazılır; izin verilen üyeler tam manifestten denetlenir. |
| `content_verified` | bool | Z / — | — | Tam ham içeriğin SHA-256 doğrulaması bildirildi mi. `true` bütün parçalarla tutarlı olmalı. |
| `observed_at` | UTC | Z / — | tarih-saat | Kaynak gözlem zamanı. **H2** gözlem girdisi; temas sırasını deney saati belirler. |
| `source_incarnation_id` | ID | Z / — | — | Gözlemci süreç örneği. Yeniden başlatma ayrı örnek oluşturur. |
| `source_revision` | int | Z / — | sayaç | `(node_id, content_hash, chunk_size_bytes, source_incarnation_id)` akışında `≥ 0`. |

### `InputReadiness`

**Kategori ve senkronizasyon.** Görev girdisinden türetilen yerel tanı.
Yetki veya senkronizasyon kaydı olarak kullanılması yerine kaynak girdi bağı,
manifest ve gözlem üzerinden yeniden hesaplanır. **H1/H2** veri hazırlığı
ve aktarım tahmini girdisi. Bilinmeyen üç durumda ölçüm alanları boş veya
`null`, bilinen dört durumda sayısal değer ve konum dizileri zorunludur.

| Alan | Tip | Zorunluluk / null / varsayılan | Birim | Kimlik kapsamı, anlam ve doğrulama |
| --- | --- | --- | --- | --- |
| `node_id` | ID | Z / — | — | Değerlendirilen hedef düğüm. |
| `task_id` | ID | Z / — | — | Tüketici mantıksal görev. |
| `input_id` | ID | Z / — | — | Görev kapsamındaki girdi. |
| `chunk_size_bytes` | int | Z / — | bayt | Değerlendirmenin pozitif protokol parça boyutu. |
| `status` | `InputReadinessStatus` | Z / — | — | Yedi hazırlık durumundan biri. |
| `manifest` | `ContentManifest` | İ, N / `null` | — | Seçilen tam manifest. İlk iki durumda boş, diğerlerinde zorunlu. |
| `observation` | `NodeContentAvailability` | İ, N / `null` | — | Değerlendirilen düğüm gözlemi. Bilinen dört durumda zorunlu. |
| `verified_chunk_positions` | int dizisi | İ, N / `null` | konum | Seçilen manifestin sıfır tabanlı doğrulanmış konumları. Biliniyorsa tekrarsız ve `≥ 0`. |
| `missing_chunk_positions` | int dizisi | İ, N / `null` | konum | Seçilen manifestin sıfır tabanlı eksik konumları. Biliniyorsa tekrarsız ve `≥ 0`. |
| `available_verified_bytes` | int | İ, N / `null` | bayt | Doğrulanmış konumların mantıksal toplamı `≥ 0`. |
| `missing_logical_bytes` | int | İ, N / `null` | bayt | Eksik konumların mantıksal toplamı `≥ 0`. Sıfır değerinde bile tam doğrulama bekleyebilir. |

## Görev çıktıları

### `OutputManifest`

**Kategori ve senkronizasyon.** Çıktı paketi bildirimi. İçerikler bloklar
üzerinden eşitlenir. Çalışma zamanı paket kimliği çakışmasını, girişimle
eşleşmeyi, yetki ve geçerli sonucu ayrıca çözer.

| Alan | Tip | Zorunluluk / null / varsayılan | Birim | Kimlik kapsamı, anlam ve doğrulama |
| --- | --- | --- | --- | --- |
| `output_manifest_id` | ID | Z / — | — | Görev kapsamında opak paket kimliği. |
| `task_id` | ID | Z / — | — | Çıktının mantıksal görevi. `(task_id, output_manifest_id)` paket anahtarı. |
| `execution_id` | ID | Z / — | — | Paketi bildiren görev içi girişim. Yürütme gözlemi ve kabul olayıyla eşleşir. |
| `worker_node_id` | ID | Z / — | — | Girişimin çalışanı. Rutin claim'de sahip düğümle, kritik yetkide çözümlenmiş kayıtla karşılaştırılır. |
| `ownership_ref` | `OwnershipReference` | Z / — | — | Paketin görevine ait tipli sahiplik referansı. |
| `outputs` | `OutputEntry[]` | Z / — | — | Adlandırılmış çıktılar. `output_id` paket içinde benzersiz, Python kurucusu buna göre sıralar. Veri çıktısı yoksa açık `[]`. |

### `OutputEntry`

**Kategori ve senkronizasyon.** Çıktı paketinin parçası. Paketle taşınır.
Çalışma zamanı seçilen hash için manifesti ve gerçek baytları çözer.

| Alan | Tip | Zorunluluk / null / varsayılan | Birim | Kimlik kapsamı, anlam ve doğrulama |
| --- | --- | --- | --- | --- |
| `output_id` | ID | Z / — | — | Üretici görev ve paket kapsamındaki mantıksal çıktı adı. |
| `content_hash` | SHA-256 | Z / — | — | Çıktının ham içeriği. Başka girişim ve görevler de aynı içeriği kullanabilir. |

## Girdi ve çıktının ortak içerik kayıtları

### `ContentManifest`

**Kategori ve senkronizasyon.** Girdi ve çıktı için ortak içerik adresleme.
Sıralı manifest ve ham bloklar ayrı çözülür. Çalışma zamanı seçilen düzenin
ve manifest kaydının güvenilirliğini, çakışmaları ve gerçek bütünlüğü denetler.

| Alan | Tip | Zorunluluk / null / varsayılan | Birim | Kimlik kapsamı, anlam ve doğrulama |
| --- | --- | --- | --- | --- |
| `content_hash` | SHA-256 | Z / — | — | Sıralı ham baytların SHA-256 özeti. Düzen, görev ve girişimden bağımsız içerik kimliği. |
| `size_bytes` | int | Z / — | bayt | Toplam ham boyut `≥ 0`. Parça toplamı eşleşir. `0` için boş veri hash'i ve boş dizisi gerekir. **H2**. |
| `chunks` | `ChunkDescriptor[]` | Z / — | — | Anlamlı konum sırası. Aynı hash aynı boyutta birden çok konumda bulunabilir. **H2**. |
| `chunk_size_bytes` | int | Z / — | bayt | Sabit nominal parça boyutu, pozitif. Python pilot varsayılanı `65536`; JSON'da açık verilmelidir. |

### `ChunkDescriptor`

**Kategori ve senkronizasyon.** Girdi ve çıktı için ortak parça tanımı.
Manifestle taşınır. Aktarım katmanı gerçek hash ve boyutu doğrular, fiziksel
yükü bir hedefte eşdeğer parçalar üzerinden tahmin edebilir.

| Alan | Tip | Zorunluluk / null / varsayılan | Birim | Kimlik kapsamı, anlam ve doğrulama |
| --- | --- | --- | --- | --- |
| `chunk_hash` | SHA-256 | Z / — | — | Ham parçanın konumdan bağımsız özeti. Fiziksel tekilleştirmede boyutla birlikte kullanılır. |
| `size_bytes` | int | Z / — | bayt | Parçanın pozitif ham boyutu. Son parça nominal boyuttan kısa olabilir. **H2**. |

## Enum değerleri ve türetilen alanlar

Enum'ların tipi metindir ve kendi başlarına varsayılan veya fiziksel birim
taşımazlar. Kaydın alanı yokluk ve varsayılanı belirler. Enum değerleri ilgili
kayıtla birlikte taşınır; sıralama, yetki veya güncellik değerden çıkarılmaz.

| Enum | JSON değerleri | Kapsam |
| --- | --- | --- |
| `TaskStatus` | `created`, `assigned`, `running`, `completed`, `cancelled` | Mantıksal görev gözlemi ve yerel geçiş kuralları. |
| `TransitionIntent` | `normal`, `cancel`, `reassign` | Yerel geçiş yordamına verilen niyet. Yordamın varsayılanı `normal`. |
| `TaskSecurityClass` | `routine`, `critical` | Görev ve yetki sınıfı. |
| `TaskTransferability` | `restart`, `checkpoint`, `non_transferable` | Görev devir politikası. |
| `ExecutionStatus` | `pending`, `running`, `succeeded`, `failed`, `cancelled` | Girişim gözlemi. |
| `AuthorityEventType` | `ownership_granted`, `ownership_transferred`, `lease_renewed`, `ownership_released`, `ownership_revoked`, `result_accepted`, `cancellation_confirmed` | Yetki olayı ve payload kapsamı. |
| `CriticalOwnershipScope` | `grant_ownership`, `transfer_ownership` | Kritik yetki kaydının ilk sahiplik veya devir kapsamı. |
| `InputReadinessStatus` | `unresolved_input`, `manifest_unknown`, `observation_unknown`, `no_verified_chunks`, `partial`, `awaiting_content_verification`, `verified` | Yerel girdi hazırlığı. İlk üç değer sırasıyla bağ, manifest ve gözlem yokluğunu ayırır. |

| Türetilen değer | Tip ve hesap | Kapsam |
| --- | --- | --- |
| `ContentManifest.layout_key` | `(SHA-256, int)` | İçerik hash'i ve pozitif nominal chunk boyutu. |
| `InputBinding.binding_key` | `(ID, ID)` | Tüketici görevi ve girdi kimliği. |
| `OutputManifest.manifest_key` | `(ID, ID)` | Görev ve opak çıktı manifesti kimliği. |
| `NodeContentAvailability.content_hash` | SHA-256 | Gözlemdeki tam manifestin hash'i. |
| `NodeContentAvailability.source_stream_key` | `(ID, SHA-256, int, ID)` | Düğüm, içerik, chunk boyutu ve süreç örneği. |
| `InputReadiness.data_ready` | `bool` veya `None` | Bilinmiyorsa `None`, `verified` ise `True`, diğer bilinen durumlarda `False`. |
| `estimate_transfer_bytes` sonucu | `int` veya `None`, bayt | Bir hedef düğüm için eksik `(chunk_hash, size_bytes)` çiftlerinin tekilleştirilmiş toplamı. Bilinmeyen ölçüm toplamı `None` yapar. **H2**. |

## Hipotezler ve sonraki iş paketleri

| Başlık | G-1.2 veri girdisi | Sonraki sorumluluk |
| --- | --- | --- |
| **H1 · Görev atama** | Görev kimliği, öncelik, kaynak gereksinimleri, girişim kimliği ve durumu, girdi hazırlığı ve eksik bayt, geçerli sonuçla ilişkilendirilebilen kabul referansı. | İP4 ve İP6 kaynak ve kopma riskini ölçer, aynı izlerde statik/açgözlü karşılaştırmayı yürütür. Deney katmanı sunulan görevler içindeki benzersiz tamamlanma oranını ve ek ölçümleri toplar. |
| **H2 · Veri aktarım sırası** | Girdi bağları, son teslim zamanı, hash, konum ve bayt bilgisi ile yerel girdi hazırlığı. | İP3, İP4 ve İP6 temas sınırlarını, aktarım politikasını, gerçek ağ trafiğini ve temas içinde tüm girdileri hazır hâle gelen görev oranını ölçer. Mantıksal bayt ve fiziksel yük tahmini ayrı tutulur. |
| **H3 · Güvenli yeniden bağlantı** | Bu sözleşmede oturum, handshake, sertifika iptali veya güvenli uygulama verisine geçiş süresi alanı tanımlı değildir. İçerik aktarımı hazır oturum üzerinden yürütülebilir. | İP5 ve İP6 aynı güvenlik ve bağlantı koşullarında tam el sıkışma ile oturum sürdürmeyi ölçer. PQC, PKI ve CRL telemetrisi güvenli iletişim katmanına aittir. |

Yetkili sonuç tekilleştirmesi ve güvenli devir İP2'de, olay günlüğü ve
δ-CRDT/blok eşitleme İP3'te uygulanır. Kaynak örneği bağlamı, taşıyıcı mesaj
kimliği, imza ve yeniden oynatma politikası bu ailelerin seçtiği zarf
sözleşmelerinde tanımlanır.
[TÜBİTAK proje önerisi, §2.3–2.7](<../../TUBITAK_2209A_Edge_Proje_Onerisi (2).docx>)

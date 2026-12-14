# G-1.3 iş yükü sözleşmesi

Şema sürümü: `g13.v1`.

Şema: `schemas/workloads/g1.3.schema.json`. Örnekler: `examples/workloads/`.
Plan zarfı `schema_version`, `workload_id`, `seed`, `source`, `config`, `tasks`
alanlarından oluşur. Runtime durum, sahiplik, completion veya execution ID
planın parçası değildir. Her task kaydı üç bölüm taşır:

| Bölüm | İçerik / birim |
| --- | --- |
| `definition` | Mevcut TaskDefinition'ın JSON karşılığı. task_id, task_type, security_class, transferability, priority, created_at, dependency_task_ids ve resource_requirements. |
| `definition.resource_requirements.min_cpu_millicores` | 1000 = 1 CPU kapasitesi. İşçi sayısı veya CPU work değildir. |
| `definition.resource_requirements.min_ram_bytes` | VM payload + 128 MiB başlangıç headroom'u; bayt cinsinden deney gereksinimi. Fiziksel cihazda yeniden kalibre edilmeli. |
| `definition.resource_requirements.estimated_compute_ms` | Kalibre edilmiş hedef sürenin ms karşılığı; gerçek ölçüm değildir. |
| `benchmark.configured_cpu_work` | WfBench 1.6'nın iş miktarı, birimsiz pozitif tamsayı. |
| `benchmark.configured_memory_mib` | Gerçek VM payload hedefi, MiB. CLI'ya decimal MB dönüşümüyle gönderilir: MiB×2²⁰/10⁶. |
| `benchmark.target_duration_seconds` | Özgün task penceresinden ölçeklenip kalibrasyon aralığına alınan hedef. |
| `benchmark.percent_cpu` | WfBench'in on işçisinin CPU/VM bölüşümü; varsayılan 0.9 → 9 CPU + 1 VM. Kota değildir. |
| `trace` | Özgün task/job kimliği, parent'lar, original_duration_seconds, start_time (trace göreli arrival), instance_num, plan_cpu ve plan_mem_normalized; sentetik planlarda yalnız gerçekten bilinen alanlar. |

`source.kind`: `alibaba-v2018`, `offline-fixture` veya `synthetic`.
Örnekler gerçek veri türeviyse arşiv SHA-256, job kimliği, motif çoğaltma
açıklaması ve sentetik eklenen alanların listesi taşır. `created_at` sabit
sentetik replay epoch'udur; Alibaba'nın gerçek duvar zamanı değildir.
Öncelik seed ile üretilir. CPU/RAM profili, güvenlik sınıfı ve devredilebilirlik
trace'den çıkarılmaz. Pilot yalnız routine/restart işler yürütür; checkpoint
ve kritik sahiplik desteği iddia edilmez. I/O boyut/konum bilinmiyorsa alanlar
uydurulmaz ve ortak modelin input_refs varsayılanı boş kalır. Bu pilot gerçek
girdi/çıktı aktarımı ölçmez.

`task_definitions(plan)` doğrudan mevcut sınıfları kurar ve tam snapshot'ı
mevcut dependency validator ile doğrular. JSON Schema şekil/tip doğrular;
çevrim ve eksik parent gibi ilişkisel kontroller Python tarafındadır.
`ready_tasks` yalnız saf bir yardımcıdır; runtime tamamlanma kanıtını çağıran
sağlar.

Canonical encoding: sıralı JSON anahtarları, ASCII escaping, virgül/iki nokta
ayraçları, NaN/Infinity yasak. `fingerprint` bu baytların SHA-256'sıdır;
dosyanın pretty-print/newline farkları plan hash'ini değiştirmez. Array sırası
korunur. Bu sürümlü plan codec'i RFC 8785/JCS veya CRDT canonical codec'i
iddiası taşımaz. Aynı Python/şema sürümü, seed, kaynak ve kalibrasyon girdisi
aynı planı üretir; yeniden ölçülen kalibrasyon doğal olarak yeni plan üretir.

`workload_id` okunabilir aile etiketidir; farklı profil/konfigürasyonlar aynı
etiketi kullanabilir. Kesin plan kimliği fingerprint'tir. Deney ve atama
karşılaştırmalarında workload_id tek başına eşitlik kanıtı olarak kullanılmaz.

Şema dosya adları G-1.3 görev kimliğine uyarlanmıştır. `$id` URI değerleri ve
`g13.v1` / `g13.trace.v1` sürüm kimlikleri korunur. Eski dosya yollarının
güncel karşılıkları `schemas/workloads/schema_locations.json` içindedir.
Bu tablo, eski yolları içeren tarihsel manifestleri okumak için kullanılır;
ölçüm kanıtları ve fingerprint içeren manifestler yeniden yazılmaz.

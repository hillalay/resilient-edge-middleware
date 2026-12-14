# Hilal ve Sıla için entegrasyon

Hazır giriş: `examples/workloads/dag_alibaba_sample.json` veya
`independent_small.json`. Risk 1 için `risk1_fallback.json`. Dosyayı bir kez
seçip fingerprint'ini deney manifestine yazın; bütün atama yöntemleri aynı
dosyayı kullansın. Yerel kaynak ölçümünü planın içine yazmayın.

```python
import json
from pathlib import Path
from edge_middleware.workloads.plan import (
    fingerprint,
    ready_tasks,
    task_definitions,
    validate,
)

plan = json.loads(Path("examples/workloads/dag_alibaba_sample.json").read_text())
definitions = validate(plan)  # Mevcut immutable TaskDefinition nesneleri.
by_id = {task.task_id: task for task in definitions}
print(fingerprint(plan))

accepted_task_ids = set()  # Uygulamanızın gerçekten kabul ettiği sonuçlardan.
for task_id in ready_tasks(plan, accepted_task_ids):
    task = by_id[task_id]
    cpu_millicores = task.resource_requirements.min_cpu_millicores
    ram_bytes = task.resource_requirements.min_ram_bytes
    duration_ms = task.resource_requirements.estimated_compute_ms
    # Mevcut uygunluk/atama katmanınıza task verin.
```

Kimlik eşleştirmesi exact string'dir. `replica-0/j_58874/1` gibi bir kimliği
yerel `1`'e kırpmayın; job ve replica izolasyonu kaybolur. Dependency listesi
aynı global kimlikleri taşır. Seed 42 üretimdeki sentetik seçimleri sabitler;
replay sırasında yeni random seçim yapılmaz. Trace örneklemi ve kalibrasyon
değişirse yeni fingerprint beklenir.

Ortak model JSON'unun kısaltılmış görünümü (tam örnek dosyalar şemaya uyar):

```json
{
  "task_id": "replica-0/j_58874/1",
  "task_type": "wfbench.cpu-memory",
  "security_class": "routine",
  "transferability": "restart",
  "dependency_task_ids": [],
  "resource_requirements": {
    "min_cpu_millicores": 500,
    "min_ram_bytes": 234881024,
    "estimated_compute_ms": 2000,
    "required_capabilities": ["linux", "wfbench-1.6"]
  }
}
```

CPU millicore, RAM byte, süre ms'dir. Benchmark payload alanı ise MiB ve
WfBench work birimini kullanır. `plan_mem_normalized` RAM byte değildir.
Özgün `trace.start_time` varsa Alibaba başlangıcına göre saniyedir; duvar
zamanı veya runtime status değildir. Bu pilot arrival takvimini gerçek zamanlı
oynatmaz; görevleri hazır oldukça seri başlatır.

PR #5 gerçek sözleşmesiyle örnek: `RoutineAssignmentEngine.assign_initial`
çağrısına `TaskDefinition` ve uygunluğu çağıranca doğrulanmış `LocalBid`
nesneleri verilir. Başlatma `RoutineClaimRef` kullanır. Ek bir atama adapter'ı
veya kopya Task modeli gerekmez. `tests/workloads/test_routine_contract.py`
bu API ile gerçek nesneleri test eder; PR main'de yokken açıkça skip olur.
Üretim motoru ayrı branch'ten otomatik import veya merge edilmez.

Sıla'nın PR #4'ü belge incelemesidir; yeni runtime API sağlamaz. İş yükü
fingerprint'i CRDT/AuthorityEvent canonical kayıt özeti yerine kullanılmaz.
Paneldeki gerçek bağımlı görevlerle eşleştirme:

| Görev | G-1.3 girdisi | Ekip üyesinde kalan iş |
| --- | --- | --- |
| G-1.3a / Sıla | G-1.3 iş yükü şeması (`g13.v1`), yedi örnek, trace_summary ve ölçüm kanıtı | İş yükü schema/veri kalitesi çapraz incelemesi. |
| G-1.4a / Hilal | pilot_methodology, aynı plan hash'leri, birimler ve önceden dondurulmuş fallback | Algoritma karşılaştırma varsayımlarının mimari/veri sözleşmesi incelemesi. |
| G-1.5 / Sıla | G-1.3 dataset adayı (`g13.trace.v1`), manifest, JSONL kayıtları, dışlama nedenleri, kaynak ve dosya SHA-256'ları | Bağımsız veri kalite kapısı ve sürümlü validated dataset onayı. |
| G-1.5b / Hilal | Ortak TaskDefinition/ResourceRequirements export'u ve izole RoutineAssignmentEngine kanıtı | Domain/task-state veri kurallarının kabul testleri. |

Sürümlü dataset adayını hazırlamak için:

```sh
.venv/bin/python experiments/g13/export_dataset.py results/g13/trace-analysis-final.json --output results/g13/datasets/g13.trace.v1-final
```

Dizin mevcutsa üstüne yazılmaz. `tasks.jsonl` (12.794 kayıt), `jobs.jsonl`
(3.491 kayıt), `cleaning_decisions.json` ve `manifest.json` üretilir.
`schemas/workloads/trace-task.g1.3.schema.json` kayıt şeklini; manifest sürümü,
birimleri, kaynak/seçim yöntemini ve dosya hash'lerini tanımlar. End time,
korunan start_time + duration ile geri oluşturulur. JSONL sırası kararlıdır.
Dosyalar büyük olduğundan Git dışında tutulur; küçük manifest kanıtı
`evidence/dataset_candidate_manifest.json` içindedir. Tarihsel manifestteki
`record_schema` yolu, `schemas/workloads/schema_locations.json` eşlemesiyle
güncel dosyaya çözülür; yeni export doğrudan güncel yolu yazar. Bu paket
`candidate-awaiting-G1.5`, `quality_gate_approved=false` olarak etiketlidir.
G-1.3 ön filtreleri ekip kalite kapısının yerine geçmez. Sıla'nın schema,
eksik/duplicate, birim, zaman, DAG, referans ve hash kontrolleri ile verdiği
onay olmadan validated olarak yeniden adlandırılmamalıdır.

Dataset manifest fingerprint'i bu aday paketin dosya/sürüm bütünlüğünü,
workload fingerprint'i çalıştırılacak görev planını tanımlar. İkisi de CRDT
kayıt hash'i veya AuthorityEvent digest'i değildir.

Bilinen sınırlar: seri replay, routine/restart, CPU+VM benchmark. Gerçek I/O
aktarımı, checkpoint, kritik görev yetkisi, fiziksel edge, paralel scheduler,
H1 yöntem karşılaştırması bu teslimde uygulanmış değildir.

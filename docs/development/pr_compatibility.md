# Açık PR'larla uyumluluk

14 Aralık 2026 tarihinde GitHub içerikleri okundu. Branch'lere push veya PR
yorumu yapılmadı. G-1.3 kodu infrastructure branch'inde bulunmuyor.

PR #4 (`ef54c6e`) yalnız 44 satırlık inceleme dokümanı ekliyor. Python API,
şema veya dependency değişikliği yok; yeni Python kalite kapsamına dosya
eklemiyor. Belgedeki incarnation/canonical-state önerileri bu altyapı
çalışmasında domain değişikliği olarak uygulanmadı.

PR #5 (`a654527`) gerçek detached git worktree üzerinde incelendi. Infrastructure
pyproject'i ve mevcut task_io.py için davranış değiştirmeyen yerel union
annotation düzeltmesi bu **geçici** worktree'ye uygulandı. Motorun veya
arkadaşın branch'inin kaynakları değiştirilmedi. Mypy sonuçları:

| Öncelik | Konum | Bulgu |
| --- | --- | --- |
| P2 | src/edge_middleware/routine_assignment.py:385 | `accepted` daha önce `_AcceptedResult | None` olarak kullanılmış; burada `RoutineResultDecision` atanması tip uyuşmazlığı oluşturuyor. |
| P2 | src/edge_middleware/routine_assignment.py:389 | Aynı değişkenin çıkarılan tipinden dolayı `_AcceptedResult` kurucusunun `decision` argümanı uyuşmuyor. |
| P2 | src/edge_middleware/routine_assignment.py:391 | Aynı sebeple dönüş tipi uyuşmuyor. |

Bu üç tanı aynı yerel değişken adının farklı amaçla tekrar kullanımından
kaynaklanıyor; kanıtlanmış runtime başarısızlığı olarak sunulmaz. Öneri:
385'teki yeni `RoutineResultDecision` için `decision` gibi ayrı bir yerel ad
kullanıp 389/391 referanslarını güncellemek. Düzeltme PR sahibinin çalışmasına
aittir; bu branch'te merge edilmemiş motor kopyalanmadı.

Ruff iki I001 bildiriyor: motor ve yeni test dosyasının import sırası.
Aynı iki dosyada 100 karakter Ruff format farkı var. Yeni kalite kapısı bu
dosyalar PR içinde yeni olduğundan **başarısız olur**; gizlenmez veya
istisnaya alınmaz. Hilal bu iki dosyayı formatlayıp yerel değişken tipini
düzelttikten sonra PR #5, infrastructure CI'ı ile tekrar doğrulanmalıdır.

G-1.3'ün TaskDefinition adapter'ı aynı worktree üzerinde gerçek
`RoutineAssignmentEngine.assign_initial/start_execution` çağrılarıyla test
edildi. Bu runtime entegrasyonunun geçmesi, yukarıdaki statik type/lint
tanılarını ortadan kaldırmaz.

Önerilen sıra: infrastructure PR'ı, ardından gerekli küçük sahip düzeltmeleriyle
PR #5 ve bağımsız G-1.3 PR'ı. PR #4 belge-only olduğu için bağımsız ilerleyebilir.
G-1.3 ile altyapı birleştirilirken iki Makefile'ın hedefleri birleştirilmelidir;
pytest'in ortak ayarları korunmalı, G-1.3 runtime ölçümleri standart CI'a
eklenmemelidir. Her iki branch `main@961867c` tabanlıdır.

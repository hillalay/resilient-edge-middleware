# G-1.3 repository ve prototip incelemesi

İnceleme tarihi: 14 Aralık 2026. Base: `main`, `961867c`. Remote:
`hillalay/resilient-edge-middleware`; varsayılan branch `main`.
Başlangıçta yalnız izlenmeyen `.DS_Store` vardı; korunmuştur. AGENTS.md,
CONTRIBUTING, CI, formatter veya type-check yapılandırması bulunmadı.
`pyproject.toml` pytest için `src` yolunu tanımlar. Python 3.12 sanal ortamında
baseline **694 passed** (1.28 s). İlk sistem Python denemesinde pytest yoktu;
requirements-dev.txt kurulunca baseline başarılı oldu. Kök Dockerfile ve
compose.yaml boş; G-1.1 deneyi ayrı bir deney dizininde bulunuyor.

## PR değerlendirmesi

GitHub CLI ile gerçek PR içerikleri, diff'ler, dosya listeleri ve check rollup
okundu. Açık issue listesi boş. Draft yok. Açık PR'lar main'e yöneliyor.

| PR | Sahip / branch / durum | Kapsam, modeller, API ve G-1.3 ilişkisi |
| --- | --- | --- |
| [#1](https://github.com/hillalay/resilient-edge-middleware/pull/1) | Hilal Ay / feature/g-1.2-input-output-data-models / merged | TaskDefinition, ResourceRequirements, I/O, dependency validation ve v1 şemaları main'de mevcut. Yeni bir görev modeli yerine bunlar kullanılacak. |
| [#2](https://github.com/hillalay/resilient-edge-middleware/pull/2) | Zehra Sıla Özdizlekli / feat/g-1.1-hibrit-mimari-mesaj-protokolu / merged | Mimari, zarf ve fencing deneyi; main içeriği incelendi. İş yükü modülü fencing veya sahiplik üretmeyecek. |
| [#3](https://github.com/hillalay/resilient-edge-middleware/pull/3) | Sıla / fix/g-1.1-unsupported-event-types / merged | Olay türü doğrulaması ve S6. Mevcut 694 test baseline'ına dahil. |
| [#4](https://github.com/hillalay/resilient-edge-middleware/pull/4) | Sıla / docs/g-1.2a-senkronizasyon-incelemesi / open, ready | HEAD ef54c6e; yalnız docs/reviews/g-1.2a_senkronizasyon_incelemesi.md (44 satır). Yeni API/model yok. Incarnation, canonical kayıt ve tazelik önerileri runtime eşitleme içindir. G-1.3 fingerprint'i yalnız offline plan içindir, CRDT kayıt özeti değildir. |
| [#5](https://github.com/hillalay/resilient-edge-middleware/pull/5) | Hilal / g2-1-routine-initial-assignment / open, ready | HEAD a654527; routine_assignment.py (465 satır), tests/test_routine_assignment.py (808), task_lifecycle.md (+116). LocalBid, RoutineAssignmentEngine, assign_initial/start_execution/accept_result mevcut TaskDefinition'ı tüketiyor. Model kopyalamadan uyumluluk testi yapılabilir. |

#4 ve #5 için statusCheckRollup boş: CI geçmiştir denemez. #5 açıklamasındaki
762/762 toplam ve 68 hedef test yazar beyanıdır; bağımsız çalıştırma aşağıdaki
teslim kanıtında ayrıca raporlanır. Merge edilmemiş kod geliştirme branch'ine
alınmadı. Yeni dosyalar workloads ve experiments/g13 altında olduğundan
görünen doğrudan dosya çatışması yok. GitHub issue listesi boştu; aşağıdaki
görev kapsamları daha sonra kullanıcı tarafından panelin gerçek açıklamaları
olarak sağlandı ve kullanıcı teknik yaklaşımı onayladı.

### Bağımlı görevlerin gerçek kapsamları

| Görev / sorumlu | Gerçek gereksinim | G-1.3 teslim sınırı |
| --- | --- | --- |
| G-1.3a / Zehra Sıla Özdizlekli | İş yükü kayıtlarının schema ve veri kalite kontrolleri; G-1.3 çapraz incelemesi | Sürümlü workload şeması, örnekler, temizleme nedenleri ve ölçüm kanıtları incelemeye sunulur. İnceleme Sıla tarafından yapılmalıdır. |
| G-1.4a / Hilal Ay | Algoritma karşılaştırma varsayımlarının mimari/veri sözleşmesiyle tutarlılık incelemesi | Aynı task dizisi, seed/fingerprint, açık birimler, routine/restart kapsamı, seri replay ve algoritma öncesi fallback kararı belgelenir. |
| G-1.5 / Sıla | Schema, eksik/duplicate kayıt, birim, zaman, DAG, referans ve hash kontrollerinden geçen sürümlü validated dataset için veri kalite kapısı | Kaynak/provenance, sürümlü dataset adayı, kayıt sayıları, dışlama nedenleri, kaynak ve plan hash'leri, şema ve birim sözlüğü sağlanır. Ekip kalite kapısı G-1.3 içinde yeniden geliştirilmez; dış onay verilmeden validated iddiası kurulmaz. |
| G-1.5b / Hilal | Domain model ve task state veri kurallarının kabul testleri | Mevcut TaskDefinition/ResourceRequirements nesneleri ve izole PR #5 entegrasyon kanıtı sağlanır. Domain/state kabul testleri Hilal'in kapsamındadır; ortak modeller değiştirilmez. |

Panel, 14 Aralık 2026 tarihinde yalnız HTTP GET ile okundu; açıklamalar kullanıcı tarafından sağlanan kapsamlarla eşleşti. Küçük salt okunur kanıt `evidence/dependent_tasks.json` içindedir. Görev durumu veya kayıt güncellenmedi.
G-1.3 workload fingerprint'i offline deney planına aittir; CRDT kayıt hash'i
ve AuthorityEvent canonical digest'i ile aynı sözleşme değildir.

## Teknik bulgular ve entegrasyon kararı

P0/P1 seviyesinde kanıtlanmış bir PR hatası saptanmadı. #5
`RoutineAssignmentEngine.assign_initial` uygunluğu çağırana bırakır; iş yükü
tanımlayıcısı kaynak kullanılabilirliği veya DAG hazır olma kararıyla atama
yapmamalıdır. `start_execution` girdi bağlarını doğrular, genel DAG scheduler'ı
değildir. Benchmark'ın sıralaması yalnız yerel pilot replay içindir.

Prototip konumları, G-1.3 için sağlanan `G13.zip` arşivinin `G13/` dizinine göredir.

| Öncelik | Kanıt | Bulgu / karar |
| --- | --- | --- |
| P1 | `pilot.py:41–51` | RAM_MIB yürütme sonunda RSS eşiği; gerçek kota yok. Docker memory+swap limiti ve cgroup doğrulaması gerekli. |
| P1 | `pilot.py:20–33` | Yalnız stress-ng sürecini görmek ve üst süreç exit code'u alt işçi başarısını kanıtlamıyor. Alt CPU exit durumu ve bellek tahsisi ayrıca doğrulanmalı. |
| P2 | `generate.py:33` | groupby bitişik job varsayımı; dağınık job satırları yanlış eksik DAG üretebilir. Disk destekli job gruplama kullanılacak. |
| P2 | `generate.py:47–48` | work=9×seconds, 90–450 clamp ölçülmüş kalibrasyon değil. Kota başına ölçümlü kalibrasyon ve hata raporu eklenecek. |
| P2 | `README.md` ölçümleri | Küçük profil bellek tepesini anlamlı düşürmemiş (121.11 →120.95 MiB). RAM tahsisini ayrı azaltıp gerçek ölçümle karşılaştırmak gerekli. |
| P2 | `plan.json` | Yerel id/parents/work ortak TaskDefinition'a doğrudan uymaz. İş yükü zarfından mevcut modele adapter gerekli; kaynak birimleri millicore/byte/ms. |

Prototip dosyaları repository'ye kopyalanmadı. Kullanılabilir fikirler: resmi
SHA doğrulaması, task-name dependency çıkarımı, seed, bağımsız/DAG eşleşmesi,
seri readiness replay. 24.823 görev, 60 WfBench görevi ve 7 test **eski pilot
kanıtıdır**; yeni koşuların sonucu olarak kullanılmayacaktır. Önceki arşivde
ham trace yoktur; kaynak veri ayrı indirilip doğrulanmalıdır.


## Son entegrasyon ve P1/P2 kapatma kanıtı

Gerçek detached PR #5 worktree'sinde G-1.3 adapter ve testleriyle **830 test**
geçti. Başka branch değiştirilmedi. Atama/başlatma gerçek API ile doğrulandı.
Infrastructure kurallarıyla PR #5'te iki I001 ve iki format dosyası ile
routine_assignment.py:385/389/391'de üç mypy tanısı bulundu. Bunlar aynı yerel
`accepted` adının farklı tipler için kullanılmasından kaynaklanan P2 statik
uyuşmazlıktır; runtime başarısızlığı iddiası değildir. Ayrıntı infrastructure
branch'indeki docs/development/pr_compatibility.md dosyasındadır.

G-1.3 ve infrastructure gerçek geçici worktree'de birleştirilip .gitignore,
Makefile ve requirements-dev.txt çatışmaları yalnız o worktree'de çözüldü.
Sonuç: **765 passed, 1 skipped**, tüm 26 src/scripts dosyasında mypy temiz,
yeni/değişen 22 Python dosyasında Ruff lint/format temiz. G-1.3'ün kendi
branch'inde kalan tek mypy tanısı, infrastructure branch'inde düzeltilen
mevcut task_io.py yerel değişken annotation'ıdır; G-1.3 aynı domain düzeltmesini
kopyalamadı. Kanıt evidence/combined_*.txt dosyalarındadır.

Prototip bulguları çözüldü: gerçek CPU/RAM/swap kotaları cgroup'dan doğrulanıyor;
OOM ve timeout gerçek negatif koşularla yakalandı; alt CPU exit/iş metrikleri
ve VM tahsisi doğrulanıyor; disk destekli job gruplama ve seed'li bütün-job
örnekleme bitişiklik varsayımını kaldırıyor; ölçümlü kalibrasyon uygulanıyor;
normal/fallback gerçek cgroup RAM karşılaştırması ayrı iyileşme gösteriyor;
ortak TaskDefinition/ResourceRequirements adapter'ı millicore/byte/ms koruyor.

Başlangıç ortamı bilgisi tarihsel baseline'dır. Sonradan istenen CONTRIBUTING,
Ruff/mypy/CI/pre-commit/PR şablonu altyapısı ayrı
`chore/development-standards-and-ci` branch'inde oluşturuldu.

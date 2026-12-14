# 14 Aralık 2026 PR entegrasyon incelemesi

Başlangıç main: `961867c`. Açık PR listesi GitHub'dan yeniden okundu;
#4, #5, #6 ve #7 dışında açık PR yoktu. Her aday, o andaki güncel main ile
`/private/tmp` altındaki detached worktree'de doğrulandı. Yerel ayrıntılı
loglar, coverage ve kısa Docker çıktıları Git dışındaki
`results/merge-review-20261214/` dizinindedir.

## İnceleme ve bağımlılıklar

| PR / incelenen başlangıç HEAD | Teknik değerlendirme | Karar / bağımlılık |
| --- | --- | --- |
| #4 / `ef54c6e` | Yalnız G-1.2a inceleme belgesi; domain, schema ve runtime değişmiyor. Incarnation, kayıt özeti, tazelik ve şema sürümleme önerileri sonraki senkronizasyon işlerine girdi sağlıyor. | Önce belge entegre edildi. 694 test başarılı. |
| #6 / `68813ed` | Mevcut borcu raporlayan Ruff kapsamı, tam src/scripts mypy, iki Python sürümlü CI, opt-in benchmark ve pre-commit incelendi. task_io union annotation'ı runtime davranışını değiştirmiyor. | #4 sonrası main ile doğrulandı; 698 test / iki sürüm ve mevcut CI başarılı. |
| #5 / `a654527` | Atama seçimi, timeout/heartbeat sınırı, yeniden atama, eski girişimin kabulü, iptal/kabul yarışı, terminal durum ve idempotent manifest kararı kod/test/sözleşme üzerinden incelendi. Tek motor örneği/süreç ömrü sınırı açık; dağıtık tam bir kez kabul iddiası yok. | #6 sonrası main entegre edildi. Statik uyumluluk düzeltmesi `3e4f296`; 766 test / iki sürüm, 68 hedef test ve push/PR CI başarılı. |
| #7 / `4c20ba6` | Alibaba bütün-job örneklemesi ve disk gruplama, DAG denetimleri, ortak modeller, gerçek cgroup kotası, WfBench alt işçi kanıtları, fallback ve provenance ayrımı incelendi. Ham veri ve yedekler teslim diff'ine eklenmedi. | #5 sonrası main `ccbf47c` ile normal merge: `1d8335c`. Güncel birleşik kodun doğrulaması aşağıdadır. |

İncelenen kapsamda merge'i engelleyen kanıtlanmış bir iş mantığı hatası
saptanmadı. Ortak modeller ve millicore/byte/ms birimleri korundu. #4'ün
gelecekteki senkronizasyon bulguları bu entegrasyonda uygulanmış sayılmaz.
GitHub'da main için etkin branch kuralı listesi boştu; zorunlu review veya
koruma atlanmadı, başkasının adına approval verilmedi.

## Düzeltilen bulgular

- #5'te üç mypy tanısının ortak nedeni, `_AcceptedResult | None` için kullanılan
  `accepted` adının daha sonra `RoutineResultDecision` için tekrar kullanılmasıydı.
  İkinci yerel ad `decision` oldu. Motor ve test dosyası Ruff ile düzenlendi.
  AST karşılaştırması, bu yerel ad değişikliği dışında AST'nin korunduğunu
  doğruladı. İş mantığı ve test assertion'ları değiştirilmedi.
- G-1.3 parser'ında `sqlite3.Connection` context manager'ı işlemi yönetiyor,
  bağlantıyı kapatmıyordu. Python 3.13 ResourceWarning bulgusu üzerine açık
  `closing` kullanıldı. Başarı ve örneklem sınırı hatasında gerçek bağlantının
  kapandığını sınayan iki regresyon vakası eklendi (`a56d80f`).
- #5 main'e girdikten sonra G-1.3 rutin atama entegrasyon testinin
  `importorskip` koşulu kaldırıldı. Motor artık zorunlu import edilir;
  eksik modül test başarısızlığı oluşturur.

## Conflict çözümü

`.gitignore`, `Makefile`, `requirements-dev.txt` birleştirildi. Altyapının
Python 3.12 setup, lint/format/typecheck/test/coverage/check/audit hedefleri;
G-1.3 download/analyze/generate/validate/image/pilot/fallback/pipeline/report
hedefleri birlikte korundu. Geliştirme bağımlılıklarının ve `types-psutil`
stub'ının birleşimi kullanıldı. Cache, coverage, ham veri, sonuç ve arşiv
ignore kuralları korundu; ilk ignore kuralındaki BOM temizlendi.
Benchmark hedefleri `make -n` ile denetlendi. Normal PR CI büyük dataset veya
uzun benchmark çalıştırmıyor; manuel workflow yerinde duruyor.

## Güncel birleşik kodun yerel doğrulaması

Kaynak kontrol noktası: `a56d80f`; base `main@ccbf47c`.

| Kontrol | Sonuç |
| --- | --- |
| Python 3.12.12 tam pytest | 836 PASS, 0 skip |
| Python 3.13.3 tam pytest | 836 PASS, 0 skip, kaynak uyarısı yok |
| Python 3.13, ResourceWarning hata olarak | 836 PASS |
| Rutin motor + G-1.3 entegrasyonu | Her iki sürümde 69 PASS |
| Ruff lint / format | #7'nin 19 yeni/değişen Python dosyası temiz |
| Mypy | Tüm 27 src/scripts dosyası temiz, iki Python ortamında |
| Pre-commit | Değişen dosyalarda tüm uygulanabilir hook'lar başarılı |
| Actionlint 1.7.12 | İki workflow başarılı |
| Workload örnekleri | 7/7 geçerli; fingerprint'ler korundu |
| Tarihsel kanıtlar | files.sha256.json içindeki dosyalar doğrulandı |

Tam repository Ruff denetimi **91 eski bulgu / 20 dosya**, tüm izlenen Python
formatter denetimi **18 eski dosyada fark** bildiriyor. Bunlar başlangıç
raporundaki borçtur; yeni kapsamda bastırılan hata yoktur. Mevcut CI yeni/değişen
dosyanın tamamını denetler. Tam repository temiz olduğu iddia edilmez.

Her iki ortamda statement coverage **1593/1939 = %82,16**, branch coverage
**636/768 = %82,81**, birleşik coverage **%82,34**. Eski %97,33 ölçümü yalnız
model kapsamını içeriyordu; yeni kapsam benchmark/CLI/container modüllerini de
içerir. Gerçek Docker koşuları pytest coverage ölçümüne dahil değildir.
Mevcut coverage ayarları ve eşik politikası değiştirilmedi.

## Kısa gerçek Docker yeniden doğrulaması

Mevcut `g13-wfbench:1.6-locked` imajı
(`sha256:404de9013d8b171041ca69f717c04f2a42680f9d23596500fbccfcdf507069ee`)
ile güncel kaynak üzerinden `dag_alibaba_sample.json` ve `risk1_fallback.json`
çalıştırıldı. **2/2 workflow, 10/10 task** tamamlandı; OOM, timeout ve dependency
violation sıfır; iki konteyner de temizlendi. Bu kısa doğrulama, önceki
54/54 workflow ve 720/720 task pilotunun yerine yeni kapsamlı deney olarak
sunulmaz. Önceki %43,46 medyan RAM sonucu ve kalibrasyon kanıtı korunur.

```sh
make setup
make check
make validate-workloads
.venv/bin/python -m pytest -q -rs
.venv/bin/python -m pytest -q tests/test_routine_assignment.py tests/workloads/test_routine_contract.py
.venv/bin/python -m pytest -q -W error::ResourceWarning
make workload-pipeline
```

Son komut gerçek Docker ve büyük veri gerektirir; standart PR CI dışında
çalıştırılır. Tam eski borcu görmek için `make audit` kullanılır ve yukarıdaki
borç nedeniyle başarısızlık beklenir. GitHub CI sonucu PR'ın güncel HEAD'i ve
merge sonrası main koşusu üzerinden ayrıca izlenir; yerel sonuç CI yerine
sayılmaz.

## Akademik kabul ve ekipte kalan işler

G-1.3 kod entegrasyonu sürerken AC-25 **BLOCKED**, Sıla'nın G-1.3a çapraz
incelemesi bekliyor. Dataset `candidate-awaiting-G1.5` ve
`quality_gate_approved=false` olarak kalıyor. G-1.5 schema, eksik/duplicate,
birim, zaman, DAG, referans ve hash kapısı Sıla'ya aittir. Hilal'in G-1.4a
varsayım incelemesi ve G-1.5b domain/task-state kabul testleri tamamlanmış
sayılmadı. Fiziksel edge, H1 karşılaştırması ve dağıtık uzlaştırma sınırları
önceki pilot raporundaki haliyle geçerlidir.

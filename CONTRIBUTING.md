# Katkı rehberi

## Kurulum, Python ve virtual environment

Geliştirme tabanı Python 3.12'dir. CI 3.12 ve 3.13 üzerinde çalışacak şekilde
tanımlıdır; 3.13'ün GitHub sonucu PR'da ayrıca kontrol edilmelidir. PR #5'in
PEP 695 type alias sözdizimi nedeniyle 3.11 ve altı desteklenmez.

```sh
git clone https://github.com/hillalay/resilient-edge-middleware.git
cd resilient-edge-middleware
make setup
source .venv/bin/activate
pre-commit install
make check
```

Windows: `py -3.12 -m venv .venv`, `.venv\Scripts\Activate.ps1` ve
`python -m pip install -r requirements-dev.txt` kullanın. Make yoksa Makefile
hedeflerindeki `python` komutlarını doğrudan çalıştırın. Sanal ortamı, cache'i
ve kişisel IDE ayarlarını Git'e eklemeyin. Bağımlılık yükseltmelerini ilgili
görevden ayrı, gerekçeli değişiklikte yapın. Deney bağımlılıkları ve Linux
imajları normal geliştirme bağımlılıklarından ayrı tutulur.

## Branch ve commit standardı

Varsayılan taban `main`'dir. Örnekler: `feature/g-1.3-workload-pipeline`,
`fix/g-1.1-event-types`, `docs/g-1.2a-review`,
`chore/development-standards-and-ci`. Mevcut ekip branch adları geriye dönük
yeniden adlandırılmaz. Kapsamları ayrı branch/commit'lerde tutun.

Conventional Commits kullanın: `feat(workloads): ...`, `fix(models): ...`,
`test(contracts): ...`, `docs: ...`, `chore(ci): ...`. Breaking change için
`!` ve gövdede `BREAKING CHANGE:` açıklaması ekleyin. Commit yalnız ilgili
görevin dosyalarını içersin. Main'e doğrudan geliştirme, force push ve başka
üyenin branch'ine izinsiz müdahale yapmayın.

## Pull Request ve code review

PR şablonunu doldurun: görev/iş paketi, somut değişen davranış, teknik
yaklaşım, test ve deney kanıtı, bağımlı işler, breaking change ve sınırlamalar.
Eksik bağımlılık/çapraz inceleme varsa draft veya açık kalan checklist ile
gösterin. Merge edilmemiş PR'ı izinsiz kopyalamayın veya otomatik birleştirmeyin;
uyumluluğu geçici worktree üzerinde sınayın. İnceleyen, dosya/satır ve
tekrarlanabilir kanıtla hata önceliğini bildirsin. Kendi review'unuzu ekip
çapraz incelemesi saymayın. İlgili kişinin gerçek onayı olmadan DoD maddesini
işaretlemeyin. GitHub üzerinde kontroller çalışmadan yerel PASS'i CI PASS
olarak yazmayın.

## Kodlama, Ruff ve type annotation

Python 3.12 sözdizimi, dört boşluk, çift tırnak ve 100 karakter hedefi
kullanılır. Ruff lint E4/E7/E9, F, I, UP ve B kurallarını uygular; import
sıralama ve kullanılmayan import denetimi dahildir. Yeni ve değişen Python
dosyaları tamamen lint/format kontrolünden geçer. `make format` yalnız bu
dosyaları biçimlendirir; repository'nin tamamını yeniden formatlamaz.

Mevcut Ruff borcu [baseline raporunda](docs/development/baseline.md) açıkça
listelenmiştir. `make audit` bütün dosyaları denetler ve mevcut borç nedeniyle
başarısız olabilir. Bu sonuç hata bastırmayla yeşile çevrilmez. CI'ın kalite
kapısı yeni/değişen dosyalar içindir; bu kapsam çıktıda belirtilir. Bilinen
eski dosyayı değiştiriyorsanız o dosyanın lint/format borcunu da temizleyin.
Pre-commit de gönderilen dosyaları aynı kurallarla denetler;
`pre-commit run --all-files` eski borcu da gösterir.

`make typecheck` bütün `src` ve `scripts` için mypy çalıştırır. Domain model
ve altyapı script'lerinde tam fonksiyon annotation'ları zorunludur. Diğer
modüllerde kademeli politika kullanılır: typed/untyped gövdeler kontrol edilir,
eksik annotation'lı kısmi imzalar reddedilir. Yeni public API'lerde parametre
ve dönüş tiplerini yazın. JSON sınırında dinamik tip gerekiyorsa runtime
validation ile daraltın. `ignore_missing_imports`, global `ignore_errors` veya
gereksiz `type: ignore` ekleyerek hataları gizlemeyin; eksik stub'ı kurun veya
gerçek tip uyuşmazlığını giderin.

## Test ve coverage standardı

`make test` unit ve yerel integration testlerini çalıştırır. Marker'lar:
`unit`, `integration`, `benchmark`, `slow`, `docker`, `network`.
İşçi/container veya dış ağ gerektiren yeni testleri uygun opt-in marker ile
işaretleyin. Varsayılan CI, benchmark/slow/docker/network testlerini dışlar;
mevcut işaretsiz 694 test normal kapsamda kalır. Schema-contract testleri
bu hızlı kapsamda çalışır. Mock testini gerçek benchmark kanıtı saymayın.

Olumlu durumun yanında hata sınırlarını, eksik/duplicate kayıtları, birimleri
ve backward compatibility'yi sınayın. Testlerde gerçek dış servis/büyük veri
gerektirmeyen küçük fixture kullanın. Mevcut testleri kaldırarak veya assertion
zayıflatarak geçiş sağlamayın. `make coverage` terminal, XML, JSON ve HTML
raporları üretir. Baseline statement coverage %98,09; branch coverage etkin
birleşik ölçüm %97,33'tür. Ölçülmeden konulmuş bir minimum coverage eşiği yoktur.
Yeni modül kapsamı eklendiğinde oranları aynı kaynak kapsamıyla karşılaştırın.

## Dokümantasyon ve Definition of Done

Yeni API, model, birim veya CLI davranışını ilgili mimari/entegrasyon belgesinde
açıklayın. Komutlar repository kökünden çalışmalı, örnekler gerçek sözleşmeye
uymalıdır. DoD: görev kapsamı ve bağımlılıklar açık; baseline regression yok;
lint/format ve mypy geçiyor; uygun test ve deney kanıtı var; dokümanlar güncel;
sınırlamalar ve GitHub'da bekleyen kontroller açık; gerçek ekip çapraz
incelemesi tamamlanmış. Doğrulanmayan koşula PASS yazmayın.

## Akademik deneyler, dataset ve benchmark yönetimi

Kaynak URL/sürüm, SHA-256, schema sürümü, temizleme kararları ve dışlama sayıları,
seed, konfigürasyon ve workload hash'i, git commit/kod özeti, Python/OS/araç
sürümleri ve gerçek kaynak limitlerini kaydedin. Her deney yeni bir run
dizinine yazılsın; önceki kanıtı sessizce ezmeyin. Warmup, kalibrasyon, başarısız
koşu ve ölçümlü tekrarları ayırın. Sentetik metadata'yı trace ölçümü olarak
göstermeyin. H1/H2 iddialarını veri kapsamının ötesine taşımayın.

Ham dataset, binary, sanal ortam ve büyük logları Git'e eklemeyin. `data/`,
`results/`, arşivler ve coverage çıktıları ignore edilir. Küçük seçilmiş CSV/JSON
kanıtlarını dokümanla birlikte tutun; daha büyük paylaşımları checksum'lı harici
depolama/release ile sağlayın. Pre-commit 1 MiB üstü yeni dosyaları reddeder;
gerekli istisna varsa veri saklama kararını review'da açıkça alın. Standart PR
CI'ı büyük dataset indirmez ve uzun benchmark başlatmaz. Manuel workload
workflow'u yalnız workflow_dispatch ile, G-1.3 mevcut olduğunda offline plan
çalıştırır. Farklı host/profil için kalibrasyon ayrıca yapılmalıdır.

## Ortak veri modellerini değiştirme prosedürü

Önce mevcut `TaskDefinition`, `ResourceRequirements`, task-state/ownership ve
schema sözleşmelerini inceleyin. Uygunsa adapter kullanın; ikinci domain model
oluşturmayın. Millicore, byte ve ms standartlarını koruyun. Model değişikliğinde
üretici/tüketici görevleri, Python ve JSON Schema validation'ı, migration,
örnekler ve backward compatibility birlikte değerlendirilir. İlgili ekip
üyelerinin review'unu isteyin; sürüm kararını belgelendirin. Runtime state ile
sabit tanımı, workload fingerprint ile CRDT kayıt hash'ini birbirine karıştırmayın.

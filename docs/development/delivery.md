# Infrastructure teslimi

Durum: yerel geliştirme ve doğrulama tamamlandı; GitHub çalıştırmaları ve ekip
incelemesi bekliyor. Branch `chore/development-standards-and-ci`, base
`main@961867c`. G-1.3 ayrı worktree/branch'tedir. Push, PR açma, merge veya
repository ayarı değişikliği yapılmadı.

## Dosyalar ve kararlar

| Dosya | Amaç |
| --- | --- |
| CONTRIBUTING.md | Türkçe kurulum, branch/commit/PR/review, model değişikliği, DoD ve akademik deney kuralları. |
| pyproject.toml | Ruff lint/format/import, kademeli mypy, pytest marker/strictness, branch coverage. |
| requirements-dev.txt | Geliştirme araçlarının doğrulanmış sürümleri. |
| scripts/quality.py | Git tabanına göre yeni/değişen Python dosyalarını eksiksiz kontrol etme; --all ile eski borcu da denetleme. |
| tests/development/test_quality.py | Dosya seçimi, ilk push ve gerçek Ruff hatasının propagasyonu için dört test. |
| Makefile | setup/lint/format/format-check/typecheck/test/coverage/check/audit. |
| .github/workflows/ci.yml | PR ve uygun push tetikleri, 3.12/3.13 matrisi, cache, read-only izin, concurrency, timeout ve coverage artifact. |
| .github/workflows/workload-benchmark.yml | Sadece manuel, G-1.3 planını offline Docker ile replay etme. |
| .pre-commit-config.yaml | Ruff ve istenen dosya/güvenlik hook'ları; 1 MiB büyük dosya sınırı. |
| .github/pull_request_template.md | Görev, kapsam, kanıt ve gerçek çapraz inceleme checklist'i. |
| .editorconfig / .gitignore | Ortak whitespace ve çalışma/deney çıktısı yönetimi. |
| models/task_io.py | Tek yerel değişkende açık union annotation; alan/API/davranış değişikliği yok. |
| docs/development/* | Başlangıç borcu, coverage, yerel doğrulama ve açık PR uyumluluk kanıtı. |

Toplu format yapılmadı. Ruff eski borcu sıfırlanmış gibi sunulmaz: ilk tam
tarama 92 tanı, seçilen 100 karakter stilinde kalan 18 format dosyası.
Yeni/değişen üç Python dosyasında lint ve format PASS; tüm src/scripts için
mypy PASS (19 dosya). Global ignore veya type: ignore eklenmedi.

## Yerel kanıt

- Baseline: 694 PASS. Sonuç: **698 PASS**, regression yok.
- Statement coverage **%98,0892**; branch **%95,5446**; birleşik **%97,3254**.
- `make check`: PASS; tam terminal kanıtı local_verification.txt.
- Bütün istenen pre-commit hook'ları değişen dosyalarda PASS.
- `pre-commit validate-config`, YAML/JSON kontrolleri, `git diff --check`: PASS.
- Resmi checksum'ı doğrulanan actionlint **1.7.12** ile iki workflow: PASS.
- Python 3.13 ve gerçek GitHub Actions koşuları bu yerel macOS 3.12 oturumunda
  çalıştırılmadı; GitHub üzerinde doğrulanmalıdır.

## Ekip kurulumu ve merge sırası

`make setup`, `source .venv/bin/activate`, `pre-commit install`, `make check`.
Yeni/değişen dosyaları düzenleyin; `make format` kapsamını çıktıda kontrol edin.
Kalan legacy borç ayrı küçük PR'larla giderilsin. Yeni branch'in ilk push'unda
CI, origin/main'i kalite tabanı alır; sonraki push'ta önceki SHA'yı, PR'da
base SHA'yı kullanır. İlk main push'unda bütün Python kapsamı denetlenir.

Öneri: infrastructure önce merge edilir; PR #4 bağımsız belge incelemesidir.
PR #5 için iki import/format dosyası ve üç mypy tanısı sahibi tarafından
giderilmelidir; ayrıntı pr_compatibility.md. Bu hatalar bastırılmadı.
G-1.3 kendi PR'ında kalır. Makefile, ignore ve requirements-dev.txt dosyaları birleştirilirken iki
çalışmanın hedefleri korunmalıdır. G-1.3'ün gerçek benchmark'ı standart PR
CI'ına taşınmaz. Manuel workflow ancak G-1.3 dosyaları ilgili ref'te varsa
çalışır ve fiziksel edge doğrulaması yerine geçmez.

Önerilen PR başlığı: `chore: establish development standards and automated CI pipeline`.

Önerilen açıklama:

> Projede ortak katkı ve yerel/CI doğrulama akışını kurar. Mevcut 694 testlik
> baseline'ı koruyup dört altyapı testi ekler; Ruff yeni/değişen dosyalarda,
> mypy bütün src/scripts üzerinde çalışır. Coverage ölçülüp raporlanır;
> mevcut lint/format borcu açıkça belgelenir. Yerelde 698 test, pre-commit ve
> actionlint geçti. GitHub Python 3.12/3.13 koşuları ve PR #5'teki açık statik
> tanıların sahip düzeltmesi bekleniyor.

Son G-1.3 commit'iyle gerçek geçici birleşim doğrulandı: 765 PASS/1 açık skip, mypy 26 dosya temiz, değişen 22 Python dosyasında Ruff temiz. Üç merge noktası yalnız geçici worktree'de çözüldü; ana branch'lere merge uygulanmadı.

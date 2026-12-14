# Geliştirme standartları baseline ve geçiş kararı

14 Aralık 2026, base `main@961867c`, Python 3.12.12.
Araçlar: Ruff 0.17.7, mypy 2.4.1, pytest-cov 7.1.0, pre-commit 4.7.0.

Değişiklikten önce **694 test geçti**. Statement coverage 924/942 =
**%98,0892** (18 eksik satır). Branch ölçümü etkinleştirildiğinde 386/404 =
**%95,5446** branch; birleşik coverage **%97,3254**. Bunlar farklı paydalardır,
birbirine regression olarak karşılaştırılmamalıdır. Keyfi fail-under eklenmedi.

Ruff ilk tam taraması: **92 bulgu**: E702 43, E701 21, I001 19, E401 4,
B905 3, E741 1, F401 1. Tam liste [lint_baseline.json](lint_baseline.json).
30/38 Python dosyasında formatter farkı vardı (ilk varsayılan taramada ayrıca
bir Markdown code block'u da bulunuyordu; Python kapsamı ayrıca ölçüldü).
Bu borcu tek seferde yeniden formatlamak büyük, ilgisiz diff oluşturacaktı.

Karar: Ruff kuralları tamamen açık kalır; yeni ve değişen **dosyanın tamamı**
kontrol edilir. Sabit bir ignore listesi, noqa, error suppression veya
continue-on-error yoktur. `scripts/quality.py --all` tüm eski borcu da hata
olarak gösterir. CI'ın kapsamı logda açıkça yeni/değişen dosyalar olarak yazılır;
bu kontrol tüm repository temiz iddiası değildir. Bu, adım adım sahiplenme
politikasıdır. Yeni dosyadaki gerçek F401'in başarısızlığı testle doğrulanır.

Seçilen 100 karakter stilinde ayrıca tekrar ölçüldü: 18 dosyada kalan format
borcu var; bu sayı eski 88 karakter varsayılanıyla ölçülen 30'dan farklıdır.

Mypy'nin ilk yapılandırmasız koşusunda 37 hata vardı; `src` import yolunun
bulunmaması ve buna bağlı alias hataları giderildi. `mypy_path=src` ile **bir
gerçek hata** kaldı: `task_io.py` içindeki `reference`, ilk branch'ten
RoutineClaimRef olarak çıkarılıp CriticalAuthorizationRef atanıyordu. Yerel
değişkene açık union annotation eklendi. Domain alanı, API, validation veya
runtime davranışı değiştirilmedi. Yalnız bu dokunulan model dosyası formatlandı
(12 ek/4 silinen satır); repository genelinde format yapılmadı.

Infrastructure main'den ayrı worktree/branch'te geliştirildi. G-1.3 modülleri,
dataset veya benchmark çıktıları bu branch'e alınmadı. G-1.3 Makefile ve
README/ignore değişiklikleriyle birleştirme noktaları teslim raporunda gösterilir.

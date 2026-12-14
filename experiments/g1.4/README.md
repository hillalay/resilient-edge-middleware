# G-1.4 sürümlü deney sözleşmeleri

Bu dizin PLANNED konfigürasyonlar ve SYNTHETIC_EXAMPLE örnekler içerir.
H1/H2/H3 deneyi, production scheduler, senkronizasyon motoru veya kripto
protokolü uygulanmış değildir. Ölçülmüş sonuç raporuna sentetik/plan kayıtları
alınmaz. Registry'deki yöntemler NOT_IMPLEMENTED durumundadır.

```sh
PYTHONPATH=src .venv/bin/python -m edge_middleware.evaluation
.venv/bin/python -m pytest -q tests/evaluation
```

Geliştirme bağımlılıkları `make setup` ile kurulur. Doğrulayıcı yalnız yerel
dosyaları okur; dataset indirmez veya ağ/Docker deneyi başlatmaz.

[İP 1 rehberi](../../docs/ip1/README.md),
[karar anı bilgisi](../../docs/ip1/decision_time_information.md),
[deney tasarımı](../../docs/ip1/experiment_design.md).

Schema kimlikleri g1.4.*.v1; süre ms, kaynak talepleri millicore/byte;
paralar iki ondalıklı TRY metinleridir. `hypothesis` alanına göre zorunlu
manifest alanları değişir; H3 iş yükü gerektirmez. Örneklerin workload hash'i
mevcut G-1.3 planının canonical SHA-256 değeridir. Ağ izi hash'i ayrı tutulur.
Makine dosyalarının tanımı ve gelecek runner sınırı rehberdedir.

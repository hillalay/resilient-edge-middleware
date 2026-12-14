# WfBench kalibrasyonu

[WfCommons v1.6 gerçek CLI kaynağı](https://github.com/wfcommons/WfCommons/blob/v1.6/bin/wfbench)
incelendi ve PyPI `wfcommons==1.6` kullanıldı. WfBench `--cpu-work`,
`--percent-cpu`, `--mem`, `--num-chunks`, `--name` parametrelerini alır.
Bellek CLI birimi decimal MB'dir. Gerçek stress-ng 0.19.01 kaynak arşivi
SHA-256 ile doğrulanıp Linux ARM64 için derlendi. CPU algoritması monte-carlo
pi/lcg; VM işçisi `--vm-keep` kullanır. Gerçek işçilerin ayrıntılı logları her
run'ın yerel raw `result.json` içindedir; üst WfBench exit=0 tek başına başarı
sayılmaz.

Her profil için 1 ayrı warmup, ardından 12/24/48 work noktalarının üçer
interleaved ölçümü yapıldı. Warmup raporlanan pilot örneklerine dahil değildir.
Fit: `measured_wall = startup + seconds_per_work × configured_cpu_work`.
En küçük kareler ile pozitif slope gerekir; başarısız ölçüm fit'e alınmaz.

| Profil | Startup (s) | s/work | Fit RMSE (s) |
| --- | ---: | ---: | ---: |
| Low (0.5 CPU, 256 MiB) | 0.858150 | 0.084958 | 0.510681 |
| Medium (1 CPU, 512 MiB) | 0.573918 | 0.029766 | 0.055226 |
| High (2 CPU, 1024 MiB) | 0.498146 | 0.012071 | 0.125162 |

Trace penceresi önce `0.02×original_seconds` ile ölçeklenir. Pilot kısa görevler
için alt sınır `max(0.8, startup + 12×slope)`, üst sınır `max(1.2, alt+0.2)`
kullanır. `work=max(1, round((target-startup)/slope))`. Kaynak profilleri ayrı
kalibre edilir; profil değişirken aynı work miktarından donanım hızlanması
çıkarılmaz. DAG/independent eşlerinde profil ve tüm iş miktarları aynıdır.

CPU başladıktan önce RAM'in en az %90'ının resident olduğu denetlenir;
hazırlık maliyeti hedef/ölçüm sürelerine dahildir. Başlangıç smoke'unda eski
9×seconds mapping'i 0.5 CPU'da 30 s timeout verdi. Sonraki çok kısa işler
belleği doldurmadan bitebildiği için reddedildi; audit gate bunun üzerine
eklendi. Başarısız geliştirme koşuları raw kanıtta tutulur ve fit/pilot
başarısına dahil edilmez.

Model doğruluğunun sınırı: OS zamanlaması, VM memory-test döngüsü, WfBench
Python import maliyeti ve Docker Desktop yükü deterministik değildir. Aynı
plan deterministik olsa da süreler eşit olmak zorunda değildir. Pilot ölçüm
hataları `evidence/pilot_summary.json` içindeki
`calibration_prediction_errors` alanında ayrıca verilir. CPU work azalınca
startup değişmez; bu nedenle süreyi üçe bölmek garanti edilmez.

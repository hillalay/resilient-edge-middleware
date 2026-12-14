# G-1.3 Türkçe akademik pilot raporu

## 1. Amaç

Alibaba v2018 task pencerelerini ve bağımlılıklarını, ortak domain modellerine
uyumlu ve gerçek CPU/RAM kotalarında yürütülebilir WfBench planlarına dönüştürmek;
kaynak yetersizliğinde aynı görevlere uygulanabilen B planını ölçmek.

## 2. Proje kapsamı ve H1 ile ilişkisi

G-1.3 veri/iş yükü ve ön uygunluk pilotunu sağlar. Statik, greedy ve önerilen
atama algoritmaları burada karşılaştırılmadı; H1 kanıtlanmış değildir.
Algoritmaların aynı seçilmiş plan/fingerprint'i kullanması ve fallback'in
algoritmalardan önce dondurulması gerekir. G-1.4a incelemesi bu varsayımları
değerlendirecektir.

## 3. Veri kaynağı

Resmi Alibaba Cluster Trace 2018 batch_task arşivi kullanıldı. Yalnız yaklaşık
125 MiB arşiv indirildi, resmi SHA-256 doğrulandı. Kaynak, sürüm ve checksum
`evidence/trace_summary.json` içindedir. Ham veri Git'e eklenmedi.

## 4. Veri temizleme yöntemi

Dosyanın 14.295.731 satırı tarandı. Seed 42, job kimliği SHA-256 modulo 1000
örneklemesi bütün job'ları seçti; bitişiklik varsayılmadan SQLite ile gruplandı.
4.242 job/14.844 kayıt seçildi. 237 invalid_status, 727 zero_duration ve
186 invalid_task_name kaydı bulundu. Aynı job'lardaki 900 geçerli kayıt da
DAG bütünlüğü için dışlandı: toplam 751 job/2.050 kayıt dışlandı.
İlk hata nedeni sayılır; sayaçlar aynı kaydı birden çok nedene eklemez.

## 5. Görev süresi analizi

3.491 job/12.794 task geçerli kaldı. Task penceresi `end-start` olarak
hesaplandı; instance CPU süresi değildir. Min 1 s, max 50.071 s,
ortalama 89,954 s, medyan/P50 12 s, popülasyon std 592,833 s,
P90 198 s, P95 380,35 s, P99 1.026 s. Job boyutu medyanı 2, maksimumu 301.
Yeni son parser ile analiz tekrarlandı; bütün task/DAG, sayaç ve dağılımlar
ilk yeni analizle eşleşti. Önceki 24.823 görevlik ilk-N örneklemiyle aynı
örneklem veya aynı quantile yöntemi kullanılmadığından eşit sonuç beklenmez.

![Alibaba süre dağılımı](evidence/figures/alibaba_duration_distribution.svg)

## 6. DAG çıkarım yöntemi

Harf prefix'i bağımlılık sayılmaz; sayısal `_parent` suffix'leri çözülür.
Job içinde duplicate/self/missing/cycle hataları reddedilir. Global mantıksal
kimlik job/task ile ayrılır; replay'ler aynı kimlikleri korur. Geçerli
örneklemde 8.488 kenar, 6.760 kök ve 1.487 çok ebeveynli düğüm vardır.
Depth, seviye genişliği, kök/yaprak ve süre ağırlıklı critical path hesaplanır.
Detay ve geçersiz DAG testleri dag_extraction.md belgesindedir.

![Job boyutu dağılımı](evidence/figures/dag_size_distribution.svg)

## 7. Sentetik iş yükü üretimi

Gerçek beş task'lı `j_58874` job motifi seçildi; 10/25 task için 2/5 ayrık
kopyası üretildi. Bunlar tek gerçek büyük job diye etiketlenmedi. Independent
eşinde yalnız yürütme bağımlılıkları boşaltıldı. CPU/RAM, priority,
routine/restart, replay epoch ve iş yoğunluğu açıkça sentetik parametredir.
Normalize plan_mem gerçek MiB sayılmaz; trace plan_cpu/plan_mem dağılımları
metadata olarak korunur. Pilot homojen RAM payload kullanır; trace'in tüm
kaynak heterojenliğini yeniden ürettiği iddia edilmez.

## 8. WfBench entegrasyonu

WfCommons/WfBench 1.6 ve gerçek stress-ng 0.19.01 kullanıldı. Audit launcher,
CPU exit code'u, pozitif monte-carlo bogo ops/CPU zamanı ve VM tahsisini denetler.
CPU, gerçek VM işçisinde payload'ın en az %90'ı resident olunca başlar.
WfBench'in üst exit=0 değeri tek başına kabul edilmez. CPU bitince WfBench'in
VM grubunu sonlandırması beklenen davranıştır. Süre, import, RAM hazırlığı,
iş ve cleanup maliyetlerini içerir. Kalibrasyon her kotada 12/24/48 work için
üçer ölçümle yapıldı; katsayılar wfbench_calibration.md içindedir.

## 9. Edge kaynak profilleri

Geçici emüle profiller: low 0.5 CPU/256 MiB, medium 1 CPU/512 MiB,
high 2 CPU/1024 MiB. Docker CPU/RAM ve kapalı swap limitleri gerçek cgroup
sayaçlarıyla eşleştirildi. WfBench 9 CPU/1 VM işçisi CPU kotası değildir.
Birincil RAM, her workflow'un yeni cgroup lifetime peak'idir; task düzeyindeki
10 ms örnekleme ve ikincil RSS toplamının sınırları ayrıca belgelenmiştir.

## 10. Deney ortamı

Host macOS ARM64/Python 3.12.12; Linux Docker Desktop aarch64,
kernel 6.12.76-linuxkit, glibc 2.36, GCC 12.2.0, Python 3.12.16,
WfCommons 1.6, psutil 7.2.2 ve stress-ng 0.19.01.
Ana ölçüm imajı `sha256:504c3eac62bc0a9247dccfc5a977063f11b5f571a8b66d2f48248d93a3bae222`.
Son bağımlılık kilidi/base digest ile yeniden kurulan imaj
`sha256:404de9013d8b171041ca69f717c04f2a42680f9d23596500fbccfcdf507069ee`
üzerinde yeni kalibrasyon ve altı smoke da geçti. Ortam JSON'u dosyada saklıdır.

## 11. Deney tasarımı

2 mod × 5/10/25 task × 3 profil × 3 tekrar = 54 ölçümlü workflow/720 task
yürütmesi. Her workflow içinde task kimlikleri tekildir; tekrarlar aynı
mantıksal task'ları yeniden çalıştırır. Yürütme seridir; paralel hızlanma
iddiası yoktur. Mod sırası tekrarlar arasında ters çevrilir. Önceden altı
smoke, ayrı warmup/kalibrasyon ve sonrasında 12 normal/fallback koşusu vardır.
Docker backend kesintisindeki kabul edilmemiş workflow saklandı; kullanıcı
onaylı restart sonrası yalnız eksik kombinasyon yeniden koşuldu. Başarılı
koşuların üzerine yazılmadı. Restart sonrası ilk medium koşusunda soğuk cache
ve sistem yükü etkisi olabilir; bütün gözlemler raporda tutulmuştur.

## 12. Ölçülen metrikler

Run/task kimliği, plan/config/dataset hash'i, seed, kota, completion,
exit/timeout/OOM, worker kanıtı, CPU/throttling, cgroup peak, workflow makespan,
throughput, P50/P95 ve süre tahmin hatası kaydedildi. Küçük 5 task/3 tekrar
örneklerinde P95 güvenilir bir kuyruk tahmini değildir. CSV'ler
`evidence/task_metrics.csv`, `run_metrics.csv`; gruplar imaj ve workload hash'iyle
ayrıdır. Warmup/kalibrasyon/teşhis ve beklenen negatif testler ana pilotta sayılmaz.

## 13. Deney sonuçları

**54/54 workflow ve 720/720 task yürütmesi tamamlandı; ana matriste timeout,
OOM veya dependency violation yok.** Aşağıdaki değerler üç tekrar medyanıdır.

| Profil | Task | Independent makespan (s) | DAG makespan (s) |
| --- | ---: | ---: | ---: |
| Low | 5 | 10,702 | 10,788 |
| Low | 10 | 20,827 | 21,260 |
| Low | 25 | 53,418 | 52,179 |
| Medium | 5 | 5,652 | 5,528 |
| Medium | 10 | 10,040 | 11,363 |
| Medium | 25 | 26,809 | 27,184 |
| High | 5 | 5,601 | 5,536 |
| High | 10 | 14,226 | 13,353 |
| High | 25 | 26,564 | 28,960 |

| Profil | Medyan CPU (% tek çekirdek) | En yüksek gerçek cgroup RAM (MiB) | Süre MAE (s) | Mutlak göreli süre hatası |
| --- | ---: | ---: | ---: | ---: |
| Low | 49,97 | 186,54 / 256 | 0,231 | %11,43 |
| Medium | 100,01 | 253,44 / 512 | 0,124 | %10,87 |
| High | 181,71 | 186,68 / 1024 | 0,128 | %11,77 |

Profiler ayrı iş miktarıyla kalibre edildiğinden bu tablo donanım hızlanması
deneyi değildir. Independent/DAG karşılaştırması ise aynı profil içindeki
aynı iş miktarına dayanır. Seri yürütme nedeniyle bağımlılık/paralellik etkisi
üzerine anlamlılık sonucu çıkarılmaz.

![CPU](evidence/figures/cpu_usage.svg)
![RAM](evidence/figures/peak_memory.svg)
![Independent ve DAG](evidence/figures/independent_dag_makespan.svg)
![Task sayısı ve makespan](evidence/figures/duration_by_task_count.svg)

## 14. Risk 1 ve B planı

Low profilde 12 koşu/60 task'lık normal–fallback karşılaştırması tamamlandı.
CPU work toplamı 68→20, VM payload 96→16 MiB; aynı kimlik/DAG korundu.
Medyan gerçek tepe RAM 183,957→104,016 MiB (**%43,46 azalma**), medyan makespan
9,797→6,645 s (**%32,17 azalma**); completion %100, OOM/timeout/kenar ihlali 0.
CPU azalması RAM kanıtı yerine kullanılmadı. Fingerprint'ler farklıdır.

240 MiB payload/256 MiB kota ile gerçek OOM üretildi. İlk tanı koşusunda
stress-ng yeniden başlatmaları 49 OOM kill ve timeout oluşturdu; bu başarısız
ölçüm saklandı. Son koruma ilk OOM olayında işçileri durdurur. Tekrar problarında
**1 OOM, timeout=0** ile fallback seçildi; 40 MiB payload/16 work planı aynı
DAG ile tamamlandı (127,83–129,78 MiB). Ayrı 3 s timeout probunda OOM=0,
timeout=1 tespit edildi. Negatif problar başarılı iş yürütmesi diye sayılmaz.
Tam üç tekrarlı preflight seçimi de ayrıca altı başarılı koşuyla korunmuştur.

![Risk 1 karşılaştırması](evidence/figures/risk1_comparison.svg)

## 15. Tekrarlanabilirlik

`make workload-pipeline` veri cache/checksum, kalibrasyon, smoke, matris ve
fallback'i çalıştırır. Her run yeni dizin alır. Offline plan replay için ham
trace gerekmez; benchmark konteynerinin ağı kapalıdır. JSON canonical plan
hash'i, seed, tam Python lock, base digest, stress-ng SHA, git/code/config
özeti ve gerçek container/cgroup kanıtı saklanır. Son imajda temiz kurulum ve
altı ek smoke başarılıdır. G-1.3 ve infrastructure entegrasyonu geçici gerçek
worktree'de 765 PASS/1 açık skip; PR #5 worktree'sinde 830 PASS ile doğrulandı.
Kendi branch'inde 761 PASS/1 skip, başlangıçtaki 694 test korunmuştur.

## 16. Geçerlilik tehditleri ve sınırlamalar

Fiziksel edge cihazı yok; sonuçlar emüle kaynaktır. Host yükü, Docker cache ve
backend restart etkisi vardır. Modlar seri, tekrar sayısı küçük, örneklem
job bazında olasılıklıdır; task düzeyinde stratified nüfus temsili değildir.
Süreler sıkıştırılır, kaynak talepleri sentetiktir. Plan seed'i deterministik
özellikleri sabitler; OS timing ve tüm stress-ng iç rastgele durumunu sabitleme
iddiası yoktur. Gerçek I/O, checkpoint, kritik sahiplik, ağ kesinti izi ve
atama algoritmaları ölçülmedi. V1 cgroup desteği fixture testinde, gerçek
koşular v2'de sınandı. Sıla'nın kalite kapısı ve çapraz review'u beklenmektedir.

## 17. Sonuç

Prototipteki gerçek RAM kotası, kalibrasyon, ölçülemeyen bellek fallback'i,
bitişik job gruplama ve ortak model eksikleri giderildi. Ölçümlü pilot
tamamlandı; sürümlü dataset adayı, ortak model girdileri ve kanıtlar teslim
için hazırdır. G-1.3, ekip çapraz incelemesi tamamlanmadan kapatılmış sayılmaz.

## 18. Kaynakça

[16] T. Coleman vd., WfBench: Automated Generation of Scientific Workflow
Benchmarks, PMBS 2022. [Makale](https://arxiv.org/abs/2210.03170),
[DOI](https://doi.org/10.1109/PMBS56514.2022.00014).

[17] Alibaba Group, Cluster Trace Program v2018.
[Resmi açıklama](https://github.com/alibaba/clusterdata/blob/master/cluster-trace-v2018/trace_2018.md),
[şema](https://github.com/alibaba/clusterdata/blob/master/cluster-trace-v2018/schema.txt).

[18] H. Tian, Y. Zheng, W. Wang, Characterizing and Synthesizing Task
Dependencies of Data-Parallel Jobs in Alibaba Cloud, SoCC 2019, s.139–151,
[DOI](https://doi.org/10.1145/3357223.3362710),
[yazarın makale kopyası](https://www.cse.ust.hk/~weiwa/papers/tian-socc19.pdf).
Kaynak başlıkları ve DOI'ler resmi kaynak/yazar kaydıyla kontrol edildi.

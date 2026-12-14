# Pilot yöntemi

Bu deney ön uygunluk pilotudur; H1 atama hipotezi veya fiziksel edge performansı
kanıtı değildir. Linux Docker Desktop ARM64 üzerinde emüle edilmiş kaynak
profilleri kullanılır. Henüz repository'de bağlayıcı cihaz kotası yoktur;
0.5 CPU/256 MiB, 1 CPU/512 MiB, 2 CPU/1024 MiB geçici deney profilleridir.
Profil sözlüğü ve JSON'daki değerler değiştirilebilir; yeni profil yeniden
kalibrasyon gerektirir.

Tasarım: independent ve simple DAG × 5/10/25 task × low/medium/high × 3 tekrar
= **54 ölçümlü workflow**, toplam **720 task** hedefi. Öncesinde her profil ve
mod için toplam 6 smoke workflow koşulur. Kalibrasyonun 3 warmup ve 27 task'ı
ayrı stage'dedir. Sonrasında low profilinde independent/DAG × normal/fallback
× 3 tekrar = 12 workflow/60 task karşılaştırması yapılır. Algoritmaya özel
fallback seçilmez.

Her workflow tek konteynerde seri yürütülür: hazır task'ların kimliğe göre
ilk olanı seçilir. Independent/DAG eşlerinin task kimlikleri, süreleri,
öncelikleri ve iş miktarları aynıdır; yalnız dependency listeleri değişir.
Tekrar çift/tek durumunda mod sırası ters çevrilir. Paralellik etkisi veya
atama algoritması karşılaştırması iddiası yoktur. 10/25 task, seçilen gerçek
Alibaba job motifinin ayrık kopyalarıdır. 30 tekrar bu pilotun kabul şartı
değildir.

Kotalar Docker HostConfig ve cgroup içinden ayrı kaydedilir. cgroup v2 için
cpu.max, memory.max, memory.swap.max, memory.peak, memory.events ve cpu.stat;
v1 için CFS quota/period, usage, max_usage, memsw ve oom_control okunur.
İstenen kota ile gözlenen kota uyuşmazsa koşu başlamaz. Effective CPU,
kota ile affinity CPU sayısının küçüğüdür; ancestor/VM/host rekabeti gerçek
CPU verimini daha da azaltabilir. v1 desteği fixture testleriyle doğrulandı;
bu oturumdaki gerçek ortam v2'dir.

Birincil RAM metriği workflow konteynerinin lifetime cgroup peak'idir; her
workflow yeni cgroup alır. Task düzeyinde 10 ms örneklenmiş memory.current
tepe değeri raporlanır ve kısa zirveleri kaçırabilir. Aynı workflow içindeki
`cumulative_container_peak_mib` task'a özgü değildir. RSS toplamı yalnız
ikincil ölçümdür; paylaşılan sayfaları tekrar sayabilir. VM payload RSS'i ayrı
doğrulanır. Cgroup CPU zamanı tüm WfBench, VM ve izleme süreçlerini kapsar.
CPU yüzdesi tek çekirdek referansıdır; high profilinde %100'ü aşabilir.
Throttled time paralel runnable işçiler nedeniyle wall time'dan yüksek olabilir.

Süre `monotonic` saatle ölçülür. Workflow makespan, task hazırlığı ve kapanışı
dahil konteyner içi replay süresidir; Docker start maliyeti `host_wall_seconds`
olarak ayrıdır. Timeout'ta gözlenen bütün alt süreçler sonlandırılır. WfBench
alt işçileri ayrı session açtığından yalnız parent'a sinyal gönderilmez;
host en sonunda kendi oluşturduğu konteyneri kaldırır ve cleanup.json yazar.
Başarısız task çocuklarını serbest bırakmaz. Docker OOMKilled tek başına
yeterli değildir: alt işçi OOM'u memory.events farkından yakalanır.

P50/P95 `(n-1)p` lineer interpolasyonla hesaplanır. 5 task ve 3 tekrar gibi
küçük örneklerden güvenilir kuyruk dağılımı veya anlamlılık sonucu çıkarılmaz.
Başarısız/teşhis/warmup/kalibrasyon koşuları stage alanıyla ayrı raporlanır.

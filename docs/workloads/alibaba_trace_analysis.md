# Alibaba v2018 analizi

Kaynak: [resmi schema](https://github.com/alibaba/clusterdata/blob/master/cluster-trace-v2018/schema.txt),
[açıklama ve SHA-256](https://github.com/alibaba/clusterdata/blob/master/cluster-trace-v2018/trace_2018.md),
[resmi indirme scripti](https://github.com/alibaba/clusterdata/blob/master/cluster-trace-v2018/fetchData.sh).
Yalnız `batch_task.tar.gz` (~125 MiB) indirilir. Resmi SHA-256:
`7c4b32361bd1ec2083647a8f52a6854a03bc125ca5c202652316c499fbf978c6`.
Cache her kullanımda doğrulanır; ham arşiv git dışında tutulur. Archive member
diskte açılmaz; mutlak/traversal yollar, linkler ve beklenmeyen üyeler reddedilir.

`duration = end_time - start_time`, tüm instance'ların task penceresidir.
Instance CPU süresi veya instance sürelerinin toplamı değildir.
`plan_cpu=100` bir çekirdektir. `plan_mem` normalize [0,100] değeridir; doğrudan
MB/MiB dönüşümü yoktur. İki alan da trace metadata olarak korunur. Edge pilotu
RAM tahsisini açık deney parametresi, CPU gereksinimini profil kotası olarak
atar; gerçek cluster RAM kapasitesi çıkarılmış gibi sunmaz.

Temizleme ilk hata nedenine göre sınıflar: bozuk satır, eksik kimlik, başarısız
status, eksik/sıfır timestamp, sıfır/negatif süre, geçersiz instance/CPU/bellek,
çözülemeyen isim. Job içindeki tek geçersiz kayıt bütün job'ın dışlanmasına
neden olur; geçerli kalan kayıtlar tek başına DAG'a dönüştürülmez. Döngü,
tekrar kimlik/kenar, self edge ve eksik parent ayrıca reddedilir. Zamanı sıfır
olan kayıtlar trace sınırında sansürlenmiş olabilir; bilinen tam süre gibi
kullanılmaz. Job'u atanamayan satırlar tüm tarama sayacında ayrı tutulur.

Örnekleme: `SHA256(f"{seed}:{job_name}")` ilk 64 bitinin 1000'e bölümünden
kalan sıfırsa tüm job seçilir. Dosyanın tamamı taranır, seçilen kayıtlar SQLite
ile gruplanır. Böylece bitişiklik varsayımı ve ilk N job yanlılığı kaldırılır.
Her job eşit seçilme olasılığına sahiptir; task düzeyinde stratified sample
veya cluster'ın tamamına ilişkin kesin nüfus istatistiği olduğu iddia edilmez.
Job başına 10.000 task güvenlik üst sınırı vardır; aşan job ayrıca raporlanır. Seçilen kayıt sayısı varsayılan 200.000 üst sınırını aşarsa işlem açık hata verir; daha büyük örnek için modulus veya limit bilinçli değiştirilmelidir. Sessiz truncation yapılmaz.

Yeni koşu: 14.295.731 satır tarandı; 4.242 job/14.844 task seçildi.
3.491 job/12.794 task geçerli, 751 job/2.050 kayıt dışlandı.
İlk hata nedenleri: 237 invalid_status, 727 zero_duration, 186 invalid_task_name.
Bunlara ek 900 geçerli satır, aynı job'daki geçersiz kayıt nedeniyle dışlandı.
Bu sayılar çakışmadan 2.050'yi verir. Bu örneklemde ek DAG hatası yoktu;
bozuk DAG senaryoları otomatik testlerde ayrıca sınandı.

Süre: min 1 s, max 50.071 s, ortalama 89,954 s, medyan/P50 12 s,
popülasyon std 592,833 s, P90 198 s, P95 380,35 s, P99 1.026 s.
P yüzdelikleri `(n-1)p` üzerinde lineer interpolasyonla hesaplanır.
Job başına task medyanı 2, maksimumu 301. Diğer dağılımlar
`evidence/trace_summary.json` dosyasında bulunur.

Önceki prototipin ilk 10.000 ardışık job grubu yöntemiyle elde ettiği
24.823 görev/9 s medyan/333 s P95 referanstır. Aynı arşivle eski generator
geçici dizinde tekrar çalıştırıldı ve eski plan ile `cmp` eşleşti. Yeni hash
örneklemi farklı olduğundan yeni istatistiklerin aynı olması beklenmez.

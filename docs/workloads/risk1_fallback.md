# Risk 1 B planı

Proje önerisindeki risk, WfBench işlerinin uç cihaz CPU/RAM sınırını aşması
nedeniyle pilotun tekrar edilememesidir. B planı, pilot ölçümlerine uygun
sentetik yoğunlukta aynı bağımsız/bağımlı görev dizisini kullanmaktır.

`fallback(plan)` task kimliklerini, özgün süreleri, seed'i ve DAG'ı korur.
CPU work `floor(work/3)` (alt sınır 1), VM payload `floor(MiB/6)` (alt sınır 1)
olur. Normal 96 MiB → fallback 16 MiB. Task RAM gereksinimi headroom ile
birlikte yeniden hesaplanır. Süre hedefi, mevcut kalibrasyonun yeni work için
tahminiyle güncellenir; farklı VM payload nedeniyle tahmin hatası ayrıca
ölçülmelidir. Eşzamanlılık zaten 1'dir, daha fazla azaltılmış gibi gösterilmez.
WfBench 1.6 toplam on işçi bölüşümünü sunar; %90 CPU ayarında 9 CPU/1 VM
korunur. Kaynak profili ve CPU kotası aynı tutulur.

`select_plan(normal, preflight)` OOM, timeout, doğrulanmış kaynak ihlali veya
kalibrasyon başarısızlığı işaretinde fallback seçer. Bu karar **algoritmalar
çalışmadan önce**, tek ortak preflight sonucuyla alınmalıdır. Seçilen JSON ve
fingerprint bütün yöntemler için sabitlenir. Runtime'da her algoritma kendi
yükünü değiştirirse H1 karşılaştırması bozulur. Bilinmeyen binary/API hatası
kaynak fallback'iyle gizlenmemelidir.

12 koşuluk ölçümlü karşılaştırma normal ve fallback'in CPU work, ayrı gerçek
cgroup RAM, makespan, completion ve DAG ihlallerini kaydeder. Başarı için tüm
işçilerin doğrulanması ve bütçe içinde kalmanın yanında fallback koşularının
en yüksek cgroup peak'i normal koşuların en düşüğünden az olmalıdır. CPU
azalması RAM iyileşmesi yerine kanıt sayılmaz. Ölçümler
`evidence/pilot_summary.json` ve pilot sonuç raporunda verilir.

Fallback checkpoint veya kritik görev devri sağlamaz. İleri paralel yürütme
katmanı geldiğinde concurrency azaltılması ayrıca uygulanıp kalibre edilmelidir.

# Önceden kayıtlı istatistiksel analiz planı

G-1.4 protokolü istatistiksel sonuç üretmez. Henüz H1/H2/H3 p-value, güven
aralığı veya etki büyüklüğü yoktur. Önerideki ana koşul başına30 bağımsız
tekrar hedeftir; yeterli güç garantisi değildir.

## Birim ve eşleme

Deney birimi, bağımsız job/arrival ve network trace gerçekleştirmesiyle
başlatılmış tek replication'dır. Bu birimin içinde algoritmalar aynı koşulla
eşleşir. Aynı run'daki yüzlerce görev, blok veya paket bağımsız tekrar
sayılmaz. Aynı trace'in birebir replay'leri yalnız teknik tekrardır; yeni
bağımsız örnek gibi test sample size'ını yükseltemez. Host/gün/cohort etkisi
randomization block'u olarak kaydedilir. Fiziksel ve Docker strata ayrı analiz edilir.

Her r için H1 farkı `d_r=CR_proposed,r−CR_baseline,r`, H2 farkı
`d_r=IRR_adaptive,r−IRR_fixed,r`; beklenen yön pozitiftir. H3
`d_r=T_full,r−T_resumption,r`, beklenen yön pozitiftir. H1'in hem Static hem
Greedy'ye karşı ayrı destek gerektirdiği önceden belirtilir. Birinde avantaj,
diğerinde belirsizlik bütün H1'in doğrulandığı anlamına gelmez.

## Planlanan yöntemler ve varsayımları

| Yöntem | Kullanılacak koşul / estimand | Sınırlama |
| --- | --- | --- |
| Paired t-test | Bağımsız replication farklarının yaklaşık normal olduğu ve güçlü uç değer bozulması olmadığı stratum'da ortalama fark | Normalite ham task latency'lerine değil d_r'ye aittir; küçük örneklemde hassasiyet raporlanır |
| Wilcoxon signed-rank | Simetrik paired farklar için robust konum farkı duyarlılık analizi | Simetri ve sıfır/tie politikası gerekir; genel durumda ortalama fark testi değildir |
| Paired permutation | Önceden randomize edilmiş eşlerin sharp null altında exchangeability/sign-flip koşulu sağlandığında | Her gözlemsel paired fark otomatik exchangeable değildir; algoritmanın deterministik replay'i tek başına yeterli gerekçe değildir |
| Paired bootstrap | Replication çiftlerini birlikte resample ederek ortalama oran/latency farkı için %95 GA | Task'lar değil bağımsız çiftler bootstrap edilir; bootstrap seed'i sabit, plan10000 yeniden örnek (provisional) |
| Oran farkı | Her run'ın CR/IRR farkı, yüzde puan cinsinden; run başına eşit ağırlık birincil | Tüm görevleri havuzlayıp bağımsız Bernoulli varsaymak pseudoreplication yaratır; task-ağırlıklı sonuç ayrı ikincil |
| Holm düzeltmesi | Önceden ilan edilen doğrulayıcı karşılaştırma ailesi için family-wise alpha0.05 | Ana ve keşifsel kıyaslar ayrılır; başarısız/uygulanamaz yöntemler sonuç görüldükten sonra aileden çıkarılmaz |

[NIST paired observations rehberi](https://www.itl.nist.gov/div898/handbook/prc/section3/prc311.htm)
eşlemeyi doğal ortak birime dayandırır.
[R stats p.adjust](https://search.r-project.org/R/refmans/stats/html/p.adjust.html)
Holm dahil düzeltmeleri ve referansını açıklar. Bu kaynaklar yukarıdaki
proje tasarım tercihlerini yapılmış test sonucuna dönüştürmez.

Birincil analiz, ortak estimand olarak paired mean difference ve %95 paired
bootstrap GA'dır; uygun randomization varsayımında paired permutation testi
kullanılacaktır. T-test/Wilcoxon duyarlılık analizidir; sonuç daha iyi göründüğü
için yöntem seçilmez. Dağılım/bağımsızlık koşulları uymuyorsa doğrulayıcı
çıkarım durdurulur ve yöntem değişikliği test sonucu görülmeden kayıt altına alınır.

H1 ana ailede iki baseline karşılaştırması×önceden seçilmiş dört senaryo=8
karşılaştırma; Holm bu8'in tamamına uygulanır. H2 üç senaryo için3 kıyas;
H3 ana classical profilinde iki senaryo için2 kıyas. Senaryolar arası pooled
ana etki eklenecekse ağırlık/estimand ve aile önceden ayrıca dondurulmalıdır.
Genişletilmiş yöntem ve ablation keşifsel tablodadır; bu veriden birincil
hipotez seti sonradan seçilmez. Bildirimde etki yönü, yüzde puan/ms farkı,
belirsizlik, örneklem ve başarı/failure oranları birlikte bulunur.

## Hata, eksik veri ve aykırı değer

Uygulanamayan yöntem run failure değildir. Başlatılan ama uygulama düzeyinde
başarısız koşuda sunulan görevler denominator'da kalır. Crash veya telemetry
bozulması ölçümü imkânsız kılıyorsa missing-run etiketi ve neden tutulur;
çifti sessizce düşürme yoktur. Önceden ilan edilen en fazla bir teknik yeniden
koşu, aynı seed ve bütün karşılaştırıcılar için yapılır; özgün başarısız kanıt
silinmez. Yazılım mantığı hatası bulunan sürümün sonuçları düzeltilmiş sürümle
karıştırılmaz. Outcome failure ve infrastructure invalidity farklı sütunlardır.

H3 complete-pair latency farkı, iki kol da başarılı alt kümesinin estimand'ıdır;
resumption failure/fallback artışı varsa bu alt küme iyileşmesi genel H3
başarısı sayılmaz. Bütün başlatılan isteklere göre success/fallback oranı ve
cutoff'ta censored dağılım verilir. Gerekirse önceden seçilmiş cutoff ile
restricted-mean time ve worst-case sensitivity ayrı raporlanır; failed latency
sıfıra doldurulmaz.

Önceden tanımlı fiziksel imkânsız timestamp, eksik zorunlu schema veya bozuk
hash bir integrity hatasıdır. Yavaş run sırf uç değer diye silinmez.
Aykırı değerler raw kanıtta kalır; robust duyarlılık ve leave-one-pair-out
sonuçları birincil estimand'ın yanında verilebilir. Warmup sayısı ve reset
koşulları sonuçlara bakılmadan sabitlenir.

## Güç, hassasiyet ve geçerlilik

Ayrı pilot varyansı, hedeflenen en küçük bilimsel/pratik fark ve achievable
%95 GA genişliği kullanılarak30 tekrarın yeterliliği değerlendirilecektir.
Etkiyi gözleyip örneklem artırarak p<0.05'e ulaşmak yoktur. Gerekirse ana
çalışma başlamadan yeni N ve durdurma kuralı ön kayıtla değiştirilir.
Host contention, sıra/cache, tek Alibaba motifinin replikasyonu, sentetik RAM,
seri CPU/RAM pilotu ve eşzamanlı wall-clock belirsizliği geçerlilik tehdididir.
Clock provenance, environment, run sırası, estimator fit cutoff ve bütün
manifest hash'leri raporlanır. Donanım/SBC sonuçları Linux emülasyonuyla aynı
popülasyonmuş gibi havuzlanmaz.

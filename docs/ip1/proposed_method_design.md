# Önerilen yöntemin provisional tasarımı

Durum: tasarım, NOT_IMPLEMENTED. Skor veya eşikler test sonucuna göre
optimize edilmedi. [Makine parametreleri](../../experiments/g1.4/configs/proposed_method.json)
ve [bilgi sözleşmesi](decision_time_information.md) birlikte sürümlenir.

## Hard kısıtlar

Adayın capability kümesi görevi kapsamalı; kullanılabilir CPU millicore ve RAM
byte talebi karşılamalı; uygulanacak sahiplik protokolü security_class'a
uymalıdır. Bağlantı/remote girdi konumu bilinmiyorsa transferin erişilebilir
olduğu varsayılmaz. Atama girdilerin hazır olduğunu kanıtlamaz: start yalnız
bağlanmış içerikler doğrulanınca ve accepted dependency guard geçince olur.
Hard predicate başarısızsa düğüm skora hiç girmez. Queue/risk avantajı onu
uygun hale getiremez. Rezervasyon ile başlatma arasındaki kaynak yarışı
execution adapter'ın atomic admission kontrolünü gerektirir; mevcut çalışmada
bu adapter uygulanmadı.

## Normalize skor

Eğitim/pilot verisinden sabitlenen alt/üst sınırlarla
`norm(x) = clamp((x-L)/(U-L), 0, 1)` kullanılması önerilir. Maliyet bileşeni
`1-norm(cost)` olur. `U<=L`, sıfır/negatif transfer hızı, eksik kapasite,
NaN/Inf veya TTL dışı snapshot varsa sıfır puan verilip seçilebilir tutulmaz;
aday bekler ve missing-information nedeni kaydedilir. Aynı karar için bütün
adaylara aynı eğitimde dondurulmuş sınırlar uygulanır. Test adaylarının
min/max'ıyla ölçek yeniden fit edilmez.

Örnek A0 tasarımı:

`S = 0.30 R + 0.20 (1-risk) + 0.30 I + 0.20 Q`

`R = 0.40 CPU_available_fraction + 0.30 RAM_available_fraction +
0.30 (1-normalized_estimated_execution_ms)`.

`I`, eksik gerekli bayt oranı ile tahmini transfer süresinin normalize edilmiş
maliyetini birleştirir; lokal tam girdi en yüksek erişim puanını alabilir.
`Q = 1-normalized_queue_wait_ms`. Sadece queue length biliniyorsa eğitimde
belirlenmiş length→wait modeli kullanılır. Bu dönüşüm ölçülmüş gerçek süre
bilgisi veya gelecekteki görev kuyruğu değildir. CPU/RAM fraction paydaları
ilan edilmiş toplam kapasitedir; payda sıfır veya belirsizse aday kullanılmaz.
Risk, t'ye kadar alınmış bağlantı geçmişinden ve training'de seçilmiş tahmin
ufkundan türetilir. Netem'in gelecekteki kesilme zamanı girdi olamaz.

Bu sayısal ağırlıklar **provisional** örnektir; literatürden optimum değer
olarak çıkarılmadı. İleride pilot/training koşullarıyla küçük, önceden kayıtlı
aramada seçilecek, ayrı validation partition'ında değerlendirilecek ve
held-out test öncesi sürüm/hash ile dondurulacaktır. H1 sonuçları görüldükten
sonra parametre değişirse yeni protokol sürümü ve yeni test seti gerekir.

## Ablation

| Varyant | Çıkarılan skor grubu | Korunanlar |
| --- | --- | --- |
| A0 | Yok | Tüm gruplar ve bütün safety guard'ları |
| A1 | R | Hard CPU/RAM/capability admission |
| A2 | Bağlantı riski | Snapshot kaynağı, yaş/TTL ve erişilebilirlik |
| A3 | I | InputBinding, integrity ve execution readiness |

Kalan skor ağırlıkları toplam 1 olacak şekilde normalize edilir. A0 mevcut
proposed koludur; aynı koşular ikinci kez bağımsız veri diye sayılmaz. İlan
protokolü ve metadata toplama yükü ablation'larda aynı tutulur; çıkarılan
skorun etkisi ile farklı mesajlaşma yükü birbirine karıştırılmaz. Tie-break
worker_node_id'dir. Bütün ablation'lar aynı pair/workload/trace altında koşar.

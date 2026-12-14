# Başvuru bütçesi aritmetiği ve dış tedarik çalışması

Başvuru önerisindeki tahsisler, bugünkü piyasa fiyatı değildir. Kullanıcı
güncel piyasa araştırmasını ve alternatifli Excel tedarik listesini ayrıca
hazırlamıştır; bu G-1.4 çalışmasında yeni piyasa araştırması/Excel yapılmadı.
Dosya veya doğrulanabilir quote burada sunulmadığı için onun tutarlarına
ilişkin doğrulama iddiası yoktur. Sonraki entegrasyonda kullanıcı kaynağı
atıf ve onayla eklenebilir; mevcut null alanlar uydurma fiyatla doldurulmaz.

| Kalem | Adet | Planlanan birim TL | Planlanan toplam TL |
| --- | ---: | ---: | ---: |
| ARM Linux SBC4GB | 1 | 7100.00 | 7100.00 |
| ESP32-C6 sınıfı kart | 3 | 850.00 | 2550.00 |
| USB-C27W güç | 1 | 500.00 | 500.00 |
| Aktif soğutucu | 1 | 300.00 | 300.00 |
| 64GB microSD | 1 | 450.00 | 450.00 |
| USB/bağlantı seti | 1 | 400.00 | 400.00 |
| USB güç/akım ölçer | 1 | 400.00 | 400.00 |
| **Toplam** | | | **11700.00** |

Proje başvurusunda belirtilen sınır12000.00 TL; kalan300.00 TL'dir. Bu sınır
bütün TÜBİTAK programları için güncel genel mevzuat beyanı olarak kullanılmaz.
Finansal hesap `Decimal` ve iki ondalıklı TRY metniyle yapılır; binary float
kabul edilmez. Adet×birim, satır toplamı, kalem kimliği, genel toplam ve
başvuru cap'i denetlenir. Planın aritmetiği PASS.

[Makine tablosu](../../experiments/g1.4/configs/budget_baseline.json) current
unit/total, VAT, shipping, vendor, URL, checked_at ve fark alanlarını null
bırakır. Güncel quote verilirse vergi dahil değilken açık vergi oranı,
kurala uygun kuruş yuvarlaması ve satıra ayrılmış brüt kargo maliyeti gerekir.
Aynı siparişin kargosunu her satıra tam ekleyerek çift sayma yapılmamalıdır.
Birim fiyatın KDV dahil olması, kargonun da dahil olduğunu göstermez.
Current total eksik kalem varken kısmi toplamla teyit edilmez; difference
negative olabilen current−planned değeridir. Boş quote'ta difference null kalır.

| Durum | Sonuç | Gerekli takip |
| --- | --- | --- |
| Planned budget arithmetic | PASS | 11700 +300 =12000; unit/regression testleri |
| Current market price verification | PENDING | Kullanıcının ayrı Excel/quote kanıtı ve tarihinin doğrulanması |
| Hardware compatibility | PENDING | Seçilen gerçek alternatiflerin teknik checklist'i |
| Purchase readiness | PENDING | Güncel maliyet+teknik uyum+danışman teyidi |

300 TL tamponun yeterli olduğu, fiyatların değişmediği veya satın almanın
onaylandığı iddia edilmez. Araç aritmetik ve kayıt tutarlılığını denetler;
URL yazılmış olması tek başına gerçek satıcı fiyatını doğrulamaz. Bu adımlar
tamamlanana kadar AC-22/AC-23/AC-27 PASS olamaz. Sipariş veya satıcı iletişimi
bu teslimin kapsamı dışındadır.

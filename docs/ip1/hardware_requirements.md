# Fiziksel doğrulama teknik gereksinimleri

Kullanıcı piyasa araştırmasını ve alternatifli Excel tedarik listesini ayrıca
hazırlamıştır. Bu belge onları tekrar üretmez; başvuru ekipmanlarının teknik
rollerini ve seçim sonrası doğrulanacak uyumluluk kapılarını tanımlar.
Bu çalışmada ürün/satıcı seçilmedi, fiyat teyit edilmedi ve sipariş verilmedi.
Excel dosyası repository'ye sağlanmadığı için içeriği doğrulanmış sayılmaz.

| Kalem | Minimum teknik gereksinim / amaç | Yazılım, arayüz ve güç | Uyumluluk / muadil kabul / risk ve B planı |
| --- | --- | --- | --- |
| 1 ARM Linux SBC | Nominal4GB RAM, ARM Linux desteği, Wi-Fi, Gigabit Ethernet; kolektör/worker ve koordinasyon rolü | Desteklenen Linux image, cgroup CPU/RAM, Docker ve tc/netem; Ethernet/Wi-Fi sürücüsü; Python3.12+ ortamı | Seçilen OS/arch için image ve WfBench build teyidi; muadil aynı işlevleri sağlamalı. Thermal/SD/driver riski; emülasyon ana deneyleri fiziksel tedariki beklemez. |
| 3 ESP32-C6 sınıfı kart | Wi-Fi ve sensör sınıfı telemetri, sınırlı yerel görevler | ESP-IDF veya doğrulanmış eşdeğer SDK; kartın USB/UART programlaması ve beslemesi; Linux/Docker varsayılmaz | Flash/RAM, gerekli GPIO ve karşı protokolle birlikte doğrulanır. Muadil aynı radyo/arayüz/firmware desteğini sağlamalı; ek USB kablo/port gereksinimi seçilen karttan çıkarılır. |
| USB-C27W adaptör | SBC'nin belgelenmiş voltaj/akım profilini kararlı sağlayan besleme | Sadece toplam W etiketi yeterli değildir; USB-C/PD negotiation, kablo akım kapasitesi ve takılı çevrebirim yükü doğrulanır | SBC/model seçilmeden kesin uygunluk verilmez; yetersiz profil veya kablo düşümü under-voltage yaratabilir. Muadil board üreticisinin güç profilini karşılamalı. |
| Aktif soğutucu | Sürekli CPU yükünde throttling'i sınırlama | Seçilen SBC mekanik montajı, fan güç çıkışı ve sürücü kontrolü | Soğutucu/board mekanik uyumu ve fan akımı ölçülür; uyumsuz parça yerine uygun montaj/airflow seçilir, ölçüm yükü azaltılır. |
| 64GB microSD | Linux image ve kısa yerel ölçüm logları | SBC boot desteği, dayanım ve kararlı I/O; checksum'lı imaj | Aynı kapasite yeterli olmayabilir; üreticinin boot önerisi ve yazma kararlılığı gerekir. Loglar host'a aktarılır; sınırsız ham pcap SD'de biriktirilmez. |
| USB kablo/bağlantı seti | Programlama, veri ve güç | Data-capable USB; konektör/pinout, GPIO logic seviyeleri ve güç kapasitesi seçilen kartlara uygun | Charge-only kablo reddedilir; mevcut host port sayısı/hub ihtiyacı Excel seçimiyle teyit edilir. Muadil aynı veri ve akım özelliğini sağlamalı. |
| USB güç/akım ölçer | Güç beslemesi ve enerji yükünü gözlemleme | Gereken voltaj/akım ölçüm aralığı, çözünürlük ve USB-C/PD pass-through | DUT beslemesini bozmadığı, örnekleme ve kalibrasyon belirsizliği doğrulanır. Muadil aynı profil/akımı taşımalı; yoksa enerji metriği NOT_MEASURED kalır. |

[Espressif resmi ürün kaydı](https://www.espressif.com/products/socs/esp32-c6)
ESP32-C6'nın160MHz'e kadar RISC-V,512KB SRAM ve2.4GHz Wi-Fi6 sınıfını belgeler.
Kart düzeyindeki flash/USB/besleme seçime göre değişir. Bu kaynak bir SBC ile
MCU'nun aynı kapasitede worker veya kritik voter sayılmasını desteklemez.
[Raspberry Pi güç dokümanı](https://www.raspberrypi.com/documentation/computers/raspberry-pi.html#power-supply)
modelden modele farklı akım ihtiyaçlarını gösterir; örnek olarak Pi5 için5A
profilinin gerekliliği 27W etiketinden tek başına çıkarılamaz. Bu örnek,
belirli marka/model satın alma zorunluluğu değildir.

## Rol ve güvenlik uygulanabilirliği

```mermaid
flowchart LR
  H[Deney hostu: emülasyon ve kayıt] -. planlanan fiziksel doğrulama .-> L[1 Linux ARM SBC]
  L -. Wi-Fi veya belgelenmiş seri protokol .-> M1[ESP32-C6 sensör 1]
  L -. aynı ortak protokol .-> M2[ESP32-C6 sensör 2]
  L -. aynı ortak protokol .-> M3[ESP32-C6 sensör 3]
```

SBC koleksiyon, kaynak ölçümü, ağır crypto/provider denemesi ve Linux worker
rolünü taşıyabilir. Bu rol onu bütün rutin görevlerin tek atayıcısı veya tek
truth deposu yapmaz. MCU'larda bounded telemetry, sensör görevleri ve belleğe
sığdığı doğrulanan güvenlik işlemleri planlanır. Sabit çekirdek/quorum üyeliği
sayıca her fiziksel cihazdan değil, yetenek ve güvenlik koşullarından seçilir.
Tek SBC+3 MCU topolojisi çok Linux worker'lı dağıtık güvenlik deneyinin yerine
geçmez; ana4–8 node koşulları Docker/Linux emülasyonunda planlanır.

İlk aşamada PQC güçlü Linux edge düğümlerinde çalışacaktır. ESP32-C6 kartları
ARM SBC üzerindeki ağ geçidi (gateway) üzerinden katılacaktır. Gateway–ESP32
bağlantısı ayrıca korunacak, Linux tarafındaki güvenli oturumun bu bağlantıyı
da koruduğu varsayılmayacaktır. Doğrudan ESP32-C6 üzerinde PQC yalnızca ikincil
bir fizibilite deneyidir. Yeniden katılım için [H3 iptal denetimi](hypothesis_metrics.md)
uygulanacaktır.

PQC için ML-KEM [FIPS203](https://csrc.nist.gov/pubs/fips/203/final) ve
ML-DSA imza rolü ayrı değerlendirilir. TLS/provider uyumluluğu, en kötü durum
heap/stack, sertifika zinciri boyutu, handshake parçalanması, ticket depolama,
iptal kontrolü ve yeniden bağlantı gecikmesi cihaz üzerinde ölçülmeden MCU
PQC desteği verilmiş sayılmaz. Desteklenmeyen profil SUPPORT_PENDING olarak
kalır. Ağır işlem SBC'ye alınırsa MCU-end-to-end güvenlik ölçümüyle aynı sonuç
adı kullanılmaz. Satın alma hazırlığı için teknik seçim, gerçek fiyat/KDV/kargo,
Excel referansı ve danışman teyidi birlikte gerekir.

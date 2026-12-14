# İP 1 Tasarım Doğrulama Raporu — G-1.4

14 Aralık2026. Sorumlu: Fatmanur Bulut. İş paketi1, Sprint2. Planlanan efor
16saattir; bu sayı harcanan gerçek süre olarak kaydedilmez. Paket danışman
incelemesine teknik kaynak olmak üzere hazırlanmıştır; akademik onay bekler.

## 1. Yönetici özeti

Hibrit dağıtık mimari, ortak modeller ve G-1.3 kaynak uygunluğu pilotu üzerinde
algoritma kıyas ve ölçüm protokolü hazırlandı. G-1.4'te scheduler veya deney
motoru geliştirilmedi. Teslimler Türkçe tasarım belgeleri, sürümlü JSON
sözleşmeleri, hafif offline validation/metrik araçları ve sentetik regresyon
testleridir. Temel açık kapılar gerçek G-1.4a review, danışman onayı, veri
kalite kapısı ve fiziksel ürün uyumudur.

## 2. Projenin amacı

Kesintili edge ortamında rutin görev atamasını, görev girdilerinin kısa
bağlantılarda taşınmasını ve güvenli yeniden bağlantı maliyetini birlikte
araştıran donanımdan bağımsız middleware tasarlanır. Kaynak, risk ve girdiye
erişimi birleştiren yaklaşımın faydası gelecekte kontrollü deneyle sınanacaktır.

## 3. Araştırma problemi

Anlık kaynak kıtlığı, parçalanmış ağ bilgisi ve veri konumu karar kalitesini
etkiler. Güncel global state'in veya gerçekleşmiş görev süresinin bedelsiz
bilindiği bir kıyas gerçek problemi çözmez. H1 atama sonucuna, H2 veri sırasına,
H3 eşdeğer güvenlikte yeniden bağlantıya odaklanır; bu estimand'lar ayrıdır.

## 4. İP 1 kapsamı

G-1.1 mimari/zarf ve fencing ön deneyi, G-1.2 modeller, G-1.2a senkronizasyon
incelemesi, G-1.3 workload uygunluğu, G-1.4 kıyas/tasarım raporu birlikte
izlenir. G-2.1 erken entegrasyonu ayrıca değerlendirilir, İP1 zorunlu teslimi
sayılmaz. G-1.3a, G-1.4a, G-1.5 ve G-1.5b sahipleri değiştirilmedi.

## 5. Sistem mimarisi

Geçici koordinatör özet/koordinasyon sağlar; rutin kararlar yerelde sürebilir.
Kritik sahiplik yetenekli voter çekirdeği, quorum/epoch/lease/fencing ve kaynakta
eski yan etki reddini gerektirir. Mevcut şema ve ön deney bu üretim çekirdeğinin
kendisi değildir. [Mimari sınır ve diyagram](README.md) planlanan bileşenleri
ayırır; [fairness belgesi](comparison_fairness.md) ortak güvenlik guard'larını tanımlar.

## 6. Görev ve veri modelleri

TaskDefinition, ResourceRequirements, InputRequirementRef/InputBinding,
ContentManifest, ExecutionState ve AuthorityEvent kullanılır. Mantıksal görev,
yürütme girişimi ve yetkili kabul ayrı kimlik/olaydır. CPU millicore, bellek
byte, tahmini süre ms; kaynak CPU-time s olarak ayrıca raporlanır. Mevcut
modeller değiştirilmedi; [izlenebilirlik](requirements_traceability.md) kanıtları bağlar.

## 7. Karşılaştırılacak algoritmalar

Static ve Greedy somut proje varyantları olarak donduruldu. HEFT merkezi
released-DAG batch stratum'unda; CBBA haberleşme/uzlaşma koşulu sağlanınca ek
kıyas olacaktır. CC-OPI arXiv referansı VERIFIED; edge uyarlaması koşulludur.
Önerilen yöntem provisional kaynak/risk/girdi/kuyruk skorudur. Kaynaklar,
özgün/uyarlanmış ayrımı ve uygulanabilirlik [algoritma analizindedir](algorithm_comparison.md).

## 8. Karar anı bilgi varsayımları

Karar t'ye kadar bilinen immutable veya yaş denetimli bilgiye dayanır.
23 temel bilgi türü, UAV'ye özgü ek alanlar ve altı yasak gelecek bilgi türü
JSON ve [matriste](decision_time_information.md) tanımlıdır. Free global state,
gelecekteki task/network olayı ve henüz ölçülmemiş gerçek süre kullanılamaz.
Tahmin lineage metadata'sı training/past-only olmalıdır. G-1.3
ResourceRequirements.estimated_compute_ms alanı da replay-türevi olabildiği
için ham domain nesnesi algoritmaya açılmaz; bağımsız prior cost tablosu gerekir.

## 9. Önerilen yaklaşım

Önce hard uygunluk, ardından normalize skor uygulanması planlanır. Örnek
0.30 kaynak,0.20 risk,0.30 girdi,0.20 kuyruk ağırlıkları akademik optimum
iddiası değildir. Sınırlar/ağırlıklar training/pilot'ta seçilip test öncesi
freeze edilir. A1/A2/A3 skor gruplarını kaldırır; safety guard'ları aynı
kalır. [Tasarım](proposed_method_design.md) eksik veri ve sıfır payda durumunu açıklar.

## 10. Adil karşılaştırma protokolü

Aynı pair'de workload/arrival/DAG/resource/input/topology/network/security
koşulları sabittir. Yalnız yöntem, H3'te aynı profil içinde handshake mode'u
değişir. Bilgi toplama, mesajlaşma ve koordinasyon maliyeti ölçülür. Yöntem
sırası randomize edilir; başarısız/atanamamış task'lar kaybolmaz. Uygulanamaz
hücre otomatik sıfır skor sayılmaz. `validate_pair` bu kontrolleri denetler.

## 11. H1 ölçüm yöntemi

Birincil completion ratio, cutoff'a kadar yetkili kabul edilen benzersiz
görev/sunulan benzersiz görevdir. Failed/unassigned/cancelled paydada kalır.
Retry bir görevi çoğaltmaz; aynı acceptance replay'i tekilleşir, çatışan otorite
kanıtı reddedilir. Latency/quantile, makespan, throughput, duplicate, karar ve
kaynak/iletişim maliyeti [metrik sözleşmesinde](hypothesis_metrics.md) tanımlıdır.

## 12. H2 ölçüm yöntemi

Başlangıçta eksik girdili cohort dondurulur. Contact bitmeden bütün gerekli
blokları doğrulanmış hazır olanların oranı birincildir. Fixed/Adaptive ana;
Deadline/Utility per Byte ek kıyastır. Shared blok bir kez useful byte, birden
çok görev için readiness kazancı verebilir. Kısmi/bozuk veri readiness sayılmaz.
Başlangıç girdileri bağlanamıyorsa satır atmak yerine koşul hazırlığı başarısızdır.

## 13. H3 ölçüm yöntemi

İstekten güvenli uygulama verisinin gönderilebilir olduğu milestone'a kadar
süre ölçülür. Full−resumption farkı pozitifse resumption lehinedir. Başarısız
bağlantı latency'si null; başarı/fallback oranları ayrıca sunulur. Kimlik ve
iptal politikası korunur, early_data kapalıdır. Classical/hybrid/PQC-only
özellikleri gerçek stack/cihaz desteği teyit edilince ayrı strata'da koşar.

## 14. İş yükü üretimi ve G-1.3 pilot bulguları

Geçmiş G-1.3 kanıtı14.295.731 Alibaba satırı,12.794 geçerli örnek task,
3.491 job;54/54 pilot workflow ve720/720 yürütme içerir. Risk1 normal/fallback
çalışmasında medyan RAM azalması%43,46 raporlanmıştır. Bunlar yeni G-1.4
sonuçları veya H1/H2/H3 doğrulaması değildir. Mevcut hash kanıtları yeniden
doğrulanır. G-1.5 onayı olmadan dataset validated diye adlandırılmaz.

## 15. Deney matrisi

Seçilmiş4 H1,3 H2,2 H3 senaryosu; scenario-treatment başına30 bağımsız tekrar
hedeflenir. Minimum660 hedef+22warmup=682 koşu; nominal genişletilmiş1800+60=1860.
Uygulanabilirlik kapısı gerçek yürütmeden önce sağlanmalıdır. Süre/depolama
varsayımlarıyla minimum31s31dk/992MiB, genişletilmiş89s54dk/2790MiB öngörülür.
[Deney tasarımı](experiment_design.md) tam faktöriyel patlamayı ve çift sayımı önler.

## 16. İstatistiksel analiz planı

Bağımsız birim replication'dır; task'lar pseudo-replication için kullanılamaz.
%95 paired bootstrap GA ve koşulu sağlandığında paired permutation önceliklidir;
t-test/Wilcoxon varsayımlara bağlı duyarlılık analizidir. H1'in iki baseline'a
ayrı üstünlüğü gerekir. Önceden ilan edilen karşılaştırma ailelerinde Holm,
başarısız/eksik run ve aykırı değer politikası [planda](statistical_analysis_plan.md)
açıklanır. Henüz p-value/CI/etki sonucu yoktur;30 tekrar güç garantisi değildir.

## 17. Donanım gereksinimleri

Bir Linux ARM SBC ile üç ESP32-C6 sınıfı MCU farklı rol ve kapasite taşır.
MCU üzerinde Docker/Linux veya doğrulanmamış PQC desteği varsayılmaz.
Güç/USB-C profili, soğutucu montajı, microSD ve gerçek TLS heap/stack uyumu
seçim sonrası doğrulanır. [Teknik gereksinimler](hardware_requirements.md)
marka zorunluluğu koymaz. Kullanıcının ayrı Excel tedarik çalışması tekrar üretilmedi.

## 18. Bütçe doğrulaması

Başvuru tahsisi11700TL; proje belgesindeki12000TL sınırına göre300TL kalır.
Decimal ile birim×adet, satır/genel toplam, KDV/kargo ve fark tutarlılığı
araçlaştırıldı. Güncel fiyatlar null; piyasa/ürün uyumu/satın alma hazırlığı
PENDING. [Bütçe belgesi](budget_verification.md) kullanıcının ayrı hazırladığı
Excel'in burada incelenmediğini ve mevcut plan fiyatının güncel quote olmadığını belirtir.

## 19. Gereksinim izlenebilirliği

[İzlenebilirlik matrisi](requirements_traceability.md) her dar gereksinimi
mevcut kaynak, test/kanıt, risk, sahip ve sonraki adımla bağlar. PASS tasarım
sözleşmesine ait olabilir; production runtime için ayrıca NOT_IMPLEMENTED
veya PARTIAL satırı vardır. G-1.2a bulguları kapanmış gibi gösterilmez.

## 20. Riskler ve B planları

CC-OPI edge adapter gecikirse ana Static/Greedy/Proposed kıyası korunur;
koşulu sağlanmayan ek yöntem ayrıca açıklanır. G-1.3 Risk1 planı algoritma
kıyasından önce ortak preflight ile seçilir, yönteme özel kolaylaştırma yapılmaz.
Donanım gecikirse Linux emülasyonu sürer. Gerekirse20–50node/HDC ek kapsamı
ertele, ana üç hipotez ile fiziksel doğrulamayı önceliklendir.

## 21. Geçerlilik tehditleri

Sınırlı tekrar, seçilmiş Alibaba motiflerinin kopyalanması, sentetik RAM,
seri WfBench pilotu, bilgi tazeliği, host contention, cache/sıra ve eşdeğer
olmayan güvenlik profili tehditlerdir. Collector metadata doğrulaması kaynağın
bilerek yalan beyanını kanıtlayamaz. Test/train leakage, incomplete-pair
latency seçimi ve yanlış payda ciddi yanlılıklardır; protokol bunları açıkça ele alır.

## 22. Açık kalan kararlar

G-1.4a gerçek review, İP1 akademik kapanışı, G-1.5 validated dataset,
karşılaştırıcı implementasyonları, global acceptance/uzlaştırma kaynağı,
network/I/O runner ve kripto/cihaz destek matrisi açıktır. Normalizasyon
sınırları, pilot workload yoğunluğu ve precision/power hedefi test öncesi
kesinleşmelidir. Bunlar G-1.4 teknik belgelerinin hazır olmasını engellemez.

## 23. Danışmandan beklenen onaylar

İkincil yöntemlerin koşullu kapsamı, ana deney senaryoları ve30 tekrar/power
planı; H3 eşdeğer güvenlik ve failure estimand'ı; ekipman uyumu/bütçe quote'u;
üniversite laboratuvarı/ödünç cihaz erişimi ve İP1 milestone kapanışı beklenir.
Bu raporda danışman adına approval verilmez.

## 24. Sonuç

G-1.4, araştırma tasarımı ve offline doğrulama paketini teslim eder. Mevcut
uygulama, geçmiş deney, yeni sentetik test, tasarım kararı ve gelecekteki
hipotez deneyleri ayrı tutulmuştur. Kabul durumu [teslim dosyasında](g1.4_handover.md)
29 madde üzerinden izlenir; dış akademik onaylar PENDING kalır.

## 25. Kaynakça

- [Proje önerisi](../../TUBITAK_2209A_Edge_Proje_Onerisi%20%282%29.docx): hipotezler, İP/sorumluluk,30 tekrar, ekipman bütçesi.
- Topcuoglu, Hariri, Wu (2002), [HEFT özgün makale DOI](https://doi.org/10.1109/71.993206).
- Choi, Brunet, How (2009), [CBBA DOI](https://doi.org/10.1109/TRO.2009.2022423), [MIT arşivi](https://dspace.mit.edu/entities/publication/b0bf0a05-be3b-433b-9f4b-ce314ed5178b).
- Liu, Zhang (2026), [CC-OPI arXiv v1](https://arxiv.org/abs/2609.19208v1); doğrulanmış preprint, edge adapter henüz yok.
- Rescorla (2018), [RFC8446 TLS1.3](https://www.rfc-editor.org/rfc/rfc8446.html).
- NIST (2024), [FIPS203 ML-KEM](https://csrc.nist.gov/pubs/fips/203/final); KEM ile imza rolü ayrıdır.
- [NIST paired observations](https://www.itl.nist.gov/div898/handbook/prc/section3/prc311.htm), [R p.adjust / Holm](https://search.r-project.org/R/refmans/stats/html/p.adjust.html).
- [Espressif ESP32-C6](https://www.espressif.com/products/socs/esp32-c6), [SBC güç dokümanı](https://www.raspberrypi.com/documentation/computers/raspberry-pi.html#power-supply).
- [G-1.3 geçmiş pilot raporu](../workloads/pilot_results.md), [mimari/veri sözleşmeleri](g1.4_repository_analysis.md).

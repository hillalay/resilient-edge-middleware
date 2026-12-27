# Karar anı bilgi sözleşmesi

Karar t, deney kolektörünün göreli monoton ms zamanıdır. Bir düğümün UTC
`observed_at` değeri olay sırası veya sahiplik yetkisi değildir. Aşağıdaki
matris proje karşılaştırıcılarının planlanan veri görünümüdür; özgün yöntem
hakkındaki kaynak özeti [algoritma belgesindedir](algorithm_comparison.md).

R=REQUIRED, O=OPTIONAL, U=UNAVAILABLE. PROHIBITED ayrı altı satırda bütün
algoritmalara uygulanır. Kaynağın erişilebilirliği ile freshness ayrıdır:
[JSON matris](../../experiments/g1.4/configs/information_assumptions.json)
`access`, `required`, `freshness`, `ttl_ms`, `source` alanlarını taşır.
DERIVED eğitim/geçmişten tahmin; CACHED son alınmış snapshot demektir.

| Bilgi | Static | Greedy | HEFT | CBBA | CC-OPI koşullu | Proposed |
| --- | --- | --- | --- | --- | --- | --- |
| Görev kimliği | R | R | R | R | R | R |
| Geliş zamanı | R | R | O | O | O | R |
| Bağımlılıklar | R | R | R | O | O | R |
| Tahmini süre | O | R | R | R | R | R |
| Geçmiş süreler | O | O | O | O | O | O |
| Öncelik | O | O | O | O | O | R |
| CPU gereksinimi | R | R | O | O | O | R |
| RAM gereksinimi | R | R | O | O | O | R |
| Toplam kaynak | O | O | R | O | O | R |
| Kullanılabilir kaynak | R | R | O | R | O | R |
| Yerel kuyruk | O | R | O | R | O | R |
| Komşu snapshot | O | O | O | R | R | R |
| Güncel toplanmış global snapshot | U | U | R | U | U | U |
| Tahmini iletişim maliyeti | O | R | R | O | O | R |
| Girdi boyutu | O | R | R | O | O | R |
| Girdi konumu | O | O | O | O | O | R |
| Girdi erişimi | R | R | O | O | O | R |
| Bağlantı geçmişi | O | O | O | O | O | R |
| Bağlantı riski tahmini | O | O | O | O | O | R |
| Son gözlem zamanı | R | R | R | R | R | R |
| Bilginin yaşı | R | R | R | R | R | R |
| Plan sürümü | R | R | R | R | R | R |
| Yürütme geçmişi | O | O | O | O | O | O |
| Özgün fiziksel görev/araç durumu | U | U | U | U | R; edge'de yok | U |
| Görev zamanı/saat varsayımı | U | U | U | U | R; mapping açık | U |

Hard CPU/RAM/kapabilite ve girdi/dependency safety wrapper'ı, algoritmanın O
bilgi alanından bağımsız olarak bütün yöntemlere uygulanır. Makine matrisinin
algoritmaya açtığı bilgi, güvenlik katmanının ayrı tuttuğu yetki kanıtı değildir.
A1/A2/A3 bilgi ve safety görünümü A0 ile aynıdır; yalnız skor grubu kaldırılır.

## Nedensellik ve maliyet

Frozen TaskDefinition alanları IMMUTABLE; hash/sürümle bağlanır ve dinamik
kaynak reklamı gibi 1 saniyede eskimez. Dinamik kaynak, neighbor/global snapshot
ve bağlantı bilgisi için normalize gözlem yaşı TTL sınırı başlangıçta 1000 ms'dir (provisional).
Collector dönüşümü güvenilir değilse uzak observed_at ile yaş kıyaslanmaz;
bilgi güncel varsayılmaz, yöntem bekler veya ilgili senaryoda uygulanamaz olur.

Her kayıtta `data_cutoff_ms <= observed_ms <= received_ms <= t <= expires_ms`
olmalı. Tahminin `fit_cutoff_ms <= observed_ms` olması ve `estimation_basis` değerinin
training_only veya observed_history olması gerekir. Tahminin ileriye ilişkin
hedef penceresi bulunabilir; bunun gerçek geleceği bildiği iddia edilemez.
Validator zaman/lineage metadata tutarlılığını sınar; yanlış beyan edilmiş bir
collector'ın veriyi gerçekte nereden ürettiğini kriptografik olarak kanıtlamaz.

Süre, bağlantı riski ve iletişim maliyeti tahminlerinin üçünde de
`estimation_basis` ve `fit_cutoff_ms` zorunludur. `scope`, bilginin
edinildiği kapsamı gösterir. `global_state` için `collected_global`,
`neighbor_state` için `connected_component` kullanılır. Önbellekten yeniden
okunan uzak bilgi ilk edinme kapsamını ve pozitif `acquisition_cost_bytes`
değerini korur. Tekrar okuma yeni bir ağ aktarımı sayılmaz. Gerçekten yerel
bilginin ağ maliyeti sıfır olabilir. HEFT'in tam snapshot toplama, timeout ve dağıtım
maliyeti; CBBA/CC-OPI teklif/eşitleme mesajları ayrı ölçülür. Başlangıç roster ve
plan yayın maliyeti her yöntemde aynı şekilde kaydedilir; kesinti arkasındaki
güncel global durum ücretsiz doldurulamaz. Pinned başlangıç koşulları ayrı
setup maliyeti olarak raporlanır; runtime yenileme maliyeti ölçüm penceresindedir.

## Altı ortak yasak

1. Gelecekteki kopmanın gerçek zamanı (`future_disconnect_time`).
2. Gelecekte gerçekleşecek ağ durumu (`future_network_state`).
3. Henüz yürütülmemiş görevin gerçekleşmiş süresi (`unmeasured_actual_duration`).
4. Henüz sunulmamış görevin geliş bilgisi (`future_arrivals`).
5. Bölünme arkasındaki güncel global durum (`partition_hidden_current_global_state`).
6. Gelecekteki sonuç (`future_result`).

Alibaba `trace.original_duration_seconds`, replay yükü hazırlayan evaluator'a
aittir. Algoritmaya plan JSON'unun trace/benchmark bölümü ham olarak verilmez.
G-1.3 `ResourceRequirements.estimated_compute_ms` alanı da replay hedefinden,
dolayısıyla gerçek trace penceresinden türetilmiş olabilir. Alan adında
estimated geçmesi onu sızıntısız bir prior tahmin yapmaz. Bu alan doğrudan
karşılaştırıcılara sunulamaz. Execution planı ve fingerprint'i korunurken
algoritmaya yalnız izinli kimlik/constraint alanları ve ayrı training-only
maliyet tablosu açılmalıdır; ham TaskDefinition nesnesini bütün alanlarıyla
iletmek de bu protokolü ihlal eder. Bu karar görünümünü üretecek gerçek
runner/estimator bağdaştırıcısı henüz uygulanmış değildir ve deney ön koşuludur.
Önce training job/scenario partition'ında fit edilmiş süre tahmini oluşturulur,
sonra yalnız karar görünümüne aktarılır. Aynı job'ın kopyaları train/test'e
bölünmez. Ağ izi dosyası ve henüz gerçekleşmemiş netem olay listesi evaluator'da
kalır; algoritma yalnız olay gerçekleştikten sonraki ücretli gözlemi alır.

Minimum H1 batch'inde tüm görevler t=0'da sunulur, sıralama task_id/öncelik ile
kararlıdır. Online gelişler ikincil, ayrı stratum'dur; HEFT için önceden bilinen
gelecek gelişler verilmez. CC-OPI'nin özgün keşif/zaman/fizik kuralları
sağlanmıyorsa yöntem INAPPLICABLE veya ADAPTATION_PENDING olur. Bunlar ölçülmüş
başarısız koşu ya da completion_ratio=0 olarak kodlanmaz.

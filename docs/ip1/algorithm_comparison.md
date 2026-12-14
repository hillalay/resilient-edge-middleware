# Algoritma karşılaştırması

Bu görev yöntemleri ve kıyas koşullarını sabitler; altı yöntemin production
implementasyonunu teslim etmez. Makine registry'sinde tüm karşılaştırıcılar
NOT_IMPLEMENTED. Kaynak doğrulaması, algoritmanın middleware'e uygulanmış
veya deneyde üstün bulunmuş olduğu anlamına gelmez.

## Özgün akademik tanımlar

**HEFT — Heterogeneous Earliest-Finish-Time.** H. Topcuoglu, S. Hariri,
M.-Y. Wu, *Performance-effective and low-complexity task scheduling for
heterogeneous computing*, IEEE TPDS 13(3), 260–274, 2002.
[DOI](https://doi.org/10.1109/71.993206),
[özgün makalenin üniversite kopyası](https://disco.ethz.ch/courses/fs14/seminar/paper/Jochen/4.pdf).
Bağımlı görevleri upward rank ile sıralar; işlemci seçiminde boş aralığa
yerleştirmeyi de dikkate alan en erken bitişi kullanır. Amaç schedule length'i
azaltmaktır. Bilinen DAG, işlemci başına tahmini iş süreleri ve iletişim
maliyetleri merkezi planlama girdileridir. Makalenin merkezi, statik DAG
bağlamı kesintili online edge ortamının kendiliğinden çözümü değildir.

**CBBA — Consensus-Based Bundle Algorithm.** H.-L. Choi, L. Brunet,
J. P. How, *Consensus-Based Decentralized Auctions for Robust Task Allocation*,
IEEE Transactions on Robotics 25(4), 912–926, 2009.
[DOI](https://doi.org/10.1109/TRO.2009.2022423),
[yazar kurumunun kaydı ve makalesi](https://dspace.mit.edu/entities/publication/b0bf0a05-be3b-433b-9f4b-ce314ed5178b).
Yerel bundle oluşturma ile komşuların kazanan teklif bilgisi üzerinde
uzlaşmasını birleştirir. Fayda skoru ve haberleşme varsayımları teorik
sonuçların koşuludur. Çoklu görev seçimi destekler; özgün bundle sırası,
genel edge DAG dependency acceptance veya kritik quorum/fencing ile aynı
sözleşme değildir. Kalıcı bölünmede küresel çakışmasızlık varsayılmaz.

**CC-OPI — Communication-Constrained Online Performance Impact.**
Biao Liu, Tong Zhang, *CC-OPI: Online Distributed Task Allocation for UAV
Swarms under Communication Constraints*, arXiv:2609.19208v1, 16 Eylül 2026.
[Birincil metadata](https://arxiv.org/abs/2609.19208v1),
[tam metin](https://arxiv.org/html/2609.19208v1).
Başlık, yazarlar ve içerik bağımsız olarak okundu: VERIFIED (preprint;
hakemli yayın onayı iddia edilmez). Olay tetiklemeli online karar,
fiziksel icrayla iç içe pazarlık, konumsal yerellik/deadline maliyetleri,
non-preemptive eylem kilidi, sürümlü tamamlanma eşitlemesi ve emergency pool
tanımlanıyor. Özgün modelin senkronize fiziksel saat, fiziksel görev durumu
ve yeni görevlerin gelişte küresel keşfi varsayımları edge'e doğrudan
aktarılmaz. Yerel sayaç değişikliği, başka düğümün sayacıyla toplam sıra
kurmak veya yetkili sonuç kabulü üretmek için kullanılamaz.

**Static ve Greedy** tek bir kanonik yayının algoritma adı değildir. Burada
iki açık proje baseline'ı tanımlanır; HEFT veya CBBA'nın yerine aynı adla
basitleştirilmiş skor geçirilmez. Önerilen yöntem de proje tasarımıdır;
nihai araştırma algoritması ve ağırlıkları akademik olarak doğrulanmış değildir.

Karmaşıklık için uygulamaya bağlı nitelikler: DAG büyüklüğü, aday sayısı,
bundle sınırı, consensus turu ve yeniden planlama sıklığı ayrı ölçülecektir.
Farklı hesaplama modelleri için tek bir doğrulanmamış Big-O tablosu verilmez.

## Projede dondurulan varyantlar ve uygulanabilirlik

| Yöntem | Somut karar / amaç | Bilgi ve maliyet | DAG ve kopma davranışı | Durum |
| --- | --- | --- | --- | --- |
| Static | task_id SHA-256 ile önceden sabitlenen yetenek uyumlu sıralı roster'a modulo; en düşük deterministik indeks. Kaynak skoruna göre remap yok. Timeout'ta önceden sabit ring'deki bir sonraki işçi. | Roster/plan başlangıç maliyeti tüm yöntemlere eşit yüklenir; hedefin güncel hard resource/erişim teyidi ücretlidir. | Yalnız kabul edilmiş predecessor sonrası dispatch; erişilemeyen veya uygunsuz hedef bekler. | Ana H1 baseline, plan |
| Greedy | Her hazır görev için `queue_wait_ms + estimated_compute_ms + missing_input_bytes/estimated_bytes_per_ms`; en küçük tahmini bitiş. | Yerel/ücretli komşu snapshot, kaynak ve girdi konumu; bulunamayan transfer hızı adayı belirsiz yapar. | Her karar anında yerel en iyi seçim; bölünme arkasında görünmeyen düğüm teklif edilmez. | Ana H1 baseline, plan |
| HEFT | Upward rank + insertion EFT, batch DAG. | Merkezi toplama turu, eksik snapshot beklemesi, hesaplama ve dağıtma maliyeti ölçülür. | Tüm batch görevleri t=0'da sunulmuş ve tahminler eğitimden gelmiş olmalı. Koordinatör kaybında merkezi replan yok; oracle snapshot yok. | Bağlı ve bilgi koşulları sağlanan stratum |
| CBBA | Bundle marjinal faydası + kazanan teklif consensus; bundle limiti ve convergence budget pilot öncesi dondurulacak. | Teklif/uzlaşma/yeniden deneme baytları ve tur sayıları dahil. | DAG dispatch guard ortak; kalıcı bölünmede global consensus başarısı varsayılmaz. Kısmi bileşen sürümü ayrı uyarlama adı ister. | Geçici haberleşme/convergence koşuluyla ek kıyas |
| CC-OPI | Özgün UAV maliyet/eylem/mesaj durumları önce korunmalı; edge adapter ayrıca tanımlanmalı. | Fiziksel konumun girdi yakınlığına dönüşümü, saat/keşif maliyeti ve sürüm eşlemesi henüz doğrulanmadı. | Edge verisi fiziksel görev kanıtı yerine geçmez; farklı tamamlanma/clock sözleşmesiyle özgün algoritma adı altında sonuç verilmez. | Referans VERIFIED; edge karşılaştırıcısı BLOCKED |
| Proposed | Hard uygunluk sonrası kaynak/risk/girdi/kuyruk skoru; ağırlıklar provisional. | Yalnız t'ye kadar alınmış, yaş denetimli ölçüm ve eğitimde fit edilmiş tahmin. | Component-local karar ve rutin yeniden atama; kritik sahiplik ortak güvenlik kapısına bağlı. | Ana H1 hipotez adayı, plan |

## Tetik, sıralama ve ortak policy

Hazır görevler `(priority desc, arrival_ms asc, task_id asc)` sırasıyla
sunulur. Greedy/Proposed skor eşitliği `worker_node_id` sözlüksel sırayla
çözülür. HEFT rank eşitliği task_id, EFT eşitliği worker_node_id; CBBA kazanan
teklif eşitliği worker_node_id ile çözülür. CC-OPI bağlayıcısı özgün protokol
sırasını değiştirecekse ayrı isim/sürüm gerekir; bu açık karar Hilal review'undadır.

Dispatch'te capability, millicore/byte uygunluğu ve kabul edilmiş dependency;
start'ta bütün bağlanmış girdilerin doğrulanmış hazır olması tüm yöntemlerde
zorunludur. Bu kurallar algoritma fayda fonksiyonunun parçası olarak kaldırılmaz.
Ortak başlangıç planı: bilgi ilanı 1000 ms, runtime claim timeout 30000 ms,
çalışan girişim heartbeat 10000 ms, en fazla iki ek girişim; değerler pilotla
seçilecek provisional parametrelerdir. Rutin timeout yeni algoritma kararı
isteyebilir; yalnız current claim'e heartbeat işler. Mevcut rutin motor
kararı doğrular; algoritmalar onun yerine yeni sahiplik otoritesi yaratmaz.

Kritik görevler ana H1 rutin/RESTART stratum'una katılmaz. Kritik deneyler,
quorum/epoch/lease/fencing ve kaynakta yan etki denetimi uygulanana kadar
NOT_IMPLEMENTED. İdeal/oracle bilgiyle isteğe bağlı teorik referans ayrı
etiketlenir ve ana hipotezin başarı testine alınmaz.

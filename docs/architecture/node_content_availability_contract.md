# G-1.2 / Phase 6.3 — Düğümde içerik erişilebilirliği ve girdi hazırlığı

`NodeContentAvailability`, bir düğümün belirli bir manifest için gözlem anında
bildirdiği doğrulama durumunu taşır. `assess_input_readiness`, daha önce
çözümlenmiş girdi bağını, seçilen manifesti ve hedef düğümün gözlemini birlikte
değerlendirir. Sonuç `InputReadiness` olarak temsil edilir. Tüm modeller ve
hesaplar Python 3.12 üzerinde dondurulmuş dataclass ve saf doğrulama yaklaşımını
kullanır. [İçerik manifesti](content_manifest_contract.md) · [Girdi bağı](task_input_output_contract.md)

## Gözlem alanları ve kaynak kapsamı

| Alan | Tip, birim ve kapsam |
| --- | --- |
| `node_id` | `str`. Yerel içeriği gözlemleyen ve değerlendirmede hedef olarak kullanılan düğüm. |
| `manifest` | `ContentManifest`. Doğrulamanın raporlandığı tam sıralı tanım. `content_hash` bu alandan okunur. Parçalama kapsamı `manifest.layout_key` ile belirlenir. |
| `verified_chunk_hashes` | SHA-256 dizisi. Düğümün başvurulan manifestteki hash ve boyuta göre doğruladığını bildirdiği benzersiz chunk kimlikleri. Küçük harfle ve sıralı tuple olarak saklanır. |
| `content_verified` | `bool`. Düğüm tam ham içeriğin beklenen SHA-256 ile eşleştiğini bildirdiyse `True`. Bu değer için bütün manifest chunk'larının raporda olması gerekir. |
| `observed_at` | Saat dilimi bilgili `datetime`. Düğümün bildirdiği fiziksel gözlem zamanı, UTC olarak saklanır. |
| `source_incarnation_id` | `str`. Düğümde gözlem üreten süreç örneğinin kimliği. Süreç yeniden başladığında çağıran yeni bir kimlik sağlar. |
| `source_revision` | Negatif olmayan `int`, birimsiz. Çağıranın `(node_id, content_hash, chunk_size_bytes, source_incarnation_id)` akışı içinde verdiği sayaç. |

Phase 6.1'in `layout_key = (content_hash, chunk_size_bytes)` anahtarı korunur.
Gözlem tam manifestle eşleşir. Aynı anahtarla çelişen sıralı chunk listeleri
geldiğinde bir liste için bildirilmiş tam doğrulama öbürüne aktarılmaz. Python
modeli immutable manifesti referansla tutar. Taşıma katmanı ileride tam kaydı
veya aynı kayıtla güvenilir biçimde eşleşen bir referansı kullanabilir.
v1 JSON her düğüm raporunda tam manifesti taşır. 64 KiB parçalı 1 GiB içerik
için doğrulanmış hash listesi boş bir rapor yaklaşık 1,66 MB JSON üretir.
İP3, kısa temas deneylerinde manifest tekrarının maliyetini ölçmekten ve
tam manifest eşleşmesini koruyan taşıma yaklaşımını belirlemekten sorumludur.

Hash'ler Phase 3–6 ortak normalizasyonundan geçer. Normalizasyon sonrasında
tekrar eden hash'ler ve manifestte bulunmayan hash'ler reddedilir. Tek bir hash,
manifestteki aynı boyutlu birden fazla chunk konumunu karşılayabilir.
Kurucu raporun yapısal tutarlılığını denetler. Gerçek bayt kontrolü Phase 6.1
fonksiyonlarının sorumluluğundadır. Kaynak güvenilirliği ve yetkili sonuç
kabulü ayrı koşullara bağlıdır.

`source_revision` yalnız kendi akışında yorumlanır. Daha yüksek bir revizyonda
yerel bayt sayısı önbellek tahliyesi nedeniyle azalabilir. Yeni süreç örneği
sayacı sıfırdan başlatabilir. UTC gözlem zamanından global sıralama veya
güncellik çıkarılmaz. Geçerli gözlemi seçmek ve yürütme öncesi gerçek yerel
erişimi yeniden kontrol etmek çalışma zamanına aittir.

## Hazırlık durumları ve bayt hesabı

`assess_input_readiness`, hedef `node_id`, mantıksal `task_id`, `input_id` ve
protokolün `chunk_size_bytes` değerini alır. Bağın görev ve girdi kimliğini,
seçilen manifestin içerik ve düzen kimliğini, gözlemin hedef düğüm ve tam
manifest eşleşmesini doğrular. Sağlanan kayıtlar çelişiyorsa hata verir.
Gözlem kendi manifestini taşısa da seçilen manifestin yerini tutmaz.

`InputReadiness` doğrudan oluşturulurken, `dataclasses.replace` ile yeniden
oluşturulurken ve JSON alanları Python modeline dönüştürülürken aynı
doğrulamadan geçer. Kurucu kaynak gözlemin düğümünü, tam manifestini ve
parçalama düzenini denetler. Bilinen durumda hazırlık durumunu, konumları ve
mantıksal bayt toplamlarını gözlemden yeniden hesaplayıp verilen değerlerle
karşılaştırır. Bilinmeyen durumda bu ölçümler `None` kalır.

| `status` | Anlamı | `data_ready` | Konumlar ve bayt sayıları |
| --- | --- | --- | --- |
| `unresolved_input` | Geçerli girdi bağı sağlanmadı. | `None` | `None` |
| `manifest_unknown` | Bağ var, seçilen manifest yok. | `None` | `None` |
| `observation_unknown` | Manifest var, hedef gözlemi yok. | `None` | `None` |
| `no_verified_chunks` | Boş olmayan içerik için yerelde hiç doğrulanmış parça olmadığı bildirildi. | `False` | Kesin gözlem değerleri |
| `partial` | Bazı parça konumları doğrulandı. | `False` | Kesin gözlem değerleri |
| `awaiting_content_verification` | Eksik parça yok, tam içerik doğrulaması bildirilmedi. | `False` | Eksik mantıksal bayt `0` |
| `verified` | Tüm içerik için doğrulama bildirildi. | `True` | Eksik mantıksal bayt `0` |

`verified_chunk_positions` ve `missing_chunk_positions` sıfır tabanlı manifest
konumlarıdır. `available_verified_bytes` ve `missing_logical_bytes` ilgili
konumlardaki boyutları toplar. Örneğin 2, 2 ve 1 baytlık üç parçada birinci ve
ikinci konum aynı hash'i taşıyorsa, o hash'in yokluğu 4 eksik mantıksal bayt
demektir. `estimate_transfer_bytes` bir hedef için eksik `(chunk_hash,
size_bytes)` çiftlerini tekilleştirir. Bu örnekte ilk iki konum için 2 baytlık
tek aktarım hesaplanır. Eşdeğer eksik chunk'lar farklı girdiler arasında da
tekilleştirilir. Düğüm bir chunk'ı yeniden kullandığında, seçilen manifest
için hash ve boyut eşleşmesine dayanan bir gözlem sağlar.

Aktarım tahmini, değerlendirmelerin aynı hedefe, parçalama yapılandırmasına
ve süreç örneğine ait olmasını ister. Her girdi bir değerlendirmeyle, her
kaynak akışı bir gözlemle temsil edilir. Bir gözlem farklı girdiler için
yeniden kullanılabilir. Çağıran aynı karar anında kullanılabilecek
gözlemleri seçer. Girdilerden birinin eksik bayt miktarı bilinmiyorsa toplam
tahmin `None` kalır.

Boş içerik için konum kümeleri ve bayt miktarları boştur veya sıfırdır. Gözlem
sağlandığında tam SHA-256 doğrulaması bildirilinceye kadar durum
`awaiting_content_verification` olarak kalır. Hazırlık kararı oran hesabına
dayanmaz. Veri hazırlığı dışında bağımlılık, kaynak, güncel yerel erişim ve
yetki koşulları da yürütmeden önce denetlenir.

## Phase 4 bayt özeti

`derive_input_availability_observation`, yalnız bilinen bir değerlendirmeden
`InputAvailabilityObservation` üretir. Görev, girdi ve düğüm kimliklerini,
beklenen hash ve boyutu, doğrulanmış mantıksal baytı ve aynı UTC gözlem zamanını
taşır. Çağıran `source_incarnation_id` ve `source_revision` değerlerini
`(node_id, task_id, input_id, expected_content_hash, source_incarnation_id)`
akışı için ayrıca verir. İçerik düzeni akışındaki sayacın kapsamı farklıdır.

`source_incarnation_id`, özetin sayacını tutan sürecin kimliğidir ve kaynak
gözlemden kopyalanmaz. Yeniden başlayan bir süreç, önceki sürecin diskte kalan
gözlemini okuyabilir. Eski kimlik kopyalansaydı yeni sürecin `0` numaralı özeti
eski akışa girer ve o akıştaki `57` numaralı özetin gerisinde kalırdı.
Parçalama düzeni bağlamı, özeti kullanan sonraki taşıma katmanında saklanır.
Özet, tam doğrulama sonucunu taşımaz.
[Dağıtık durum sözleşmesi](distributed_state_contract.md)

## H1 ve H2 ölçümleri

- **H1.** Aday düğüm için veri hazırlığı, eksik mantıksal bayt ve tekilleştirilmiş
  aktarım tahmini kaydedilebilir. Karar katmanı bunları kaynaklar, kopma riski
  ve yetkiyle birlikte kullanır. Deney sonucu, sunulan görevler arasında
  tamamlanan benzersiz mantıksal görevlerin oranıdır.
- **H2.** Eşleştirilmiş deneyler aynı başlangıç gözlemleri ve temas süresiyle
  başlar. Temas başında girdisi eksik olan görevlerden, bağlantı kesilmeden
  önce tüm girdileri veri açısından hazır olanlar sayılır. Bilinmeyen
  başlangıç durumları ayrı raporlanır. Sıfır eksik bayt ve bekleyen tam
  doğrulama, hazır girdi olarak sayılmaz.
- **Bayt ölçüleri.** Mantıksal eksik bayt, girdi konumlarının toplamıdır.
  Fiziksel aktarım tahmini, hedef için tekilleştirilmiş ham chunk yüküdür.
  Gerçek ağ baytı taşıma katmanında ölçülür ve paketleme, güvenlik ek yükü
  ve yeniden iletimleri de içerebilir.

[TÜBİTAK proje önerisi, §2.4, §2.5 ve §2.7](<../../TUBITAK_2209A_Edge_Proje_Onerisi (2).docx>)

## Nihai JSON Schema ve veri sözlüğü

Phase 7 v1 şeması tam manifest ve süreç örneğini `NodeContentAvailability`
içinde taşır. Veri sözlüğü yedi durum değerini, konum ve bayt birimlerini,
`null`, boş dizi ve sıfır ayrımını ve iki revizyon kapsamını tanımlar. Tam
manifest ve bağ eşleşmesi ile tam doğrulama iddiasının parça kapsamı uygulama
düzeyinde denetlenir. `InputReadiness` yerel hesap sonucudur.
[JSON Schema sözleşmesi](json_schema_contract.md) · [Veri sözlüğü](data_dictionary.md)

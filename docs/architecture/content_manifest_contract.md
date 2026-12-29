# G-1.2 / Phase 6.1 — İçerik manifesti ve chunk sözleşmesi

`ContentManifest`, görev girdisi veya çıktısı olarak kullanılabilen bir ham bayt
dizisini ve sabit boyutlu chunk düzenini tanımlar. `ChunkDescriptor`, manifestteki
bir konum için beklenen parça kimliğini ve boyutunu taşır. Aynı içerik farklı
görevler ve yürütme girişimleri tarafından kullanılabilir.

## Alanlar ve kimlik kapsamları

| Model | Alan | Tip, birim ve anlam |
| --- | --- | --- |
| `ChunkDescriptor` | `chunk_hash` | `str`. Parçanın ham baytlarının SHA-256 özeti. Parçanın kimliği konumdan ve görevden bağımsızdır. |
| `ChunkDescriptor` | `size_bytes` | Pozitif `int`. Parçanın ham bayt cinsinden boyutu. |
| `ContentManifest` | `content_hash` | `str`. İçeriğin tüm ham baytlarının SHA-256 özeti. İçerik kimliği parçalama boyutundan ve görevden bağımsızdır. |
| `ContentManifest` | `size_bytes` | Negatif olmayan `int`. İçeriğin toplam ham bayt sayısı. |
| `ContentManifest` | `chunks` | Sıralı `ChunkDescriptor` dizisi. Kurucu diziyi tuple olarak saklar. Sıfır tabanlı konum, öğenin dizideki yerinden gelir. |
| `ContentManifest` | `chunk_size_bytes` | Pozitif `int`. Parçalama yapılandırmasının bayt cinsinden sabit parça boyutu. Pilot varsayılanı 64 KiB (65.536 bayt). |

Özetler, Phase 3 ve Phase 4'teki hash alanlarıyla aynı biçimi kullanır. Öneksiz
64 ASCII onaltılık hane kabul edilir ve küçük harfle saklanır. SHA-256, içerik
için tüm ham baytlara, chunk için yalnız ilgili parçanın ham baytlarına uygulanır.
Özete manifest metni, parça özetleri veya görev kimlikleri girmez.

## Parçalama düzeni

- İlk chunk sıfırıncı bayttan başlar. Son chunk dışındaki her parça tam olarak
  `chunk_size_bytes` boyutundadır. Son parça 1 ile `chunk_size_bytes` arasında
  (uçlar dahil) olabilir. Parça boyutlarının toplamı `size_bytes` ile eşleşir.
- Aynı `chunk_hash` birden fazla konumda bulunabilir. Tek bir manifest içindeki
  tekrarlar aynı `size_bytes` değerini taşır ve her konum toplama ayrı katılır.
- Boş içerikte toplam boyut sıfır, `chunks` boş tuple ve `content_hash`, boş
  bayt dizisinin SHA-256 özetidir. Sonunda sıfır baytlık parça eklenmez.

`layout_key`, `(content_hash, chunk_size_bytes)` çiftidir. Sabit boyutlu bu
sözleşmede aynı baytlar için farklı parça boyutları, aynı içerik kimliğiyle ayrı
düzen anahtarları üretir. Örneğin `abc`, 2 bayt ayarında `ab` ve `c`, 3 bayt
ayarında tek parça olarak tanımlanır. Deney veya protokol, kullanılan parça
boyutunu bir kez seçer ve manifest seçerken bu değerle eşleşme arar. Kurucuda
varsayılan değerin dışında bir boyut açıkça verilebilir. Gelecekte taşınan
manifestte bu alanın açıkça serileştirilmesi gerekir.

Bir manifestin yapısal olarak geçerli olması, düzen anahtarının benzersiz bir
kayıt olduğunu kanıtlamaz. Aynı anahtarla farklı tanımlar alındığında
[çakışma kuralı](#manifest-çakışması) uygulanır. Parça
konumları ve erişilebilirlik, seçilen düzen kapsamında yorumlanır. Tüketici
doğrulanmış bir chunk'ı, hedef manifestteki hash ve boyut eşleştiğinde başka
bir içerik veya düzende de kullanabilir.

## Manifest çakışması

Aynı `layout_key` için farklı `size_bytes` veya farklı sıralı `chunks` listesi
gelmesi bir bütünlük hatasıdır. `content_hash` tüm baytları kapsadığı için aynı
içerik ve parça boyutu tek bir doğru listeye karşılık gelir.

- Çakışan manifestlerden hiçbiri seçilmez. Geliş sırası, zaman veya çoğunluk
  ölçüt olamaz.
- Çakışma raporlanır ve bu listeleri gönderen kaynaklar şüpheli işaretlenir.
- Doğru manifest yalnızca `content_hash` değeri doğrulanmış tam içerikten
  yeniden hesaplanarak belirlenir.

## Doğrulama sınırları

Her iki model `frozen=True` ve `slots=True` özellikli Python 3.12
dataclass'ıdır. Kurucu tipleri, hash biçimini ve yapısal kuralları denetler.
Yanlış tip `TypeError`, geçersiz değer `ValueError` üretir. Sayısal alanlar
`bool` kabul etmez. Kurucunun aldığı bilgi beklenen değerleri tanımlar.

Gerçek baytlar çağıran tarafından sağlandığında iki saf fonksiyon kullanılabilir.

- `verify_chunk(descriptor, data)` bir `bytes` değerinin uzunluğunu ve
  SHA-256 özetini denetler.
- `verify_content(manifest, chunks)` sıralı bir `bytes` dizisi alır. Önce parça
  sayısına, ardından her konumdaki boyut ve özete bakar. Parçaları kopyalayıp
  birleştirmeden tam içeriğin SHA-256 özetini hesaplar ve `content_hash` ile
  karşılaştırır. Parça sayısı, konuma göre boyut veya özet ya da tam içerik
  özeti uyuşmazsa `False` döndürür.

Doğrulama sonuçları modele yazılmaz. Başarılı doğrulama, verilen baytların
beklenen manifestle eşleştiğini gösterir. Beklenen manifestin güvenilirliği,
düğümde gelecekte erişilebilirlik ve görev sonucunun kabulü ayrı sorumluluklardır.

## Sonraki aşamalarla entegrasyon

- Girdi bağı, Phase 3'teki `(task_id, input_id)` ve `InputRequirementRef` ile
  ilişkilendirilir. Bilinen `content_hash` ve `size_bytes` kısıtları seçilen
  manifestle karşılaştırılabilir. Bağımlı girdiler ileride üreticinin yetkili
  olarak kabul edilmiş çıktısı üzerinden içerikle ilişkilendirilebilir.
  [Görev tanımı ve bağımlılıklar](task_definition_and_dependencies.md)
- Phase 6.3'te düğüm gözlemi seçilen tam manifestle karşılaştırılır. Sıralı
  parçalar mantıksal bayt hesabını, eşdeğer `(chunk_hash, size_bytes)`
  çiftleri tekilleştirilmiş aktarım tahminini belirler.
  [Düğümde içerik erişilebilirliği](node_content_availability_contract.md)
- Çıktı paketleri içerikleri `content_hash` ile, sonuç kabulü görev kapsamındaki
  çıktıyı `ResultAcceptance.output_manifest_id` ile referanslayabilir.
  [Yetki olayları sözleşmesi](authority_event_contract.md)
- Protokol ve blok deposu, manifest seçimini yapar, [çakışma kuralını](#manifest-çakışması)
  uygular ve kabul edilecek toplam bayt ve chunk sayısı sınırlarını belirler. Nihai JSON
  Schema ve taşıma biçimi ayrıca tanımlanır.

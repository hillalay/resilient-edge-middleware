# Adil karşılaştırma ve güvenlik sınırı

Bir eşleştirilmiş deney bloğunda tek bağımsız değişken yöntemdir. H3'te aynı
kriptografik profil içinde yöntem full/resumption'dır. Workload, geliş
sırası, DAG, kaynak talepleri, ilk veri yerleşimi, düğüm sayısı/topoloji,
CPU/RAM kotaları, ağ izi, kayıp/gecikme/bant genişliği, measurement window,
seed, güvenlik ve metrik sürümü sabittir. H1 varyantlarında aynı rutin/RESTART
güvenlik sınıfı kullanılır. [Manifest şeması](../../experiments/g1.4/schemas/experiment.schema.json)
ve `validate_pair` bu alanların değişmesini reddeder. Pair_id tek başına eşleme
kanıtı değildir; bütün dondurulmuş alanlar karşılaştırılır.

## Deney hazırlığı

1. G-1.5 kalite onaylı kaynak gerektiğinde onayı bekle; mevcut aday veriyle
   yapılan yalnız uygunluk pilotu açıkça ayrı etiketlensin.
2. Training/pilot job ve ağ senaryolarını held-out test'ten ayır. Kaynak
   gereksinimlerini ve tahmin modelini test sonucu görülmeden dondur.
3. Her replication için workload, offered task sırası, input layout, başlangıç
   state ve gerçek uygulanacak network trace canonical hash'lerini üret.
4. Aynı pair_id içindeki yöntemler için aynı seed/trace/koşulları kullan;
   yöntem sırasını ayrı deterministik randomization stream'iyle değiştir.
5. Önceden belirlenen warmup'u ölçümden ayır; konteyner/state/cache'i ilan
   edilen cold/warm stratum'a göre sıfırla. Cache etkisini yöntem sırasına bağlama.
6. Kapalı measurement window sonunda snapshot al; başarısız/atanamamış işleri
   ve eksik/bozuk kanıtı sakla. Yalnız başarılı görev loglarını raporlama.

Minimum H1, t=0'da yayımlanmış aynı batch'i kullanır. Sonradan geliş ayrı
bir stratum'dur; o stratum HEFT'e geleceği açma hakkı vermez. Merkezi toplama
ve dağıtma, dağıtık teklif ve consensus, retry, discovery, state sync ve
security baytlarının hepsi ilgili kategoriye yazılır. Kaynak kullanımı,
karar gecikmesi ve iletişim maliyeti completion farkıyla beraber raporlanır.

## Algoritma ile middleware sınırı

```mermaid
flowchart TD
  V[Karar t: yalnız izinli bilgi] --> E[Ortak capability ve hard CPU RAM uygunluğu]
  E -->|uygun| A[Planlanan yöntem: skor veya sabit kural]
  E -->|uygun değil| W[Bekle; uygunluk yoksa atama yok]
  A --> O[Ortak sınıfa uygun sahiplik denetimi]
  O --> D[Kabul edilmiş dependency ve bağlanmış girdi]
  D --> R[Mevcut rutin motorla atama / start entegrasyonu]
  R --> C[Yetkili kabul olayı kolektörü]
  C --> M[Offline ölçüm]
```

TaskStateObservation.COMPLETED veya ExecutionState.SUCCEEDED tek başına
kabul değildir. Yeni scheduler'lar TaskDefinition/ResourceRequirements'ı
ve aynı input-binding/accepted-result sözleşmesini tüketmelidir. A1 kaynak
skorunu kaldırır; capability ve hard millicore/byte predicate'i kaldırmaz.
A3 girdi skorunu kaldırır; girdi doğrulaması olmadan execution başlatmaz.

Kritik quorum/epoch/lease/fencing, oy veren üyelik ve kaynakta yan etki
fencing'i hız kazanmak amacıyla kapatılamaz. Bunlar gerçekleşmeden kritik
karşılaştırma başlamaz. Rutin/RESTART için duplicate execution mümkündür;
mevcut rutin motorun tek mantıksal kabul noktası/süreç ömrü sınırı korunur.
Çok düğümlü H1 için sonuç kabulü/uzlaştırma kaynağı ayrıca uygulanmalı ve
review edilmelidir. Offline kolektör, üretim sisteminde tek koordinatör
veya yeni küresel sahiplik otoritesi kurmaz. Çatışan otorite kanıtı ölçüm
hatası olarak saklanır; kazanan uydurulmaz.

## Bilgi eşitsizliği ve uygulanamaz yöntem

HEFT için erişilebilir merkezi snapshot; CBBA için ilan edilmiş iletişim ve
convergence budget; CC-OPI için fiziksel durum/keşif/saat semantiği yoksa ana
stratum'da yöntem uygulanamazdır. Eksik bilgi yüzünden çalıştırılmayan hücre
NOT_APPLICABLE/ADAPTATION_PENDING olarak tabloda kalır; otomatik sıfır skor
verilmez. Karşılaştırma yalnız ortak uygulanabilir senaryolarda yapılır ve
kapsam kaybı ayrıca raporlanır. Oracle referansı farklı tablo ve etiket alır.

HDC isteğe bağlıdır. Risk kestiricisi temel EWMA/sabit geçmiş göstergesiyle
başlayabilir; önerilen yaklaşımın kazanması için HDC zorunlu varsayılmaz.
İzole 20–50 düğümlü simülasyon genişleme seçeneğidir; minimum hedef değildir.

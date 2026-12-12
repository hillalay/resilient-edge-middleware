# G-1.1 — Hibrit mimari, düğüm rolleri ve mesaj protokolü

Bu belge G-1.2 sözleşmelerinin (`task_lifecycle`, `task_security_and_transferability`, `authority_event_contract`,
`distributed_state_contract`) üstüne oturur ve onların açıkça mesaj zarfına bıraktığı alanları tanımlar:
mesaj kimliği, taşıyıcı gönderici, protokol sürümü, imza ve yeniden iletim bilgisi. Alan adları (`fencing_token`,
`membership_configuration_id`, `security_class`, `execution_id`, `output_manifest_id`) G-1.2 ile aynıdır.

## 1. Düğüm rolleri

Roller işlevdir, ayrı makine değildir; bir düğüm birden fazlasını üstlenebilir.

| Rol | Görev | Yapamayacağı |
| --- | --- | --- |
| **İşçi** | Görevi yürütür, yerel rutin iddia (`RoutineOwnershipClaim`) taşır, kritik görevde `fencing_token`'ı her etki ve sonuç mesajına koyar. | Kendi kendine kritik yetki üretemez. |
| **Oy veren çekirdek** | Sabit üyelikli (`membership_configuration_id`) küçük küme. Kritik sahiplik verme/devir için çoğunluk oyu verir. | Azınlıkta kalan taraf yeni token/üyelik üretemez. |
| **Geçici koordinatör** | Bağlı bileşendeki üyelik ve durum özetini toplar, duyuruları kolaylaştırır. | Tek atayıcı veya tek gerçek kaydı değildir. Kaybı rutin kararları durdurmaz. Yetki kaynağı sayılmaz. |
| **Kaynak / sonuç toplayıcı** | Kritik yan etkiyi uygular ve sonucu kabul eder. İki yerde de token'ı denetler. | Token'ı kendisi üretmez. |

Koordinatör seçimi açık karardır (bkz. 6): önerilen kural, bağlı bileşendeki en yüksek yeteneğe sahip düğümün
süreli (term) üstlenmesi ve yetkisinin yalnızca koordinasyonla sınırlı olmasıdır.

## 2. Mesaj zarfı (v1.0)

Şema: `schemas/message_envelope.schema.json` (JSON Schema 2020-12).

| Alan | Anlam |
| --- | --- |
| `envelope_version` | `"1.0"`. |
| `message_id` | Taşıma katmanı kimliği (UUID). Domain `event_id`'sinden bağımsızdır. |
| `sender_node_id` | Taşıyıcı gönderici. Kararı bildiren `issuer_node_id`'den farklı olabilir. |
| `sent_at` | Bilgi amaçlı UTC saat. Sıralama/yetki bundan çıkarılmaz. |
| `msg_type` | Aşağıdaki tür. |
| `in_reply_to` | Yanıtlanan `message_id` veya `null`. |
| `attempt` | Yeniden iletim sayacı (≥1). Aynı `message_id` ile tekrar gönderilebilir. |
| `membership_configuration_id` | Göndericinin bildirdiği üyelik yapılandırması. |
| `signature` | `{alg, key_id, value}` veya `null`. İmza G-5.x'te devreye girer. |
| `payload` | `msg_type`'a göre domain verisi. |

| `msg_type` | Payload | Durum |
| --- | --- | --- |
| `authority.event` | G-1.2 `AuthorityEvent` (`event_type`: ownership_granted, ownership_transferred, lease_renewed, ownership_released, ownership_revoked, result_accepted, cancellation_confirmed) | şemada tanımlı, deneyde kullanılıyor |
| `quorum.decision` | `decision_id`, görev, sahip, yapılandırma, `fencing_token`, `scope`, `votes[]` | şemada tanımlı, deneyde kullanılıyor |
| `effect.apply`, `result.submit` | görev, sahip, `fencing_token`, `security_class` (+ `execution_id`, `output_manifest_id`) | şemada tanımlı, deneyde kullanılıyor |
| `membership.hello`, `task.announce/bid/assign`, `quorum.request/vote`, `lease.renew`, `result.ack`, `state.delta/pull`, `block.request/chunk` | G-2.x, G-3.x ile kesinleşecek | yalnızca tür adı ayrıldı, payload serbest |

Taşıma: prototipte JSON/HTTP. gRPC için aynı alanlar `.proto`'ya birebir taşınabilir. ESP32 ağ geçidi ve hata ayıklama
kolaylığı nedeniyle önce JSON önerilir. gRPC kararı G-2.1 sonrasına bırakıldı.

## 3. Lease / epoch / fencing temel akışı

`epoch` terimi ön deneyde kullanıldı. Kalıcı ad G-1.2'deki **`fencing_token`**'dır (görev başına monoton, pozitif).

Kurallar:

1. **Rutin görev:** yerel iddia yeterlidir, çakışma kabul edilir. Sonuç, görev başına tekilleştirilir (ilk kabul, sonrakiler `duplicate`).
2. **Kritik verme:** yalnızca oy veren çekirdeğin çoğunluğunu taşıyan `quorum.decision` ile olur. Kaynak, karar ile yetki olayının beş alanını
   (`task_id`, `owner_node_id`, `membership_configuration_id`, `fencing_token`, `scope`) eşleştirir. Uyuşmazlık reddedilir.
3. **Kritik devir:** `fencing_token` bir öncekinden tam **+1**, `predecessor_authorization` mevcut yetkiyi göstermeli.
4. **İki seviyeli denetim:** hem `result.submit` (sonuç kabul noktası) hem `effect.apply` (kritik yan etkiyi uygulayan kaynak) token'ı denetler.
5. **Desteklenen olaylar (ön deney):** alıcı yalnızca `ownership_granted` ve `ownership_transferred` işler. Diğer `event_type` değerleri (ör. kritik `lease_renewed`) `422 unsupported_event_type` ile açıkça reddedilir. Lease yenileme kuralı G-2.2 ile tanımlanacak.
6. **Reddetme kodları:** `409 stale_token` (eski), `409 unknown_future_token` (kaynağın bilmediği yeni), `403 wrong_owner`, `403 no_quorum`,
   `409 non_monotonic_token`, `403 no_authority`.
7. **Lease güvence değildir:** süre dolunca işçi kendini durdurmaya çalışır, ama güvenlik zamandan değil token denetiminden gelir.
   Saat sapması ve yenileme kuralları G-2.2'nin açık kararıdır.
8. **Quorum yoksa** yeni kritik verme/devir bekler. Manuel onay quorum yerine geçmez.

```mermaid
sequenceDiagram
  participant A as İşçi A
  participant V as Oy veren çekirdek
  participant R as Kaynak/Toplayıcı
  participant B as İşçi B
  V->>R: quorum.decision + authority.event (A, token 1)
  A-xR: ağ koptu, A çalışıyor, lease doldu
  V->>R: quorum.decision + authority.event (B, token 2, önceki=1)
  B->>R: effect.apply + result.submit (token 2) → kabul
  A->>R: effect.apply (token 1) → 409 stale_token
  A->>R: result.submit (token 1) → 409 stale_token
```

## 4. Ön deneyin kapsamı

`experiments/g11_fencing/` — 6 senaryo × 30 tekrar yerel modda tamamlandı (S1 rutin duplicate, S2 devir sonrası eski token, S3 yetersiz oy,
S4 yanlış sahip/gelecek token, S5 monoton olmayan token, S6 desteklenmeyen olay türü). 180 denemenin tümü beklenen kararı verdi. S2'de devir kararından yeni sahibin sonucunun
kabulüne kadar medyan 151 ms (max 184 ms) ölçüldü. Bu değer süreç başlatma gecikmesini içerir, performans bulgusu sayılmaz. Docker sürümü
(`run_docker.sh`) yazıldı, çalıştırılıp doğrulanmadı.

Doğrulanmayanlar: gerçek konsensüs, lease zamanlayıcısı, gerçek ağ kayıpları, imza, ölçek, çoklu sink.

## 5. G-1.1a için inceleme soruları (Hilal)

- Zarfın `sender_node_id` / `issuer_node_id` ayrımı G-1.2 modeline uyuyor mu?
- `fencing_token` pozitif ve görev başına +1 kuralı `CriticalOwnershipEvidence` doğrulamasıyla çelişiyor mu?
- `scope` değerleri (`grant_ownership`, `transfer_ownership`) ile enum üyeleri birebir mi?

## 6. Açık kararlar

| Konu | Karar sahibi / aşama |
| --- | --- |
| Koordinatör seçimi ve term süresi | G-2.1 |
| Quorum kararının çözümleme biçimi (şimdilik oy listesi) | G-2.1 / G-2.2 |
| Lease yenileme, saat sapması, güvenli durdurma kanıtı | G-2.2 |
| Olay kimliği kapsamı, aynı kimlik/farklı içerik, sıralama | G-3.1 |
| İmza algoritması ve anahtar dağıtımı | G-5.1 / G-5.2 |
| JSON ve gRPC kesin eşlemesi | G-2.1 sonrası |

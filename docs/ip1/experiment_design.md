# Tekrarlanabilir deney tasarımı

Bütün matrisler **PLANNED**, yürütme durumu NOT_IMPLEMENTED'dır. Bu görev
hafif offline validation teslim eder; production scheduler, netem runner,
blok senkronizasyonu veya TLS motoru geliştirmez. G-1.3 kanıtı kaynak
uygunluğunu destekler; aşağıdaki süre/depolama tahminleri ölçüm değildir.

## Seçilmiş senaryolar

| Hipotez / senaryo | Düğüm / kaynak | Workload veya temas | Ağ parametreleri ve gerekçe |
| --- | --- | --- | --- |
| H1-1 | 4 / low | Independent, hedef25 task, batch t=0 | RTT10 ms, loss0%,10Mbit/s; bağlı kontrol |
| H1-2 | 4 / low | Basit DAG, hedef25 task | RTT30 ms,loss1%,5Mbit/s;20s açık/20s kapalı |
| H1-3 | 6 / medium | Basit DAG, hedef25 task | RTT50 ms,loss1%,2Mbit/s; t30–60s partition |
| H1-4 | 8 / high | Basit DAG, hedef25 task | RTT50 ms,loss1%,2Mbit/s; koordinatör kaybı t45s |
| H2-1 | 4 / low | Aynı başlangıç eksik girdileri,10s temas | RTT20 ms,loss0%,2Mbit/s |
| H2-2 | 4 / low | Aynı başlangıç eksik girdileri,30s temas | RTT20 ms,loss0%,2Mbit/s |
| H2-3 | 4 / low | Aynı başlangıç eksik girdileri,20s temas | RTT50 ms,loss2%,1Mbit/s |
| H3-1 | 4 / low | Aynı peer/ticket ön koşulu,30s cutoff | RTT10 ms,loss0%,10Mbit/s |
| H3-2 | 4 / low | Aynı peer/ticket ön koşulu,30s cutoff | RTT50 ms,loss1%,5Mbit/s |

Değerler edge stresini kontrollü ayırmak için önerilmiştir; G-1.3 pilotuyla
bu ağ parametreleri doğrulanmış değildir. CPU/RAM profilleri mevcut G-1.3
low=500millicore/256MiB, medium=1000/512, high=2000/1024'tür. Bunlar node
quota hedefleridir; kullanılabilir kaynak anlık ölçülecektir. Girdi dağılımı,
yük yoğunluğu, kısa/uzun kesinti ve topoloji her senaryo içinde dondurulur.
Minimum plan tüm faktörlerin Kartezyen çarpımı değildir.

H1 workload_template_path var olan G-1.3 dosyasına başvurur; bu beş görevli
örnek doğrudan 25 görevlik ölçülmüş I/O workload'u sayılmaz. Gelecek pilotta
G-1.3 bütün-motif replikasyonu ve generate/validate ile profil bazında
materialize edilecek plan, geliş sırası ve gerçek input layout hash'leri
karşılaştırmadan önce dondurulmalıdır. Aynı senaryonun bütün yöntemleri aynı
nihai hash'i kullanır. TaskDefinition veya ResourceRequirements kopyalanmaz.
Mevcut CPU/RAM runner'ının input_refs desteği olmadığı için H1/H2 I/O runner
kapısı açıkça NOT_IMPLEMENTED'dır.

## Koşu sayıları ve tahmini bütçe

Her scenario-treatment için 30 bağımsız replication ve ek 1 warmup planlanır.
H3 treatment sayısı profil×mode'dur; iki mode aynı pair_id altında eşleşir.

| Plan | H1 ölçümlü hedef | H2 hedef | H3 hedef | Toplam hedef | Ek warmup | Warmup dahil |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Minimum | 4×3×30=360 | 3×2×30=180 | 2×1×2×30=120 | **660** | 12+6+4=22 | **682** |
| Genişletilmiş | 4×9×30=1080 | 3×4×30=360 | 2×3×2×30=360 | **1800** | 36+12+12=60 | **1860** |

Minimum H1: Static, Greedy, Proposed. Ek H1: HEFT, CBBA, CC-OPI ve A1/A2/A3;
A0, Proposed koşularının aynısıdır. Minimum H2: Fixed/Adaptive; genişletilmiş
Deadline/Utility per Byte ekler. H3 minimum classical, genişletilmiş hybrid ve
PQC-only ekler. Ek yöntemlerin, özellikle CC-OPI ve kripto profillerinin,
uygulanabilirlik kapıları sağlanmadan bu nominal üst sayı yürütme emri değildir.
Genişletilmiş toplam minimumu içerir; 660+1800 şeklinde çift sayılmaz.

Öngörülen seri koşu/reset süreleri H1=240s (180s pencere+60s reset), H2=90s
(en çok30s temas ve hazırlık/reset), H3=60s (30s cutoff+30s reset).
Öngörülen kompakt log alanı H1=2MiB, H2=1MiB, H3=0.5MiB/koşu.
Minimum 30.5 saat + warmup61dk = **31saat31dk**, **992MiB**;
genişletilmiş87saat + warmup174dk = **89saat54dk**, **2790MiB**.
Bunlar provisional kapasite tahminidir; görüntü/cache, ham pcap, training,
başarısız altyapı denemesi ve geliştirme eforunu kapsamaz. İlk uygunluk
pilotundan sonra gerçek boyut ve süreyle plan güncellenip sürümlenecektir.
G-1.4 için planlanan16saat efor bu deney yürütme bütçesiyle aynı kavram değildir.

## Kanıt, seed ve yürütme kapıları

[Altı matris](../../experiments/g1.4/README.md) senaryoları açık listeler;
`python -m edge_middleware.evaluation` sayıları ve referansları doğrular.
Replication seed'leri42001–42030; aynı pair içinde aynı workload/trace seed'i,
yöntem sırası için ayrı alt seed kullanılır. Her bağımsız replication yeni
süreç/state ve önceden seçilmiş bağımsız job/ağ örneği gerektirir. Sadece seed
etiketini değiştirip aynı deterministik izi30 defa çalıştırmak bağımsızlık
kanıtı değildir. Aynı replication içindeki algoritmalar eşleştirilir.

```mermaid
flowchart LR
  D[Kalite onaylı veri veya açık etiketli pilot adayı] --> P[Planlanan training ve pilot]
  P --> F[Parametre ve workload trace state hash dondurma]
  F --> G[Runner ve güvenlik applicability kapısı]
  G --> R[Planlanan randomize eşleştirilmiş tekrarlar]
  R --> C[Trusted collector ve cutoff snapshot]
  C --> V[Mevcut offline schema ve metrik validator]
  V --> A[Planlanan istatistiksel analiz]
```

Kritik görevler, 20–50 düğüm ölçekleme, online geliş ve HDC ikincil kapsamdır;
yedi aylık proje içinde ana üç hipotez ve fiziksel doğrulamanın önüne geçmez.

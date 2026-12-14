# G-1.3 mimarisi

G-1.3 görevinin önceki pilotu `G13.zip` arşivinde bulunur. Kaynak dosyaları bu modüle
kopyalanmadı. Tekrarlanabilir plan, DAG ve seri replay fikirleri, repository'nin
mevcut sözleşmeleriyle yeniden uygulandı.

```mermaid
flowchart LR
    A[Doğrulanmış Alibaba arşivi] --> B[CSV akışı ve job hash örneklemesi]
    B --> C[SQLite ile tam job gruplama]
    C --> D[Temizleme ve DAG doğrulama]
    D --> E[Deterministik iş yükü zarfı]
    F[Kota başına WfBench kalibrasyonu] --> E
    E --> G[TaskDefinition adapter]
    E --> H[Linux Docker pilotu]
    H --> I[Cgroup ve alt işçi kanıtı]
    I --> J[CSV, rapor ve grafikler]
```

`src/edge_middleware/workloads/trace.py` veri edinme/analizini, `plan.py`
üretimi ve ortak model adapter'ını, `cgroup.py` Linux sayaçlarını,
`runner.py` yerel benchmark replay'ini, `docker.py` host izolasyonunu sağlar.
`experiments/g13/pilot.py` deney tasarımını, `report.py` ölçüm raporlarını yönetir.
Veri hazırlama ve plan doğrulama macOS'ta çalışır; cgroup yürütücüsü Linux
konteynerinde çalışır. Python 3.12+ hedeflenmiştir.

Ortak `TaskDefinition`, `ResourceRequirements`, güvenlik/devredilebilirlik
enum'ları ve `validate_task_dependencies` yeniden kullanılır. İkinci bir Task
dataclass'ı yoktur. Workload zarfı yalnız benchmark/provenance bilgisini ekler.
Atama, lease, quorum, fencing, checkpoint, kritik sahiplik ve CRDT bu modülün
sorumluluğu değildir. Benchmark'taki hazır görev seçimi seri replay içindir;
dağıtık görev atama algoritması değildir.

Her workflow yeni bir Docker konteyneri/cgroup alır. CPU kapasitesi `--cpus`,
RAM `--memory`, swap `--memory-swap` ile gerçekten sınırlandırılır. Ağ kapalı,
root filesystem salt okunur, süreç sayısı sınırlı, Docker init etkin ve
capability'ler kaldırılmıştır. CPU worker sayısı fiziksel CPU kotası değildir.

WfBench 1.6'nın alt süreç çıkışını aktarmama davranışı nedeniyle PATH üzerinden
bir audit launcher kullanılır. Gerçek stress-ng aynı argümanlarla çalışır;
sessiz bayrak yerine metrics/verbose eklenir. CPU işçisi başlamadan önce
runner gerçek VM işçisinde istenen tahsisin en az %90'ını gözler. Bu hazırlık
maliyeti süreye dahildir. CPU alt süreç exit code'u, bogo ops ve raporlanan CPU
zamanı doğrulanır. WfBench'in CPU bitince VM grubuna gönderdiği SIGKILL
beklenen kapanıştır; erken VM çıkışı veya OOM başarı sayılmaz.

Normal ve fallback iş planları deney öncesi ayrı fingerprint ile dondurulur.
Her algoritmanın aynı seçilmiş dosyayı tüketmesi gerekir. Runtime durumu
iş yükü tanımına yazılmaz. Pilot H1'i doğrulamaz; iş yükü uygunluğunu ölçer.

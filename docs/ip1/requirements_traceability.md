# İP 1 gereksinim izlenebilirliği

Base9504140 ve G-1.4 değişiklikleri değerlendirilir. PASS yalnız satırın dar
iddiasına aittir; aynı konunun üretim algoritmasının tamamlandığı anlamına
gelmez. Baseline836 test yeniden koşuldu; G-1.3 benchmark kanıtı tarihsel,
G-1.4 config/metrik testleri yeni kanıttır.

| ID / görev | Gereksinim ve bileşen | Gerçek kaynak / kanıt | Sonuç | Açık risk, sorumlu ve sonraki işlem |
| --- | --- | --- | --- | --- |
| IP1-01 / G-1.1 | Geçici koordinatör, voter ve worker rolleri | docs/architecture/hibrit_mimari_ve_mesaj_protokolu.md | PASS: tasarım sözleşmesi | Dağıtık runtime tamamlanmış değil; Sıla/İP2 |
| IP1-02 / G-1.1 | Zarf ve yetki olay türü | schemas/message_envelope.schema.json; schemas/v1/authority.schema.json; tests/models/test_authority_event.py | PASS: yapısal şema/model | Authenticated transport ayrı G-5 kapsamı |
| IP1-03 / G-1.1 | Fencing ön deneyi ve sınırları | experiments/g11_fencing/README.md, sink.py, run_trials.py | PARTIAL | Tek sink ve oy listesi testi; gerçek consensus/lease değil; G-2.2 |
| IP1-04 / G-1.1 | Partition'da kritik yeni sahiplik quorum'a bağlı | docs/architecture/authority_event_contract.md | NOT_IMPLEMENTED: üretim kapısı | Model kanıtı quorum icrası değildir; kritik deney bloke |
| IP1-05 / G-1.2 | TaskDefinition/ResourceRequirements, millicore/byte/ms | src/edge_middleware/models/task_definition.py, resource_requirements.py; tests/models | PASS | Yeni model oluşturulmadı; Hilal tüketici review |
| IP1-06 / G-1.2 | DAG ve input/output referansları | task_dependencies.py, task_io.py; tests/models/test_task_dependencies.py, test_task_io.py | PASS: model validation | Runtime transfer henüz yok |
| IP1-07 / G-1.2 | Task state ile acceptance ayrımı | task_lifecycle.py, authority_event.py; tests/models/test_task_lifecycle.py | PASS: sözleşme | UTC gözlemleri yetki sırası değildir |
| IP1-08 / G-1.2a | Source incarnation ve sayaç kapsamı | docs/reviews/g-1.2a_senkronizasyon_incelemesi.md; task_state.py, execution_state.py, input_availability.py; schemas/v1/task-state.schema.json; tests/models, tests/schemas | PASS: model/şema alanı ve akış anahtarı | Süreç örnekleri arasında sıra tanımlı değil; kimlik üretimi ve günlük davranışı G-3.1; Sıla review'u bekliyor |
| IP1-09 / G-1.2a | Canonical record digest ve sürüm uyumu | Aynı inceleme; record_digest.py; tests/models/test_record_digest.py; json_schema_contract.md; sync/event_log.py; sync/sqlite_event_log.py; tests/sync | PARTIAL | Digest ve v1 taslak sürüm kuralı tanımlı. Olay günlüğü digest'i çakışma ve bozulma saptamada kullanır, SQLite sürümü kalıcıdır. TaskDefinition dizilerinin sıra kuralı ve zarfta payload_schema açık; G-1.3 plan hash'i kayıt digest'i değildir |
| IP1-10 / G-1.2a | Observation freshness | distributed_state_contract.md; evaluation/contracts.py validate_information | PARTIAL | Girdi gözlemi için alıcı monoton saat kuralı belgelendi, uygulanmadı; TTL değeri deneyle belirlenecek. Offline TTL kapısı var; production alıcı saat/taşıma garantisi yok |
| IP1-11 / G-1.3 | Alibaba ingestion ve DAG extraction | workloads/trace.py; tests/workloads/test_pipeline.py; docs/workloads/evidence/trace_summary.json | PASS: mevcut pipeline | Gerçek task süresi tahmin girdisi olarak sızdırılamaz |
| IP1-12 / G-1.3 | WfBench, gerçek kotası, fallback | experiments/g13/Dockerfile; workloads/runner.py,cgroup.py; pilot_results.md | PASS: tarihsel uygunluk kanıtı | 54/54,720/720,%43.46 H1/H2/H3 kanıtı değil |
| IP1-13 / G-1.3 | Determinism, modeller ve kaynak profilleri | plan.py; evaluation/contracts.py; tests/evaluation/test_contracts.py | PASS: offline uyum | Yeni I/O runner'ı gelecekte ayrı iş |
| IP1-14 / G-1.3a | Gerçek iş yükü çapraz incelemesi | evidence/task_dependencies.json; G-1.3 AC-25 | BLOCKED | Sıla'nın gerçek review'u bekliyor |
| IP1-15 / G-1.5 | Veri kalite kapısı ve validated dataset | docs/workloads/evidence/dataset_candidate_manifest.json | BLOCKED | Candidate, quality_gate_approved=false; Sıla'nın işi |
| IP1-16 / G-1.5b | Domain/task state kabul testleri | G-1.5b panel açıklaması | BLOCKED | Bu görevde Hilal'in kabul testleri geliştirilmedi |
| IP1-17 / G-2.1 | RoutineAssignmentEngine, LocalBid ve yaşam döngüsü | routine_assignment.py; tests/test_routine_assignment.py | PASS: erken entegrasyon | İP2 çıktısı; İP1 zorunlu teslimi değil |
| IP1-18 / G-2.1 | Timeout/reassign/idempotent kabul | Aynı kaynak/testler; tests/workloads/test_routine_contract.py | PASS: tek süreç kapsamı | Kalıcı/global tam bir kez kabul ve stop delivery yok |
| IP1-19 / G-1.4 | Algoritma ve karar bilgisi protokolü | algorithm_comparison.md; decision_time_information.md; configs | PASS: tasarım | Algoritmalar NOT_IMPLEMENTED; CC-OPI edge uyarlaması bekler |
| IP1-20 / G-1.4 | H1/H2/H3 ölçüm ve eşleme | hypothesis_metrics.md; evaluation/metrics.py,contracts.py; tests/evaluation | PASS: offline kurallar | Trusted collector/future runner koşulu; ölçülmüş hipotez sonucu yok |
| IP1-21 / G-1.4 | Matris ve istatistik ön plan | experiment_design.md; statistical_analysis_plan.md; matrix_summary | PASS: sayım/tasarım | Nominal660/1800 koşu; uygulanabilirlik/power pilotu gelecekte |
| IP1-22 / G-1.4 | Donanım teknik gereksinimi | hardware_requirements.md; configs/hardware_requirements.json | PASS: gereksinim | Seçilen gerçek ürün uyumu PENDING; Fatmanur/Excel ve danışman |
| IP1-23 / G-1.4 | Bütçe aritmetiği | budget_baseline.json; evaluation/budget.py; test_budget.py | PASS:11700+300=12000 | Ayrı hazırlanmış piyasa Excel'i bu paket içinde teyit edilmedi |
| IP1-24 / G-1.4a | Mimari/veri sözleşmesi çapraz incelemesi | g1.4a_review_checklist.md | BLOCKED | Hilal dolduracak; onay taklit edilmedi |
| IP1-25 / G-1.4 | Danışman doğrulaması | design_validation_report.md | PENDING | Hazırlanmış rapor teslimdir; danışman onayı değildir |

Mevcut ama uygulanabilirliği sınırlı bir özellik için bütün satırı başarısız
veya tamamlanmış gösterme yerine kapsam açıklaması kullanılmıştır. İP1
dönüm noktasının akademik kapanışı G-1.3a/G-1.5/G-1.4a ve danışman kararına
bağlıdır. Bu bağımlılıklar G-1.4 teknik dosyalarının hazırlanmasını durdurmaz.

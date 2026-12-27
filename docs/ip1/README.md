# G-1.4 / İP 1 tasarım doğrulama paketi

Durum: teknik protokol ve offline validation paketi; Hilal ve danışman incelemesi
bekleniyor. Gerçek H1/H2/H3 sonuçları yoktur. G-1.3 pilotu geçmiş kaynak
uygunluğu kanıtı olarak kullanılır. Bütçe planının aritmetiği teyit edilmiştir;
güncel fiyat ve donanım kesinleştirmesi bekler.

| Okuma amacı | Belge |
| --- | --- |
| Başlangıç ve gerçek görev bağımlılıkları | [Repository analizi](g1.4_repository_analysis.md) |
| Yöntemlerin özgün tanımı ve proje varyantları | [Algoritma karşılaştırması](algorithm_comparison.md) |
| 23 temel bilgi türü, ek UAV bilgisi ve altı yasak bilgi türü | [Karar anı sözleşmesi](decision_time_information.md) |
| Sabit koşullar ve güvenlik sınırları | [Adil karşılaştırma](comparison_fairness.md) |
| Geçici skor tasarımı ve ablation | [Önerilen yöntem](proposed_method_design.md) |
| Pay/payda, birimler, olaylar ve örnekler | [H1/H2/H3 metrikleri](hypothesis_metrics.md) |
| Minimum/genişletilmiş plan ve koşu bütçesi | [Deney tasarımı](experiment_design.md) |
| Bağımsız tekrar, eşleme ve %95 GA | [İstatistik planı](statistical_analysis_plan.md) |
| İP 1 bulgu ve kanıt matrisi | [İzlenebilirlik](requirements_traceability.md) |
| 1 SBC ve 3 MCU rolleri | [Donanım](hardware_requirements.md) |
| 11.700 TL plan ve bekleyen piyasa teyidi | [Bütçe](budget_verification.md) |
| Danışman için bütünleşik 25 bölümlü kaynak | [Tasarım doğrulama raporu](design_validation_report.md) |
| Hilal'in dolduracağı gerçek review | [G-1.4a checklist](g1.4a_review_checklist.md) |
| Kabul kriterleri, komutlar ve panel metni | [Teslim](g1.4_handover.md) |

[Makine dosyaları](../../experiments/g1.4/README.md) PLANNED veya
SYNTHETIC_EXAMPLE olarak etiketlidir. Validator ağı kullanmaz:

```sh
make setup
PYTHONPATH=src .venv/bin/python -m edge_middleware.evaluation
.venv/bin/python -m pytest -q tests/evaluation
make check
```

Mimarinin uygulanmış ve planlanmış bileşenleri:

```mermaid
flowchart LR
  T[Mevcut TaskDefinition / ResourceRequirements] --> R[Mevcut rutin atama motoru]
  T --> W[Mevcut G-1.3 CPU RAM pilotu]
  T -. plan .-> A[Planlanan algoritma karşılaştırıcıları]
  A -. plan .-> N[Planlanan 4-8 Linux netem düğümü]
  N -. plan .-> S[Planlanan blok aktarımı ve TLS]
  R --> E[Mevcut kabul olayı sözleşmesi]
  E --> V[Offline metrik doğrulayıcı]
  S -. gelecekte ölçüm .-> V
```

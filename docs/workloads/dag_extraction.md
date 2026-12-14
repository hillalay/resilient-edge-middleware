# DAG çıkarımı

`M1`, `M2`, `R3_1_2`, `R4_3`, `J5_3_4` isimleri sırasıyla
1→3, 2→3, 3→4, 3→5, 4→5 kenarlarını verir. Harf prefix'i bağımlılık değildir.
Sayısal kimlik normalize edilir; job kimliği URL percent-encoding ile
`job/task` biçimine eklenir. Farklı job'lardaki 1 düğümleri farklı kimliktir.
Resmi açıklamadaki `task_...` non-DAG kayıtları bağımsız olarak ele alınır;
çözülemeyen diğer adlar açık hata nedenidir.

`graph_statistics` duplicate task/dependency, self edge, eksik parent ve
döngüyü reddeder. Topolojik sıra, parent/child, in/out-degree, kök/yaprak,
depth, seviye genişliği ve süre ağırlıklı critical path hesaplar.
Depth kökte 1'den başlar; width aynı en uzun-parent seviyesindeki en yüksek
düğüm sayısıdır, tüm olası topolojik sıraların maksimum antichain'i değildir.
Critical path task pencerelerinin DAG üzerindeki en yüksek toplamıdır;
gözlenmiş gerçek job makespan'i olarak yorumlanmaz.

Ortak modele export sonrası mevcut `validate_task_dependencies` tekrar
kullanılır. `ready_tasks(plan, completed)` yalnız bütün doğrudan parent'ları
verilen tamamlanmış kümede olan düğümleri döndürür. Bilinmeyen completed
kimliği reddedilir; başarısız girişim parent'ı tamamlamaz.

Sentetik independent, chain, fork, join, fork-join ve multilevel motifler
desteklenir ve `source.kind=synthetic` olarak etiketlenir. Yeni gerçek pilotun
beş task'lı motifi doğrulanmış Alibaba örnekleminden `j_58874` job'ıdır.
10/25 task planları, aynı tam job'ın 2/5 ayrık kopyasıdır; tek bir gerçek
10/25 task job'ıymış gibi gösterilmez. Kaynak task kimliği metadata'da tutulur.
Bağımsız eşinde yalnız yürütme bağımlılıkları boşaltılır; özgün trace grafiği
izlenebilir kalır.

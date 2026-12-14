# Yeniden üretim

Python 3.12+ ve Docker gerekir. Veri hazırlama macOS/Apple Silicon üzerinde
çalışır; benchmark Linux ARM64 imajında ölçüldü. Linux amd64 build mümkündür
fakat o platformun kalibrasyonu ayrıca çalıştırılmalıdır.

```sh
make setup
make workload-pipeline
make test
make validate-workloads
```

Pipeline imajı oluşturur, yalnız resmi batch_task arşivini checksum/cache
kontrolüyle edinir, analiz yoksa üretir, her profil için kalibre eder, smoke
ardından 54 pilot ve 12 fallback workflow çalıştırır. Ağ yalnız kurulum ve
veri edinmede gerekir. Benchmark konteynerinin ağı kapalıdır.

Ayrı adımlar:

```sh
make download-trace
make analyze-trace ANALYSIS=results/g13/new-analysis.json
make workload-image
.venv/bin/python experiments/g13/pilot.py calibrate
.venv/bin/python experiments/g13/pilot.py smoke --calibration PATH_TO/calibration.json
.venv/bin/python experiments/g13/pilot.py matrix --calibration PATH_TO/calibration.json
.venv/bin/python experiments/g13/pilot.py fallback --calibration PATH_TO/calibration.json
```

PATH_TO yerine aynı kaynak profilleri, benchmark imajı ve host üzerinde
üretilen ölçümlü kalibrasyon dizinini kullanın. Yeni donanımda eski katsayıları
geçerli saymayın. Yeni kalibrasyon yeni bir plan/fingerprint üretir.

Offline replay:

```sh
PYTHONPATH=src .venv/bin/python -m edge_middleware.workloads validate examples/workloads/dag_alibaba_sample.json
PYTHONPATH=src .venv/bin/python -m edge_middleware.workloads run examples/workloads/dag_alibaba_sample.json
```

Her koşu UUID içeren yeni dizine yazılır; workload.json, result.json,
stdout.json, stderr.log, container.json, cleanup.json saklanır. Dataset ve
report CLI'ları mevcut dosyanın üstüne yazmayı reddeder. `results/` ve
`data/workloads/` git dışında; küçük seçilmiş ölçüm kanıtı docs/workloads/evidence
altındadır. Ham task logları yerel raw dosyalarda kalır.

Raporu matplotlib içeren ayrı ortamda veya benchmark imajında üretin:

```sh
docker run --rm --network none -e MPLCONFIGDIR=/tmp/mpl \
  -v "$PWD:/app" g13-wfbench:1.6 \
  python experiments/g13/report.py --output results/g13/report-new
```

İmaj sabit base digest ve `requirements.lock` kullanır; bu dosya bütün Python
paketlerinin tam sürümlerini sabitler. Dockerfile
stress-ng source hash'ini doğrular. Ortam JSON'u Python, OS, architecture,
WfCommons, psutil ve stress-ng sürümlerini; container.json gerçek image ID ve
HostConfig kotalarını; manifest git HEAD, kod SHA-256, seed ve timestamp'i
kaydeder. Dataset, config ve plan SHA-256 ayrıca tutulur. Ölçüm anında
değişiklikler commit edilmemiş olabileceğinden git HEAD tek başına kod
kanıtı değildir; code_sha256 ve teslim diff'i birlikte değerlendirilmelidir.

Bit düzeyinde aynı timing hedeflenmez. Host yükü, Docker Desktop VM'i ve CPU
zamanlaması farklılaşabilir. Kaynak profili veya platform değiştiğinde yeniden
kalibrasyon zorunludur. Aynı planla replay ve ham girdiden tekrar plan üretimi
ayrı yeniden üretim kontrolleridir.

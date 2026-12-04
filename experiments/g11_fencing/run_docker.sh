#!/usr/bin/env bash
# S2 senaryosunun Docker sürümü (17 Kasım ön deneyinin genişletilmişi). Henüz Docker'da çalıştırılıp DOĞRULANMADI.
# Kullanım: bash run_docker.sh   (klasör içinden; Docker Desktop açık olmalı)
set -euo pipefail
NET=edgenet; IMG=python:3.12-slim; V="-v $PWD:/app -w /app"; T="s2-docker-$(date +%s)"
cleanup(){ docker rm -f sink workerA workerB runner >/dev/null 2>&1 || true; docker network rm $NET >/dev/null 2>&1 || true; }
trap cleanup EXIT; cleanup; docker network create $NET >/dev/null
docker run -d --name sink --network $NET $V $IMG python sink.py --port 8080 --log /app/docker_sink_log.jsonl >/dev/null; sleep 1
# kısa yardımcı: kararı (quorum + yetki olayı) sink'e iletir — run_trials.py içindeki Ctx.decide kullanılır
decide(){ docker run --rm --network $NET $V $IMG python -c "
import sys; sys.argv=['x']; from run_trials import Ctx
print(Ctx('http://sink:8080').decide('$T','$1',$2,['v2','v3'] if $2>1 else ['v1','v2'],'transfer_ownership' if $2>1 else 'grant_ownership',prev=('a-$T-1' if $2>1 else None)))"; }
decide A 1
docker run -d --name workerA --network $NET $V $IMG python worker.py A $T --sink http://sink:8080 --token 1 --dur 3 --deadline 60 >/dev/null
sleep 1; docker network disconnect $NET workerA          # A ağdan kopar (gerçek kopma)
sleep 4                                                   # lease süresi doldu (varsayım)
decide B 2
docker run --rm --name workerB --network $NET $V $IMG python worker.py B $T --sink http://sink:8080 --token 2 --dur 0.2
docker network connect $NET workerA; sleep 3              # A geri bağlanır, eski token ile gönderir
echo "--- workerA ---"; docker logs workerA; echo "--- sink log ---"; grep "$T" docker_sink_log.jsonl

FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64

ARG STRESS_NG_VERSION=0.19.01
ARG STRESS_NG_SHA256=825e5004e6455dfb5a0483d810aeaeb0c96b8d2140e30629aaacea7292751198
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates curl gcc make libc6-dev linux-libc-dev \
    && curl -fL "https://codeload.github.com/ColinIanKing/stress-ng/tar.gz/refs/tags/V${STRESS_NG_VERSION}" -o /tmp/stress.tgz \
    && echo "${STRESS_NG_SHA256}  /tmp/stress.tgz" | sha256sum -c - \
    && tar -xzf /tmp/stress.tgz -C /tmp \
    && make -C /tmp/stress-ng-${STRESS_NG_VERSION} -j2 \
    && cp /tmp/stress-ng-${STRESS_NG_VERSION}/stress-ng /usr/local/bin/stress-ng-real \
    && rm -rf /tmp/stress* /var/lib/apt/lists/*
COPY experiments/g13/requirements.lock /tmp/g13-requirements.txt
RUN pip install --no-cache-dir -r /tmp/g13-requirements.txt
COPY experiments/g13/stress_ng_audit.py /opt/g13-audit/stress-ng
RUN chmod +x /opt/g13-audit/stress-ng
ENV PATH="/opt/g13-audit:${PATH}" PYTHONPATH=/app/src PYTHONUNBUFFERED=1
WORKDIR /app
CMD ["python", "-m", "edge_middleware.workloads.runner", "/plan.json"]

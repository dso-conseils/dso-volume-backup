FROM python:3.11-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --system --uid 10001 --create-home app
COPY pyproject.toml README.md ./
COPY src/ ./src/
RUN pip install --no-cache-dir ".[kube]" \
    "dso-secrets @ git+https://github.com/dso-conseils/dso-secrets.git@v0.3.2"
USER 10001
ENTRYPOINT ["dso-volume-backup"]

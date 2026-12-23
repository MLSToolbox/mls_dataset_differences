# mls_dvd_taxonomy: the MLSToolbox service that compares two versions of a dataset (port 5070).
# The core is not copied into this repository: it is cloned from the DSDifferences fork at build time (DSD_REF).
#   docker compose build                         (DSD_REF from the environment, default mlstoolbox-v3)
#   docker build --build-arg DSD_REF=<tag> -t mls_dvd_taxonomy .
FROM python:3.12-slim

ARG DSD_REF=mlstoolbox-v3

RUN apt-get update \
    && apt-get install -y --no-install-recommends git ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# The fork (read only at run time). Its version is DSD_REF: use a tag, or rebuild with --no-cache to follow a branch.
RUN git clone --depth 1 --branch "${DSD_REF}" https://github.com/MLEvol/DSDifferences.git /opt/dsd
RUN pip install --no-cache-dir --timeout=120 --retries=5 \
        -r /opt/dsd/requirements.txt -r /opt/dsd/mlevol/requirements.txt \
    && python -m compileall -q /opt/dsd/mlevol /opt/dsd/src

WORKDIR /srv/mls_dvd_taxonomy
COPY requirements.txt ./
RUN pip install --no-cache-dir --timeout=120 --retries=5 -r requirements.txt
# Copy of app as a fallback for standalone builds (without docker compose).
# With docker compose, the bind mount ./app:/srv/mls_dvd_taxonomy/app:ro replaces it.
COPY app ./app
COPY tests ./tests

ENV DSD_PATH=/opt/dsd \
    DSD_VERSION=${DSD_REF} \
    HF_TOKEN=sin_conexion \
    HF_HUB_OFFLINE=1 \
    PORT=5070 \
    DSD_SESSIONS_DIR=/tmp/dsd_sessions \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

# Unprivileged user: it only writes to DSD_SESSIONS_DIR (under /tmp).
RUN useradd --create-home --uid 10001 dsd
USER dsd

EXPOSE 5070

CMD ["sh", "-c", "exec waitress-serve --host=0.0.0.0 --port=${PORT} --call app.server:create_app"]

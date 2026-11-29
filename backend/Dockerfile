FROM python:3.12-slim AS builder
ARG PIP_INDEX_URL=https://pypi.org/simple
ARG PIP_TRUSTED_HOST=""
ENV PIP_INDEX_URL=${PIP_INDEX_URL}
WORKDIR /build
COPY pyproject.toml ./
COPY src ./src
RUN pip install --no-cache-dir --index-url "${PIP_INDEX_URL}" ${PIP_TRUSTED_HOST:+--trusted-host "$PIP_TRUSTED_HOST"} --upgrade pip \
    && pip wheel --no-cache-dir --index-url "${PIP_INDEX_URL}" ${PIP_TRUSTED_HOST:+--trusted-host "$PIP_TRUSTED_HOST"} --wheel-dir /wheels ".[postgres]"

FROM python:3.12-slim AS runtime
RUN useradd --create-home --uid 10001 archsynth
WORKDIR /app
COPY --from=builder /wheels /wheels
RUN pip install --no-cache-dir /wheels/*.whl && rm -rf /wheels \
    && mkdir -p /app/data/uploads /app/data/artifact_store \
    && chown -R archsynth:archsynth /app
USER archsynth
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --retries=3 CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health/live')"
CMD ["uvicorn", "archsynth.main:app", "--host", "0.0.0.0", "--port", "8000"]

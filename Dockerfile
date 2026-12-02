FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir .

COPY config ./config

RUN useradd --create-home --uid 10001 gateway \
    && mkdir /data && chown gateway /data
USER gateway

ENV AGENT_GATEWAY_CONFIG=/app/config/policy.example.yaml \
    AGENT_GATEWAY_AUDIT=/data/audit.jsonl \
    AGENT_GATEWAY_DB=/data/gateway.db

EXPOSE 8080
CMD ["uvicorn", "--factory", "agent_gateway.app:app_from_env", "--host", "0.0.0.0", "--port", "8080"]

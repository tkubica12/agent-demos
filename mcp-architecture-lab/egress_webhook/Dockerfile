FROM python:3.12-slim

WORKDIR /app

RUN pip install --no-cache-dir --progress-bar off \
    "azure-identity>=1.25.0" \
    "fastapi>=0.115.13" \
    "httpx>=0.28.1" \
    "PyJWT[crypto]>=2.10.0" \
    "uvicorn[standard]>=0.34.3"

COPY egress_webhook ./egress_webhook

ENV HOST=0.0.0.0
ENV PORT=8000
EXPOSE 8000

CMD ["python", "-m", "egress_webhook.app"]

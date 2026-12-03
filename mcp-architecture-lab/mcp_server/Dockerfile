FROM python:3.12-slim

WORKDIR /app

COPY pyproject.toml uv.lock ./
RUN pip install --no-cache-dir --progress-bar off \
    "fastmcp>=2.12.0" \
    "mcp>=1.23.0" \
    "PyJWT[crypto]>=2.10.0" \
    "uvicorn[standard]>=0.34.3"

COPY mcp_server ./mcp_server

ENV HOST=0.0.0.0
ENV PORT=8000
EXPOSE 8000

CMD ["python", "-m", "mcp_server.server"]

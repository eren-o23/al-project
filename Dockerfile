# Serves the console with example threads, replayed from recorded model calls. No key needed.
# docker build -t prebind . && docker run --rm -p 127.0.0.1:8000:8000 prebind
FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim
WORKDIR /app
COPY pyproject.toml uv.lock README.md .env.example ./
COPY configs configs
COPY data/cache data/cache
COPY src src
RUN uv sync --locked --no-dev
USER nobody
ENV UV_CACHE_DIR=/tmp/uv
# 0.0.0.0 is inside the container only. Publish the port to 127.0.0.1, as above: there is no login.
CMD ["uv", "run", "--no-sync", "--env-file", ".env.example", "python", "-m", "prebind.console", \
     "--host", "0.0.0.0", "--db", "/tmp/threads.db"]

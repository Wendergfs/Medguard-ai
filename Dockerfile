ARG PYTHON_BASE_IMAGE=python:3.12-slim-bookworm
FROM ${PYTHON_BASE_IMAGE}
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
RUN python -m pip install --no-cache-dir uv==0.13.15
COPY pyproject.toml uv.lock README.md ./
RUN uv export --locked --no-dev --no-emit-project --format requirements.txt --output-file /tmp/requirements.txt \
    && uv pip install --system --require-hashes -r /tmp/requirements.txt \
    && rm -f /tmp/requirements.txt
COPY app ./app
COPY frontend ./frontend
COPY scripts ./scripts
RUN /usr/local/bin/python -m uvicorn --version \
    && /usr/local/bin/python -c "import frontend; import fastapi; import langgraph; import neo4j" \
    && useradd --create-home --uid 10001 medguard \
    && mkdir -p /data && chown medguard:medguard /data
USER medguard
EXPOSE 8000
CMD ["/usr/local/bin/python","-m","uvicorn","app.main:app","--host","0.0.0.0","--port","8000"]

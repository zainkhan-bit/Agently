# One image for both Railway services (docs/DEPLOY.md): PROCESS=web runs the API, PROCESS=worker
# runs the document worker. Python matches CI (.github/workflows/ci.yml).
FROM python:3.14-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Dependencies first, so code changes reuse this layer. Versions are pinned in constraints.txt.
COPY requirements.txt constraints.txt ./
RUN pip install -r requirements.txt -c constraints.txt

COPY . .

# Never run as root. var/ holds the incoming folder (and the files, with KNOWLEDGE_FILE_STORE=disk).
RUN useradd --create-home --uid 10001 agently \
    && mkdir -p var/knowledge \
    && chown -R agently:agently var
USER agently

CMD ["sh", "start.sh"]

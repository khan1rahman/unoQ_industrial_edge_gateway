# UNO Q Gateway Application Placeholder Dockerfile
#
# Build context is the repository root (configured in compose.yaml) so this
# image definition stays separated from application source under unoQ_gateway/.
FROM python:3.12.16-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app

WORKDIR /app

# Create non-root runtime user and persistent SQLite mount point
RUN groupadd --gid 10001 gateway \
    && useradd --uid 10001 --gid gateway --shell /usr/sbin/nologin --create-home gateway \
    && mkdir -p /var/lib/unoq_gateway /app/config \
    && chown -R gateway:gateway /var/lib/unoq_gateway /app

COPY unoQ_gateway/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

COPY --chown=gateway:gateway unoQ_gateway/app /app/app

USER gateway

CMD ["python", "-m", "app.core.main"]

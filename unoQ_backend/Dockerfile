FROM python:3.12.16-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

RUN groupadd --gid 10001 gateway \
    && useradd --uid 10001 --gid gateway --shell /usr/sbin/nologin --create-home gateway \
    && mkdir -p /var/lib/unoq_gateway \
    && chown -R gateway:gateway /var/lib/unoq_gateway /app

COPY unoQ_backend/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

COPY --chown=gateway:gateway unoQ_backend/app /app/app

USER gateway

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]

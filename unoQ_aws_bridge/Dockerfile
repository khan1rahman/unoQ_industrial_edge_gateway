FROM python:3.12.16-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

RUN groupadd --gid 10001 gateway \
    && useradd --uid 10001 --gid gateway --shell /usr/sbin/nologin --create-home gateway \
    && mkdir -p /var/lib/unoq_gateway /etc/aws_iot_certs \
    && chown -R gateway:gateway /var/lib/unoq_gateway /app

COPY unoQ_aws_bridge/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

COPY --chown=gateway:gateway unoQ_aws_bridge/app /app/app

USER gateway

CMD ["python", "-m", "app.main"]

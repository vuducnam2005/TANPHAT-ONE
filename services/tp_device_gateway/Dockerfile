FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONPATH=/app

WORKDIR /app

RUN groupadd -r gateway && useradd -r -g gateway -u 10001 gateway \
    && mkdir -p /data /run/tp-secrets \
    && chown -R gateway:gateway /data

COPY --chown=gateway:gateway . /app/tp_device_gateway

USER gateway

EXPOSE 8091 8092

HEALTHCHECK --interval=15s --timeout=5s --start-period=10s --retries=3 \
    CMD python3 -c "import urllib.request, sys; r=urllib.request.urlopen('http://127.0.0.1:8092/health', timeout=3); sys.exit(0 if r.status==200 else 1)"

CMD ["python3", "-m", "tp_device_gateway"]

FROM python:3.11-slim

RUN apt-get update && apt-get install -y --no-install-recommends openssl ca-certificates \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY web-cloud-server/server.py /app/server.py
COPY web-cloud-server/anker_mqtt_bridge.py /app/anker_mqtt_bridge.py
COPY index.html /app/index.html

ENV PORT=8787
EXPOSE 8787
CMD ["python3", "/app/server.py"]

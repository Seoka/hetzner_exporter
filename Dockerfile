FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY hetzner_exporter.py .
ENV EXPORTER_PORT=9502 SCRAPE_INTERVAL=30 HTTP_TIMEOUT=10 APP_NAME=hetzner_exporter
EXPOSE 9502
CMD ["python", "-u", "hetzner_exporter.py"]

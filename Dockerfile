FROM python:3.12-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential curl librdkafka-dev \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

ENV PYTHONPATH=/app
ENV PYTHONUNBUFFERED=1

# Make entrypoint executable
RUN chmod +x scripts/entrypoint.sh

EXPOSE 8000

# Default command: conditional data gen + train + serve
CMD ["/app/scripts/entrypoint.sh"]

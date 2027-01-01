# trading-chart-scanner — reproducible container (analysis, backtests, paper bot)
FROM python:3.11-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .
ENV PYTHONUNBUFFERED=1
WORKDIR /app/scripts

# examples:
#   docker build -t trading-chart-scanner .
#   docker run --rm -v "$PWD/data:/data" trading-chart-scanner python3 scan.py /data/BTCUSDT.csv --symbol BTCUSDT
#   docker run --rm -v "$PWD/data:/data" trading-chart-scanner python3 agents.py run /data/BTCUSDT.csv --symbol BTCUSDT
CMD ["python3", "scan.py", "--help"]

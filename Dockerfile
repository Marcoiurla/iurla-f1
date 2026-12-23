FROM python:3.12-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .

# mount a persistent disk on /data, or the analysed sessions are lost at every restart
ENV DATA_DIR=/data FASTF1_CACHE=/data/cache KEEP_RAW=0 PYTHONUNBUFFERED=1
EXPOSE 8080
CMD ["sh", "-c", "python -m uvicorn webapp.main:app --host 0.0.0.0 --port ${PORT:-8080}"]

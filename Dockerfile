FROM python:3.11-slim

EXPOSE 8080
WORKDIR /app

# Copia solo requirements prima (per usare cache)
COPY iurla_f1/requirements.txt ./iurla_f1/requirements.txt

# Installa dipendenze
RUN pip install --no-cache-dir -r iurla_f1/requirements.txt

# Copia tutto il progetto
COPY . .

# Comando di avvio Streamlit
ENTRYPOINT ["streamlit", "run", "iurla_f1/gui.py", "--server.port=8080", "--server.address=0.0.0.0"]

FROM python:3.13-alpine

EXPOSE 8080
WORKDIR /app

COPY . ./
RUN pip install -r iurla_f1/requirements.txt

ENTRYPOINT ["streamlit", "run", "iurla_f1/gui.py", "--server.port=8080", "--server.address=0.0.0.0"]

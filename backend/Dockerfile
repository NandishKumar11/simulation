FROM python:3.11-slim

WORKDIR /app

# System deps kept minimal; eventlet needs no native build on slim
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

EXPOSE 5000
CMD ["python", "app.py"]

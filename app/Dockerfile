FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY worker.py merge.py ./
RUN chmod +x /app/worker.py /app/merge.py

ENTRYPOINT ["python", "/app/worker.py"]

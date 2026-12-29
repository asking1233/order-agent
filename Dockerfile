FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY src/ src/
COPY app.py main.py ./
RUN mkdir -p data && useradd -m app && chown -R app data
USER app
ENV DB_PATH=/app/data/orders.db CHECKPOINT_PATH=/app/data/checkpoints.db
EXPOSE 8000
HEALTHCHECK --interval=30s CMD python -c "import urllib.request;urllib.request.urlopen('http://localhost:8000/health')"
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000"]

FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app app
COPY pipeline pipeline
COPY data data
COPY eval eval
COPY config.json .
RUN python -m pipeline.run all --run image --version candidate
EXPOSE 8000
CMD ["python","-m","uvicorn","app.main:app","--host","0.0.0.0","--port","8000"]

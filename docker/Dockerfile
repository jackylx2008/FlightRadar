FROM python:3.13-slim
WORKDIR /app
COPY pyproject.toml logging_config.py config.yaml requirements.txt ./
COPY flows ./flows
RUN pip install --no-cache-dir -r requirements.txt && pip install --no-cache-dir --no-deps . && useradd --uid 10001 --create-home radar && mkdir /data /app/logs && chown radar /data /app/logs
USER radar
ENV HOST=0.0.0.0 DATABASE_PATH=/data/production.sqlite3
EXPOSE 8765
CMD ["python", "-m", "flows.server"]

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /srv
COPY requirements.txt ./
RUN python -m pip install --timeout 120 --retries 5 --no-cache-dir --disable-pip-version-check --only-binary=:all: -r requirements.txt
COPY tools/ui.py tools/
COPY web/ui-lock.json web/
RUN python tools/ui.py
COPY web/app.js web/styles.css static/
COPY web/index.html web/
COPY app app
COPY sql sql
COPY tests tests
COPY tools tools
COPY generate_events.py ./
USER 10001:10001
EXPOSE 8080
CMD ["python","-m","uvicorn","app.main:app","--host","0.0.0.0","--port","8080","--no-access-log"]

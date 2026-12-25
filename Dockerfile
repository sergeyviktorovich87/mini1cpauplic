ARG MINI_BASE_IMAGE
FROM ${MINI_BASE_IMAGE}
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && pip check && groupadd -g 10001 mini && useradd -u 10001 -g 10001 --no-create-home mini
COPY manage.py /app/
COPY config /app/config
COPY ledger /app/ledger
COPY web /app/web
COPY fonts /app/fonts
COPY scripts/backup.py /app/scripts/backup.py
COPY scripts/workspace_rollback_guard.py /app/scripts/workspace_rollback_guard.py
COPY scripts/combined_documents_rollback_guard.py /app/scripts/combined_documents_rollback_guard.py
RUN mkdir /data && chown 10001:10001 /data
USER 10001:10001
EXPOSE 8000
CMD ["gunicorn","--config","python:config.gunicorn","config.wsgi:application"]

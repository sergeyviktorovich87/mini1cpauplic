ARG MINI_LOOKUP_BASE
FROM ${MINI_LOOKUP_BASE}
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY lookup_proxy.py lookup_common.py /app/
RUN chmod 0644 /app/*.py && groupadd -g 10002 lookup && useradd -u 10002 -g 10002 --no-create-home lookup
USER 10002:10002
CMD ["python","/app/lookup_proxy.py"]

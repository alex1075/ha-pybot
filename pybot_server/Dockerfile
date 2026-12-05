FROM python:3.13-alpine

# PyBot pinned to a known commit of huggingface/pybot (Apache-2.0).
ARG PYBOT_COMMIT=7d63c7fbebb44c7e466e5c8b5c1f341ab767929e
ADD https://github.com/huggingface/pybot/archive/${PYBOT_COMMIT}.tar.gz /tmp/pybot.tar.gz
RUN mkdir -p /opt/pybot \
    && tar -xzf /tmp/pybot.tar.gz -C /opt/pybot --strip-components=1 \
    && rm /tmp/pybot.tar.gz \
    && rm -rf /opt/pybot/tests /opt/pybot/assets \
    && python -m compileall -q /opt/pybot/bot

COPY server.py /app/server.py

ENV PYBOT_DIR=/opt/pybot \
    PYBOT_COMMIT=${PYBOT_COMMIT} \
    PYTHONUNBUFFERED=1

EXPOSE 8765
CMD ["python", "/app/server.py"]

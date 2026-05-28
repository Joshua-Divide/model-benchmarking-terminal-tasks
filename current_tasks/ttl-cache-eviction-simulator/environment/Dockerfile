FROM python:3.12-slim

WORKDIR /workspace

RUN pip install --no-cache-dir pytest==8.3.3

COPY ttlcache/ /workspace/ttlcache/

CMD ["python", "-c", "print('ttl-cache-eviction-simulator environment ready')"]

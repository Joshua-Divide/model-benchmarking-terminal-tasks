# harbor-task kafka-cooperative-rebalance
FROM python:3.12-slim

RUN python -m pip install --no-cache-dir pytest==8.3.3

WORKDIR /workspace

COPY kafkarebal/ /workspace/kafkarebal/

RUN mkdir -p /logs/verifier

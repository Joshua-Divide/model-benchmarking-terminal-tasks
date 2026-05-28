# harbor-task protobuf-wire-presence-upgrader
FROM python:3.12-slim

RUN python -m pip install --no-cache-dir pytest==8.3.3

WORKDIR /workspace

COPY protowire/ /workspace/protowire/

RUN mkdir -p /logs/verifier

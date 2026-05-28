# harbor-task wasm-control-flow-stack-verifier
FROM python:3.12-slim

RUN python -m pip install --no-cache-dir pytest==8.3.3

WORKDIR /workspace

COPY wasmstack/ /workspace/wasmstack/

RUN mkdir -p /logs/verifier

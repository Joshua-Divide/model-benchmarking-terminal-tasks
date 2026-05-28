# harbor-task graphql-query-cost-meter
FROM python:3.12-slim

RUN python -m pip install --no-cache-dir pytest==8.3.3

WORKDIR /workspace

COPY gqlcost/ /workspace/gqlcost/

RUN mkdir -p /logs/verifier

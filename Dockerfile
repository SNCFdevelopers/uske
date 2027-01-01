# The decisions only: regis and knock keep their own images, policies and playbooks come
# from a repository checkout at run time. Build from the repository root:
#   docker build -t uske .
# cosign verifies the SBOM attestation knock signed before dt-sync sends it (change dt-sync).
FROM ghcr.io/sigstore/cosign/cosign:v3.1.7@sha256:14c59b6bf8c81a92558aef3628978860e0ca4997797cff8d1bb363d61266134d AS cosign

FROM python:3.13-alpine
COPY --from=cosign /ko-app/cosign /usr/local/bin/cosign
# boto3: the journal in the cluster lives under an S3 prefix (SDR-0025); pydantic: journal
# events (ADR 0033); opentelemetry: the extra `otel`, silent until an endpoint is set
# (docs/reference/telemetry.md); same pins as uv.lock
RUN pip install --no-cache-dir pyyaml==6.0.3 boto3==1.44.3 pydantic==2.14.4 pydantic-core==2.50.5 \
    opentelemetry-sdk==1.46.2 opentelemetry-exporter-otlp-proto-http==1.46.2
WORKDIR /app
COPY uske/ uske/
USER 65532
ENTRYPOINT ["python", "-m", "uske"]

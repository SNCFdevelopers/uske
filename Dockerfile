# The decisions only: regis and knock keep their own images, policies and playbooks come
# from a repository checkout at run time. Build from the repository root:
#   docker build -t uske .
# cosign verifies the SBOM attestation knock signed before dt-sync sends it (change dt-sync).
FROM ghcr.io/sigstore/cosign/cosign:v3.1.6@sha256:7d08ec40d6f6fd9ced81a498c367ee6d4dd90d73218f58a791f78661bdbef769 AS cosign

FROM python:3.13-alpine
COPY --from=cosign /ko-app/cosign /usr/local/bin/cosign
# boto3: the journal in the cluster lives under an S3 prefix (SDR-0025); pydantic: journal
# events (ADR 0033); same pins as uv.lock
RUN pip install --no-cache-dir pyyaml==6.0.3 boto3==1.44.3 pydantic==2.14.4 pydantic-core==2.50.5
WORKDIR /app
COPY uske/ uske/
USER 65532
ENTRYPOINT ["python", "-m", "uske"]

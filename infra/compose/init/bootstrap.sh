#!/bin/sh
# Idempotent lakehouse bootstrap. Safe to run on every `docker compose up`.
#   1. create the S3 bucket in RustFS               (SigV4-signed with curl --aws-sigv4)
#   2. bootstrap Lakekeeper (first-run initialisation, once per catalog database)
#   3. create the Iceberg warehouse that points at the bucket
# Every step checks state first and fails loudly on anything unexpected.
set -eu

S3="http://rustfs:9000"
CATALOG="http://lakekeeper:8181"
WAREHOUSE="lakehouse"
OUT=/tmp/response

http() {  # http <method> <url> [curl args...] -> prints status code, body in $OUT
  method=$1; url=$2; shift 2
  curl -sS -o "$OUT" -w '%{http_code}' -X "$method" "$url" "$@"
}

echo "[1/3] bucket s3://${LAKEHOUSE_BUCKET}"
code=$(http PUT "$S3/${LAKEHOUSE_BUCKET}" \
  --aws-sigv4 "aws:amz:${LAKEHOUSE_S3_REGION}:s3" \
  --user "${RUSTFS_ACCESS_KEY}:${RUSTFS_SECRET_KEY}")
case "$code" in
  # RustFS answers 200 for a bucket we already own; AWS S3 answers 409. Accept both.
  200) echo "      ok (created, or already owned by us)" ;;
  409) echo "      already exists" ;;
  *)   echo "      FAILED ($code)"; cat "$OUT"; exit 1 ;;
esac

echo "[2/3] catalog bootstrap"
http GET "$CATALOG/management/v1/info" >/dev/null
if grep -q '"bootstrapped":true' "$OUT"; then
  echo "      already bootstrapped"
else
  code=$(http POST "$CATALOG/management/v1/bootstrap" \
    -H 'Content-Type: application/json' --data '{"accept-terms-of-use": true}')
  case "$code" in
    2??) echo "      bootstrapped" ;;
    *)   echo "      FAILED ($code)"; cat "$OUT"; exit 1 ;;
  esac
fi

echo "[3/3] warehouse '${WAREHOUSE}'"
http GET "$CATALOG/management/v1/warehouse" >/dev/null
if grep -q "\"name\":\"${WAREHOUSE}\"" "$OUT"; then
  echo "      already exists"
  exit 0
fi
# STS disabled: RustFS STS is unverified. Remote signing: Lakekeeper signs each client
# S3 request, so Spark never holds storage credentials (ADR-0005).
code=$(http POST "$CATALOG/management/v1/warehouse" -H 'Content-Type: application/json' --data @- <<JSON
{
  "warehouse-name": "${WAREHOUSE}",
  "storage-profile": {
    "type": "s3",
    "flavor": "s3-compat",
    "bucket": "${LAKEHOUSE_BUCKET}",
    "key-prefix": "warehouse",
    "endpoint": "${S3}",
    "region": "${LAKEHOUSE_S3_REGION}",
    "path-style-access": true,
    "sts-enabled": false,
    "remote-signing-enabled": true
  },
  "storage-credential": {
    "type": "s3",
    "credential-type": "access-key",
    "aws-access-key-id": "${RUSTFS_ACCESS_KEY}",
    "aws-secret-access-key": "${RUSTFS_SECRET_KEY}"
  }
}
JSON
)
case "$code" in
  2??) echo "      created"; cat "$OUT"; echo ;;
  *)   echo "      FAILED ($code)"; cat "$OUT"; exit 1 ;;
esac

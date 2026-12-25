#!/bin/bash
# Starts PostgreSQL and the S3 server inside the container. Dummy credentials, only for this container.
export EOS_POSTGRES_USER=eos-user EOS_POSTGRES_PASSWORD=eos-password EOS_POSTGRES_HOST=localhost EOS_POSTGRES_PORT=5432
export EOS_S3_ACCESS_KEY_ID=eos-user EOS_S3_SECRET_ACCESS_KEY=eos-password
export EOS_S3_ENDPOINT_URL=http://localhost:9004 EOS_S3_BUCKET=eos
export AWS_EC2_METADATA_DISABLED=true
WORK_DIR="$(mktemp -d)"
export WORK_DIR
PG_BIN="$(ls -d /usr/lib/postgresql/*/bin)"

start_services() {
  printf '%s' "${EOS_POSTGRES_PASSWORD}" > "${WORK_DIR}/pw"
  "${PG_BIN}/initdb" -D "${WORK_DIR}/pg" -U "${EOS_POSTGRES_USER}" --pwfile="${WORK_DIR}/pw" -A scram-sha-256 > "${WORK_DIR}/initdb.log"
  "${PG_BIN}/pg_ctl" -D "${WORK_DIR}/pg" -w -l "${WORK_DIR}/pg.log" -o "-k ${WORK_DIR}" start > /dev/null
  mkdir -p "${WORK_DIR}/s3"
  cat > "${WORK_DIR}/s3.json" <<CONF
{"identities":[{"name":"eos","credentials":[{"accessKey":"${EOS_S3_ACCESS_KEY_ID}","secretKey":"${EOS_S3_SECRET_ACCESS_KEY}"}],"actions":["Admin","Read","List","Tagging","Write"]}]}
CONF
  weed server -ip=127.0.0.1 -s3 -s3.port=9004 -s3.config="${WORK_DIR}/s3.json" -dir="${WORK_DIR}/s3" \
    -master.volumeSizeLimitMB=256 > "${WORK_DIR}/weed.log" 2>&1 &
  for _ in $(seq 60); do
    curl -s -o /dev/null http://127.0.0.1:9004 && break
    sleep 1
  done
  sleep 3
  echo "[demo] services: $("${PG_BIN}/postgres" --version), $(weed version | head -1)"
}

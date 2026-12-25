#!/bin/bash
# Modes: demo (default), tests, color [runs] (target in TARGET_RGB, e.g. "[11, 25, 82]"), probe (speed of the fluid pages)
# and, in the image of the stage "paper", paper [experiments per campaign].
# SIM_GPU=1 renders the fluid on an NVIDIA GPU, at the default quality of the page.
# Every criterion is printed. The exit code covers the parts that worked in our replication; STRICT=1 covers all.
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=/dev/null
source "${HERE}/services.bash"
OUT_DIR="${OUT_DIR:-/out}"
[ -w "${OUT_DIR}" ] || OUT_DIR="$(mktemp -d)"
CURRENT=/opt/eos
PAPER=/opt/eos_paper
EXAMPLES=/opt/examples
mode="${1:-demo}"
status=0
eos_pid=""
default_dye=128
[ "${SIM_GPU:-0}" = 1 ] && default_dye=""

step() {  # step <name> <command...>: run, print the outcome, remember a failure
  local name="$1"; shift
  if "$@"; then echo "[step] ${name}: ok"; else echo "[step] ${name}: FAILED"; status=1; fi
}

start_eos() {  # start_eos <folder> <command...>: start an orchestrator and wait until it serves
  local folder="$1"; shift
  (cd "${folder}" && exec "$@") > "${OUT_DIR}/orchestrator_${mode}.log" 2>&1 &
  eos_pid=$!
  for _ in $(seq 180); do
    grep -q "EOS initialized" "${OUT_DIR}/orchestrator_${mode}.log" && { sleep 2; return 0; }
    kill -0 "${eos_pid}" 2>/dev/null || break
    sleep 1
  done
  tail -30 "${OUT_DIR}/orchestrator_${mode}.log"
  return 1
}

stop_eos() {
  [ -n "${eos_pid}" ] && kill -TERM "${eos_pid}" 2>/dev/null && wait "${eos_pid}" 2>/dev/null
  eos_pid=""
}

start_simulation() {  # start_simulation <folder> <command...>: start the device drivers and their pages
  local folder="$1"; shift
  (cd "${folder}" && exec "$@") > "${OUT_DIR}/drivers_${mode}.log" 2>&1 &
  "${CURRENT}/.venv/bin/python" "${HERE}/sim_page.py" 3 "${SIM_DYE:-${default_dye}}"
}

paper_config() {
  cat > "${PAPER}/config.yml" <<CONF
user_dir: ./user
labs: [color_lab]
experiments: [color_mixing_1, color_mixing_2, color_mixing_3]
log_level: INFO
web_api: {host: localhost, port: 8070}
db: {host: localhost, port: 5432, username: ${EOS_POSTGRES_USER}, password: ${EOS_POSTGRES_PASSWORD}}
file_db: {host: localhost, port: 9004, username: ${EOS_S3_ACCESS_KEY_ID}, password: ${EOS_S3_SECRET_ACCESS_KEY}}
CONF
}

current_config() {  # current_config <lab> <protocol>
  cat > "${CURRENT}/config.yml" <<CONF
user_dir: ./user
labs: [$1]
protocols: [$2]
log_level: INFO
scheduler: {type: greedy}
CONF
}

start_services
case "${mode}" in
  demo)
    cd "${CURRENT}" || exit 1
    step "validation tests of this version" .venv/bin/python -m pytest -q -p no:cacheprovider tests/configuration
    step "validation of the color example with inserted mistakes" .venv/bin/python "${HERE}/validation.py" "${EXAMPLES}/color_lab_sim"
    step "scheduler benchmark, small workloads" .venv/bin/python -m tests.scheduling.benchmark --sizes small --cpsat-time-limit 5
    current_config multiplication_lab optimize_multiplication
    step "orchestrator" start_eos "${CURRENT}" .venv/bin/eos start
    step "multiplication campaign" .venv/bin/python "${HERE}/current_campaign.py" multiplication "${2:-40}"
    stop_eos
    ;;
  tests)
    cd "${CURRENT}" || exit 1
    step "test suite of this version" .venv/bin/python -m pytest -q -p no:cacheprovider -rfEs tests
    [ -d "${PAPER}" ] && cd "${PAPER}" && step "test suite of EOS 0.7.2" .venv/bin/python -m pytest -q -p no:cacheprovider -rfEs tests
    ;;
  color)
    cp -r "${EXAMPLES}/color_lab_sim" "${CURRENT}/user/"
    current_config color_lab_sim color_mixing_sim
    step "fluid simulation" start_simulation "${CURRENT}" .venv/bin/python user/color_lab_sim/device_drivers.py --no-nvidia
    step "orchestrator" start_eos "${CURRENT}" .venv/bin/eos start
    [ "${status}" = 0 ] || exit 1
    step "color campaign" "${CURRENT}/.venv/bin/python" "${HERE}/current_campaign.py" color "${2:-60}"
    stop_eos
    ;;
  paper)
    [ -d "${PAPER}" ] || { echo "build the image with --target paper for this mode"; exit 2; }
    step "validation of EOS 0.7.2 with inserted mistakes" "${PAPER}/.venv/bin/python" "${HERE}/paper_validation.py" "${PAPER}"
    paper_config
    export SIM_HIDDEN=1
    step "fluid simulation" start_simulation "${PAPER}" .venv/bin/python user/color_lab/device_drivers.py
    # Every campaign optimizer reserves one Ray CPU. In a container limited to two CPUs, Ray offers only two,
    # and the third campaign is refused after 10 s; so Ray is started first, as for a multi-computer lab.
    step "Ray" "${PAPER}/.venv/bin/ray" start --head --num-cpus=8 --include-dashboard=false --disable-usage-stats \
      --resources='{"eos-core": 1000}' > "${OUT_DIR}/ray_${mode}.log" 2>&1
    step "orchestrator" start_eos "${PAPER}" .venv/bin/eos orchestrator
    [ "${status}" = 0 ] || exit 1
    "${PAPER}/.venv/bin/python" "${HERE}/paper_campaigns.py" "${2:-150}" "${OUT_DIR}" || status=1
    "${PG_BIN}/pg_dump" "postgresql://${EOS_POSTGRES_USER}:${EOS_POSTGRES_PASSWORD}@localhost/eos" | gzip > "${OUT_DIR}/eos_database.sql.gz"
    stop_eos
    "${PAPER}/.venv/bin/ray" stop > /dev/null 2>&1
    exit "${status}"
    ;;
  probe)
    cp -r "${EXAMPLES}/color_lab_sim" "${CURRENT}/user/"
    start_simulation "${CURRENT}" .venv/bin/python user/color_lab_sim/device_drivers.py --no-nvidia
    exit
    ;;
  *) echo "unknown mode ${mode}"; exit 2 ;;
esac
if [ "${status}" = 0 ]; then echo "[demo] RESULT: PASS"; else echo "[demo] RESULT: FAIL"; fi
exit "${status}"

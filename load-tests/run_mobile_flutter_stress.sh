#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
JMX_FILE="${SCRIPT_DIR}/mobile_flutter_stress_test.jmx"

PROTOCOL="${PROTOCOL:-https}"
HOST="${HOST:-160.191.87.202.sslip.io}"
PORT="${PORT:-443}"
TEACHER_THREADS="${TEACHER_THREADS:-50}"
PARENT_THREADS="${PARENT_THREADS:-50}"
RAMPUP="${RAMPUP:-30}"
DURATION="${DURATION:-180}"
WRITE_PERCENT="${WRITE_PERCENT:-20}"
THINK_TIME_MS="${THINK_TIME_MS:-300}"
TEACHER_USER="${TEACHER_USER:-}"
TEACHER_PASS="${TEACHER_PASS:-}"
PARENT_USER="${PARENT_USER:-}"
PARENT_PASS="${PARENT_PASS:-}"
JMETER_BIN="${JMETER_BIN:-jmeter}"

usage() {
  cat <<EOF
Cách dùng:
  $(basename "$0") --tu <teacher_user> --tp <teacher_pass> --pu <parent_user> --pp <parent_pass> [tùy chọn]

Tùy chọn:
  --tu                 Tài khoản Giáo viên (hoặc biến TEACHER_USER)
  --tp                 Mật khẩu Giáo viên (hoặc biến TEACHER_PASS)
  --pu                 Tài khoản Phụ huynh (hoặc biến PARENT_USER)
  --pp                 Mật khẩu Phụ huynh (hoặc biến PARENT_PASS)
  --tt                 Số threads Giáo viên (mặc định: 50)
  --pt                 Số threads Phụ huynh (mặc định: 50)
  -r, --rampup         Thời gian ramp-up giây (mặc định: 30)
  -d, --duration       Thời gian chạy stress giây (mặc định: 180)
  -w, --write-percent  Tỷ lệ % ghi nhẹ đánh dấu đã đọc (mặc định: 20)
  -H, --host           Domain hoặc IP target (mặc định: 160.191.87.202.sslip.io)
  -P, --port           Cổng target (mặc định: 443)
  -h, --help           Hiển thị hướng dẫn
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --tu) TEACHER_USER="${2:-}"; shift 2 ;;
    --tp) TEACHER_PASS="${2:-}"; shift 2 ;;
    --pu) PARENT_USER="${2:-}"; shift 2 ;;
    --pp) PARENT_PASS="${2:-}"; shift 2 ;;
    --tt) TEACHER_THREADS="${2:-}"; shift 2 ;;
    --pt) PARENT_THREADS="${2:-}"; shift 2 ;;
    -r|--rampup) RAMPUP="${2:-}"; shift 2 ;;
    -d|--duration) DURATION="${2:-}"; shift 2 ;;
    -w|--write-percent) WRITE_PERCENT="${2:-}"; shift 2 ;;
    -H|--host) HOST="${2:-}"; shift 2 ;;
    -P|--port) PORT="${2:-}"; shift 2 ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Tham số không hợp lệ: $1" >&2; usage; exit 1 ;;
  esac
done

if [[ -z "$TEACHER_USER" || -z "$TEACHER_PASS" || -z "$PARENT_USER" || -z "$PARENT_PASS" ]]; then
  echo "Lỗi: Thiếu tài khoản/mật khẩu Giáo viên hoặc Phụ huynh." >&2
  usage
  exit 1
fi

TIMESTAMP="$(date +%Y%m%d_%H%M%S)"
RUN_DIR="${SCRIPT_DIR}/results/mobile_${TIMESTAMP}"
JTL_FILE="${RUN_DIR}/results.jtl"
REPORT_DIR="${RUN_DIR}/html-report"
LOG_FILE="${RUN_DIR}/jmeter.log"

mkdir -p "$RUN_DIR"
export JVM_ARGS="${JVM_ARGS:--Xms512m -Xmx2g}"

"$JMETER_BIN" -n \
  -t "$JMX_FILE" \
  -l "$JTL_FILE" \
  -j "$LOG_FILE" \
  -e -o "$REPORT_DIR" \
  -Jprotocol="$PROTOCOL" \
  -Jhost="$HOST" \
  -Jport="$PORT" \
  -Jteacher_username="$TEACHER_USER" \
  -Jteacher_password="$TEACHER_PASS" \
  -Jparent_username="$PARENT_USER" \
  -Jparent_password="$PARENT_PASS" \
  -Jteacher_threads="$TEACHER_THREADS" \
  -Jparent_threads="$PARENT_THREADS" \
  -Jrampup="$RAMPUP" \
  -Jduration="$DURATION" \
  -Jwrite_percent="$WRITE_PERCENT" \
  -Jthink_time_ms="$THINK_TIME_MS"

echo "Hoàn tất! Báo cáo HTML: ${REPORT_DIR}/index.html"

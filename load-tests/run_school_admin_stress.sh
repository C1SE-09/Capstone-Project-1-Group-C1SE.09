#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
JMX_FILE="${SCRIPT_DIR}/school_admin_stress_test.jmx"

PROTOCOL="${PROTOCOL:-https}"
HOST="${HOST:-160.191.87.202.sslip.io}"
PORT="${PORT:-443}"
THREADS="${THREADS:-200}"
RAMPUP="${RAMPUP:-60}"
DURATION="${DURATION:-240}"
CRUD_PERCENT="${CRUD_PERCENT:-20}"
THINK_TIME_MS="${THINK_TIME_MS:-300}"
USERNAME="${SCHOOL_ADMIN_USER:-}"
PASSWORD="${SCHOOL_ADMIN_PASS:-}"
JMETER_BIN="${JMETER_BIN:-jmeter}"

usage() {
  cat <<EOF
Cách dùng:
  $(basename "$0") -u <username> -p <password> [tùy chọn]

Tùy chọn:
  -u, --username       Tên đăng nhập / email / SĐT School Admin (hoặc biến SCHOOL_ADMIN_USER)
  -p, --password       Mật khẩu School Admin (hoặc biến SCHOOL_ADMIN_PASS)
  -t, --threads        Số virtual users (mặc định: 200)
  -r, --rampup         Thời gian ramp-up tính bằng giây (mặc định: 60)
  -d, --duration       Thời gian chạy stress tính bằng giây (mặc định: 240)
  -c, --crud-percent   Tỷ lệ % thực thi nhánh CRUD Create/Update/Delete (mặc định: 20)
  -H, --host           Domain hoặc IP target (mặc định: 160.191.87.202.sslip.io)
  -P, --port           Cổng target (mặc định: 443)
      --protocol       http hoặc https (mặc định: https)
      --think-time     Think time cơ sở mỗi vòng ms (mặc định: 300)
  -h, --help           Hiển thị hướng dẫn này

Ví dụ:
  # Chạy mức nhẹ kiểm chứng trước
  $(basename "$0") -u admin_truong -p "MatKhau" -t 20 -r 10 -d 30

  # Chạy stress mức nặng mặc định (200 threads, 4 phút)
  SCHOOL_ADMIN_USER=admin_truong SCHOOL_ADMIN_PASS="MatKhau" $(basename "$0")
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    -u|--username) USERNAME="${2:-}"; shift 2 ;;
    -p|--password) PASSWORD="${2:-}"; shift 2 ;;
    -t|--threads) THREADS="${2:-}"; shift 2 ;;
    -r|--rampup) RAMPUP="${2:-}"; shift 2 ;;
    -d|--duration) DURATION="${2:-}"; shift 2 ;;
    -c|--crud-percent) CRUD_PERCENT="${2:-}"; shift 2 ;;
    -H|--host) HOST="${2:-}"; shift 2 ;;
    -P|--port) PORT="${2:-}"; shift 2 ;;
    --protocol) PROTOCOL="${2:-}"; shift 2 ;;
    --think-time) THINK_TIME_MS="${2:-}"; shift 2 ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Tham số không hợp lệ: $1" >&2; usage; exit 1 ;;
  esac
done

if [[ -z "$USERNAME" || -z "$PASSWORD" ]]; then
  echo "Lỗi: Thiếu username hoặc password School Admin." >&2
  usage
  exit 1
fi

if ! command -v "$JMETER_BIN" >/dev/null 2>&1; then
  echo "Lỗi: Không tìm thấy lệnh '$JMETER_BIN' trong PATH." >&2
  echo "Gợi ý: Cài đặt JMeter hoặc truyền đường dẫn qua biến môi trường JMETER_BIN=/path/to/jmeter" >&2
  exit 1
fi

TIMESTAMP="$(date +%Y%m%d_%H%M%S)"
RUN_DIR="${SCRIPT_DIR}/results/run_${TIMESTAMP}"
JTL_FILE="${RUN_DIR}/results.jtl"
REPORT_DIR="${RUN_DIR}/html-report"
LOG_FILE="${RUN_DIR}/jmeter.log"

mkdir -p "$RUN_DIR"

echo "============================================================"
echo "KinderLog School Admin Stress Test"
echo "Target     : ${PROTOCOL}://${HOST}:${PORT}"
echo "Profile    : threads=${THREADS}, rampup=${RAMPUP}s, duration=${DURATION}s, crud=${CRUD_PERCENT}%"
echo "Output Dir : ${RUN_DIR}"
echo "============================================================"

export JVM_ARGS="${JVM_ARGS:--Xms512m -Xmx2g}"

"$JMETER_BIN" -n \
  -t "$JMX_FILE" \
  -l "$JTL_FILE" \
  -j "$LOG_FILE" \
  -e -o "$REPORT_DIR" \
  -Jprotocol="$PROTOCOL" \
  -Jhost="$HOST" \
  -Jport="$PORT" \
  -Jusername="$USERNAME" \
  -Jpassword="$PASSWORD" \
  -Jthreads="$THREADS" \
  -Jrampup="$RAMPUP" \
  -Jduration="$DURATION" \
  -Jcrud_percent="$CRUD_PERCENT" \
  -Jthink_time_ms="$THINK_TIME_MS"

echo "============================================================"
echo "Hoàn tất! Mở báo cáo HTML tại:"
echo "  ${REPORT_DIR}/index.html"
echo "============================================================"

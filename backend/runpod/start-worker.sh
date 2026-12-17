#!/usr/bin/env bash
# ==============================================================================
#  Chạy Celery worker trên RunPod (GPU)
#  Chạy mỗi lần bật pod.
#
#  Dùng:
#    cd /workspace/kinderlog/backend
#    bash runpod/start-worker.sh
#
#  Script này KHÔNG cài gì, KHÔNG tải gì: mọi thứ (venv, model, tokenizer,
#  ffmpeg) đã nằm sẵn trên Network Volume từ lần chạy setup-worker.sh đầu.
#  Nếu thiếu gì, script tự gọi setup-worker.sh để phục hồi (dùng cache trên
#  NV nên không tải lại gì).
# ==============================================================================
set -euo pipefail

NV_ROOT="/workspace/kinderlog"

# Tự dò thư mục chứa backend (xem setup-worker.sh để giải thích).
resolve_repo_dir() {
  local base="$1"
  if [[ -f "$base/requirements.txt" && -d "$base/app" ]]; then
    echo "$base"
  elif [[ -f "$base/backend/requirements.txt" && -d "$base/backend/app" ]]; then
    echo "$base/backend"
  else
    echo ""
  fi
}
REPO_DIR="$(resolve_repo_dir "$NV_ROOT")"
if [[ -z "$REPO_DIR" ]]; then
  echo "❌ Không tìm thấy thư mục backend trong $NV_ROOT" >&2
  exit 1
fi
cd "$REPO_DIR"

VENV_DIR="${KINDERLOG_VENV_DIR:-$REPO_DIR/venv}"

log() { echo -e "\n\033[1;36m==> $1\033[0m"; }

# ── Cache HF trên NV ────────────────────────────────────────────────────────
export HF_HOME="$NV_ROOT/.hf-cache"


# ── SSH tunnel tới VPS: Redis/Postgres/MinIO chỉ mở trên tailnet ────────────
# Pod RunPod là container không có TUN/CAP_NET_ADMIN → KHÔNG chạy được Tailscale.
# Thay vào đó: mở SSH tunnel (cổng 22 mở công khai) sang VPS, chuyển 6379/5432/9000
# về localhost trong pod. .env dùng localhost thay vì IP.
# Key pod→VPS: /root/.ssh/vps_tunnel (pub key đã thêm vào authorized_keys trên VPS).
# VPS_TAILNET_IP = IP Tailscale của VPS (nơi Redis/Postgres/MinIO đang nghe).
VPS_IP="$(cat "$NV_ROOT/vps_ip" 2>/dev/null || true)"
# Key nên nằm trên Network Volume để sống qua mỗi lần migrate pod.
# Fallback /root/.ssh/vps_tunnel cho các pod cũ đã tạo key ở đó.
TUNNEL_KEY="${TUNNEL_KEY:-$NV_ROOT/.ssh/vps_tunnel}"
if [[ ! -f "$TUNNEL_KEY" && -f /root/.ssh/vps_tunnel ]]; then
  TUNNEL_KEY=/root/.ssh/vps_tunnel
fi
VPS_TAILNET_IP="${VPS_TAILNET_IP:-100.81.43.3}"

# /workspace là Network Volume (NFS) → chmod không có tác dụng, ssh từ chối key
# có quyền 0666 ("bad permissions"). Copy key sang ổ local của container rồi
# chmod 600 trước khi dùng.
if [[ -f "$TUNNEL_KEY" ]]; then
  LOCAL_KEY="/root/.ssh/kinderlog_tunnel_key"
  mkdir -p /root/.ssh && chmod 700 /root/.ssh
  cp "$TUNNEL_KEY" "$LOCAL_KEY" && chmod 600 "$LOCAL_KEY" && TUNNEL_KEY="$LOCAL_KEY"
fi

ports_listening() {
  ss -lnt 2>/dev/null | grep ":6379 " >/dev/null \
    && ss -lnt 2>/dev/null | grep ":5432 " >/dev/null \
    && ss -lnt 2>/dev/null | grep ":9000 " >/dev/null
}

if [[ -n "$VPS_IP" && -f "$TUNNEL_KEY" ]]; then
  if ports_listening; then
    log "Tunnel tới VPS đã mở (6379/5432/9000 trên localhost)"
  else
    log "Mở SSH tunnel tới VPS ($VPS_IP → $VPS_TAILNET_IP)"
    ssh -f -N \
      -L "6379:${VPS_TAILNET_IP}:6379" \
      -L "5432:${VPS_TAILNET_IP}:5432" \
      -L "9000:${VPS_TAILNET_IP}:9000" \
      -i "$TUNNEL_KEY" \
      -o IdentitiesOnly=yes \
      -o BatchMode=yes \
      -o StrictHostKeyChecking=accept-new \
      -o ConnectTimeout=10 \
      -o ServerAliveInterval=30 \
      -o ServerAliveCountMax=3 \
      -o ExitOnForwardFailure=yes \
      "root@${VPS_IP}" || echo "⚠️  Không mở được SSH tunnel"
    sleep 1
  fi
elif [[ -n "$VPS_IP" ]]; then
  echo "⚠️  Không thấy SSH key $TUNNEL_KEY → không mở được tunnel." >&2
  echo "   Tạo key trên Network Volume rồi thêm public key vào VPS (xem runpod/README.md)." >&2
fi

# ── Tự phục hồi nếu thiếu venv ──────────────────────────────────────────────
if [[ ! -f "$VENV_DIR/bin/python" ]]; then
  if [[ -z "$VPS_IP" ]]; then
    echo "❌ Chưa có virtualenv và không biết IP VPS để cài lại." >&2
    echo "   Chạy: bash runpod/setup-worker.sh <IP_VPS>" >&2
    exit 1
  fi
  log "Chưa có virtualenv — tự chạy setup-worker.sh (dùng cache trên NV, không tải lại)"
  bash runpod/setup-worker.sh "$VPS_IP"
fi

# ── git (tiện cho git pull code mới) ─────────────────────────────────────────
# git cài trên container disk → mất khi pod bị terminate. Cài lại từ cache .deb
# trên NV (không tải lại từ internet). Worker KHÔNG cần git → lỗi ở đây không
# chặn việc chạy worker.
if ! command -v git >/dev/null 2>&1; then
  APT_CACHE_DIR="$NV_ROOT/.apt-cache"
  APT_LISTS_DIR="$NV_ROOT/.apt-lists"
  if [[ -d "$APT_CACHE_DIR" ]]; then
    echo "==> Thiếu git — cài lại từ cache apt trên Network Volume..."
    APT_OPTS=(
      -o "Dir::Cache::archives=$APT_CACHE_DIR/"
      -o "Dir::State::lists=$APT_LISTS_DIR/"
    )
    apt-get update -qq "${APT_OPTS[@]}" >/dev/null 2>&1 || true
    apt-get install -y -qq "${APT_OPTS[@]}" git >/dev/null 2>&1 \
      || echo "    (không cài được git — worker vẫn chạy bình thường)"
  fi
fi

# ── (tuỳ chọn) Tailscale: CHỈ dùng khi pod cho phép TUN + CAP_NET_ADMIN ──────
# Mặc định pod RunPod không cho nên phần này bị bỏ qua; tunnel SSH ở trên lo việc
# kết nối. Nếu pod nào chạy được Tailscale thì set TAILSCALE_AUTHKEY trong .env,
# và đặt VPS_TAILNET_IP để tunnel (nếu dùng) trỏ đúng IP tailnet.
TAILSCALE_AUTHKEY="${TAILSCALE_AUTHKEY:-$(grep -E '^TAILSCALE_AUTHKEY=' .env 2>/dev/null | cut -d= -f2- || true)}"
if [[ -n "$TAILSCALE_AUTHKEY" ]] && [[ ! -e /dev/net/tun ]]; then
  echo "==> Bỏ qua Tailscale: pod không có /dev/net/tun (dùng SSH tunnel thay thế)"
  TAILSCALE_AUTHKEY=""
fi
if [[ -n "$TAILSCALE_AUTHKEY" ]]; then
  if ! command -v tailscale >/dev/null 2>&1; then
    log "Thiếu tailscale — cài từ tailscale.com"
    curl -fsSL https://tailscale.com/install.sh | sh || echo "⚠️  Không cài được tailscale"
  fi
  if command -v tailscale >/dev/null 2>&1 && ! tailscale ip -4 >/dev/null 2>&1; then
    # Pod là container, không có systemd → tailscaled không tự chạy. Khởi động tay.
    if ! pgrep -x tailscaled >/dev/null 2>&1; then
      log "Khởi động tailscaled (container không có systemd)"
      mkdir -p /var/run/tailscale /var/lib/tailscale
      nohup tailscaled --state=/var/lib/tailscale/tailscaled.state \
        --socket=/var/run/tailscale/tailscaled.sock > /tmp/tailscaled.log 2>&1 &
      sleep 3
    fi
    log "Đăng nhập tailnet"
    tailscale up --authkey="$TAILSCALE_AUTHKEY" --hostname="runpod-$(hostname)" --accept-routes \
      || echo "⚠️  tailscale up thất bại"
  fi
  command -v tailscale >/dev/null 2>&1 && tailscale status 2>/dev/null | head -5 || true
fi

# shellcheck disable=SC1091
source "$VENV_DIR/bin/activate"

# ── Kiểm tra model trên NV ──────────────────────────────────────────────────
MODEL_DIR="$REPO_DIR/models/PhoWhisper-large-ct2"
if [[ ! -f "$MODEL_DIR/model.bin" || ! -f "$MODEL_DIR/tokenizer.json" ]]; then
  echo "❌ Chưa có model đầy đủ tại $MODEL_DIR" >&2
  echo "   Chạy: bash runpod/setup-worker.sh <IP_VPS>" >&2
  exit 1
fi

# Venv phụ thuộc python của container. Nếu image đổi phiên bản python, venv
# có thể hỏng — phát hiện sớm để biết phải setup lại.
if ! python -c "import ctranslate2" >/dev/null 2>&1; then
  echo "❌ Venv không dùng được (đổi image/python version?)." >&2
  echo "   Chạy lại: bash runpod/setup-worker.sh <IP_VPS>" >&2
  exit 1
fi

# ── ffmpeg: bản static trên NV, không phụ thuộc container disk ──────────────
if [[ -x "$NV_ROOT/bin/ffmpeg" ]]; then
  export PATH="$NV_ROOT/bin:$PATH"
fi
if ! command -v ffmpeg >/dev/null 2>&1; then
  echo "❌ Không tìm thấy ffmpeg (cả trên NV lẫn trong container)." >&2
  echo "   Chạy lại: bash runpod/setup-worker.sh <IP_VPS>" >&2
  exit 1
fi
echo "==> ffmpeg: $(command -v ffmpeg)"

# ── Thư viện CUDA của pip package (nằm trong venv) ──────────────────────────
# Phải resolve đường dẫn thật: biến "python3.*" KHÔNG được glob expand trong
# LD_LIBRARY_PATH nên bản cũ trỏ tới path sai và CUDA lib không được nạp.
NV_SITE="$(python -c 'import site; print(site.getsitepackages()[0])')"
CUDA_LIBS=""
for pkg in cublas cudnn; do
  if [[ -d "$NV_SITE/nvidia/$pkg/lib" ]]; then
    CUDA_LIBS="$CUDA_LIBS:$NV_SITE/nvidia/$pkg/lib"
  fi
done
if [[ -n "$CUDA_LIBS" ]]; then
  export LD_LIBRARY_PATH="${CUDA_LIBS#:}:${LD_LIBRARY_PATH:-}"
fi

# Model đã nằm trên NV → không cần network lúc load.
export HF_HUB_OFFLINE="${HF_HUB_OFFLINE:-1}"

# --pool=prefork + concurrency=1: nạp đúng 1 model vào VRAM, tránh OOM.
exec celery \
  -A app.tasks.celery_app.celery_app worker \
  --loglevel=info \
  --concurrency=1 \
  --pool=prefork \
  -Q audio

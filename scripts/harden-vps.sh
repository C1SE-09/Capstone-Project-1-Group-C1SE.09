#!/usr/bin/env bash
# ==============================================================================
#  Hardening cơ bản cho Ubuntu 24.04 VPS (KinderLog)
#  Chạy trên VPS với quyền sudo/root:
#    sudo bash scripts/harden-vps.sh
# ==============================================================================
set -euo pipefail

if [[ "$EUID" -ne 0 ]]; then
  echo "❌ Vui lòng chạy script với sudo hoặc quyền root." >&2
  exit 1
fi

echo "==> 1/5 Cập nhật hệ thống & bật unattended-upgrades..."
apt-get update -qq
DEBIAN_FRONTEND=noninteractive apt-get install -y -qq ufw fail2ban unattended-upgrades
dpkg-reconfigure -f noninteractive unattended-upgrades >/dev/null 2>&1 || true

echo "==> 2/5 Bảo vệ quyền truy cập file .env..."
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(dirname "$SCRIPT_DIR")"
if [[ -f "$PROJECT_ROOT/.env" ]]; then
  chmod 600 "$PROJECT_ROOT/.env"
  echo "    Đã đặt chmod 600 cho $PROJECT_ROOT/.env"
fi

echo "==> 3/5 Cấu hình UFW Firewall (chỉ mở 22, 80, 443)..."
ufw default deny incoming
ufw default allow outgoing
ufw allow 22/tcp comment 'SSH'
ufw allow 80/tcp comment 'HTTP'
ufw allow 443/tcp comment 'HTTPS'
ufw --force enable

echo "==> 4/5 Chặn Docker bypass UFW qua chuỗi DOCKER-USER..."
AFTER_RULES="/etc/ufw/after.rules"
MARKER="# BEGIN KINDERLOG DOCKER-USER"
if ! grep -q "$MARKER" "$AFTER_RULES"; then
  cat <<'EOF' >> "$AFTER_RULES"

# BEGIN KINDERLOG DOCKER-USER
*filter
:DOCKER-USER - [0:0]
# Cho phép kết nối từ localhost, Docker nội bộ và Tailscale (tailscale0)
-A DOCKER-USER -i lo -j RETURN
-A DOCKER-USER -i tailscale0 -j RETURN
-A DOCKER-USER -m conntrack --ctstate ESTABLISHED,RELATED -j RETURN
# Chặn truy cập từ bên ngoài vào các cổng nội bộ nếu lỡ bind 0.0.0.0
-A DOCKER-USER -p tcp -m multiport --dports 5432,6379,9000,9001 -j DROP
-A DOCKER-USER -j RETURN
COMMIT
# END KINDERLOG DOCKER-USER
EOF
  ufw reload
  echo "    Đã thêm rule DOCKER-USER vào $AFTER_RULES"
else
  echo "    Rule DOCKER-USER đã tồn tại — bỏ qua"
fi

echo "==> 5/5 Bật Fail2Ban cho SSH & kiểm tra khóa SSH..."
cat <<'EOF' > /etc/fail2ban/jail.d/sshd.local
[sshd]
enabled = true
port = ssh
maxretry = 5
bantime = 1h
findtime = 10m
EOF
systemctl enable --now fail2ban
systemctl restart fail2ban

# Chỉ tắt PasswordAuthentication nếu đã có ít nhất 1 SSH public key
AUTH_KEYS_COUNT=0
for kf in /root/.ssh/authorized_keys /home/*/.ssh/authorized_keys; do
  if [[ -f "$kf" ]] && grep -qE '^ssh-(ed25519|rsa|ecdsa)' "$kf"; then
    AUTH_KEYS_COUNT=$((AUTH_KEYS_COUNT + 1))
  fi
done

if [[ "$AUTH_KEYS_COUNT" -gt 0 ]]; then
  cat <<'EOF' > /etc/ssh/sshd_config.d/99-kinderlog-hardening.conf
PasswordAuthentication no
PermitRootLogin prohibit-password
PubkeyAuthentication yes
EOF
  sshd -t && systemctl reload ssh
  echo "    Đã tắt đăng nhập SSH bằng mật khẩu (PasswordAuthentication no)."
else
  echo "⚠️  Chưa thấy SSH key trong authorized_keys — GIỮ NGUYÊN PasswordAuthentication để tránh tự khóa SSH."
  echo "    Hãy thêm SSH key trước, sau đó chạy lại script này."
fi

echo ""
echo "✅ Hoàn tất hardening VPS!"
echo "👉 Gợi ý tiếp theo cho RunPod:"
echo "   1. Cài Tailscale trên VPS: curl -fsSL https://tailscale.com/install.sh | sh && sudo tailscale up"
echo "   2. Lấy IP Tailscale (tailscale ip -4) đặt vào INTERNAL_BIND_IP trong .env trên VPS."
echo "   3. Cài Tailscale trên RunPod Worker và trỏ DATABASE_URL/REDIS_URL/MINIO_ENDPOINT về IP Tailscale đó."

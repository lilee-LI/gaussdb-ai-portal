#!/usr/bin/env bash
set -euo pipefail

APP_DIR="/opt/gaussdb-portal"
PORT="${PORT:-8080}"
EDIT_TOKEN="${PORTAL_EDIT_TOKEN:-}"

echo "[1/4] 检查 Python3..."
command -v python3 >/dev/null 2>&1 || { echo "请先安装 python3"; exit 1; }

echo "[2/4] 准备目录 $APP_DIR..."
mkdir -p "$APP_DIR/data" "$APP_DIR/static"
chmod +x "$APP_DIR/server.py"

echo "[3/4] 写入 systemd 守护服务 gaussdb-portal.service..."
cat >/etc/systemd/system/gaussdb-portal.service <<EOF
[Unit]
Description=GaussDB AI Engineering & Knowledge Portal
After=network.target

[Service]
Type=simple
WorkingDirectory=$APP_DIR
Environment="PORT=$PORT"
Environment="HOST=0.0.0.0"
Environment="PORTAL_EDIT_TOKEN=$EDIT_TOKEN"
ExecStart=/usr/bin/python3 $APP_DIR/server.py
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable gaussdb-portal
systemctl restart gaussdb-portal

echo "[4/4] 尝试放行防火墙端口 $PORT 并验证健康检查..."
if command -v ufw >/dev/null 2>&1 && ufw status | grep -q "Status: active"; then
  ufw allow "${PORT}/tcp" || true
elif command -v firewall-cmd >/dev/null 2>&1 && systemctl is-active --quiet firewalld; then
  firewall-cmd --permanent --add-port="${PORT}/tcp" || true
  firewall-cmd --reload || true
fi

sleep 1
curl -fsS "http://127.0.0.1:${PORT}/api/health"
echo ""
echo "部署完成！服务运行在端口 ${PORT}。"

#!/usr/bin/env bash
# Generate self-signed TLS material for local / dev docker compose.
# Outputs: config/emqx (EMQX MQTT TLS), nginx/ssl (HTTPS), edge/certs (CA for edge).
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
CN="${1:-localhost}"
DAYS=3650

EMQX_DIR="$ROOT/config/emqx"
NGINX_DIR="$ROOT/nginx/ssl"
EDGE_DIR="$ROOT/edge/certs"

mkdir -p "$EMQX_DIR" "$NGINX_DIR" "$EDGE_DIR"

openssl genrsa -out "$EMQX_DIR/ca.key" 4096
openssl req -new -x509 -days "$DAYS" -key "$EMQX_DIR/ca.key" -out "$EMQX_DIR/ca.crt" \
  -subj "/CN=Predictive Maintenance Dev CA/O=Integra/C=TH"

openssl genrsa -out "$EMQX_DIR/server.key" 2048
openssl req -new -key "$EMQX_DIR/server.key" -out "$EMQX_DIR/server.csr" \
  -subj "/CN=${CN}/O=Integra/C=TH"

cat > "$EMQX_DIR/server.ext" <<EOF
subjectAltName=DNS:localhost,DNS:mqtt,DNS:pm_mqtt,IP:127.0.0.1
EOF

openssl x509 -req -days "$DAYS" -in "$EMQX_DIR/server.csr" \
  -CA "$EMQX_DIR/ca.crt" -CAkey "$EMQX_DIR/ca.key" -CAcreateserial \
  -out "$EMQX_DIR/server.crt" -extfile "$EMQX_DIR/server.ext"

rm -f "$EMQX_DIR/server.csr" "$EMQX_DIR/server.ext" "$EMQX_DIR/ca.srl"

# EMQX default listener names (only needed if certs are mounted at /opt/emqx/etc/certs).
ln -sf server.crt "$EMQX_DIR/cert.pem"
ln -sf server.key "$EMQX_DIR/key.pem"
ln -sf ca.crt "$EMQX_DIR/cacert.pem"

cp "$EMQX_DIR/server.crt" "$EMQX_DIR/server.key" "$NGINX_DIR/"
cp "$EMQX_DIR/ca.crt" "$EDGE_DIR/"

chmod 600 "$EMQX_DIR"/*.key "$NGINX_DIR"/*.key 2>/dev/null || true

echo "Generated dev TLS certs:"
echo "  EMQX / MQTT TLS: $EMQX_DIR/{ca.crt,server.crt,server.key}"
echo "  Nginx HTTPS:     $NGINX_DIR/{server.crt,server.key}"
echo "  Edge CA only:    $EDGE_DIR/ca.crt"

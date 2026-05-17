#!/bin/bash
# InfluxDB post-init setup: create downsampled buckets and continuous queries
# Runs automatically via docker-entrypoint-initdb.d after the primary bucket is created.

set -euo pipefail

# Entrypoint exports INFLUX_HOST for the temporary init listener; use env auth for CLI.
export INFLUX_TOKEN="${DOCKER_INFLUXDB_INIT_ADMIN_TOKEN}"
export INFLUX_ORG="${DOCKER_INFLUXDB_INIT_ORG}"

echo "→ Creating downsampled buckets..."

# 1-minute aggregates — 2 years retention
influx bucket create \
  --name "${INFLUXDB_BUCKET_1M:-sensor_readings_1m}" \
  --org "${DOCKER_INFLUXDB_INIT_ORG}" \
  --retention 17520h || true   # 17520h = 2 years

# 1-hour aggregates — 5 years retention
influx bucket create \
  --name "${INFLUXDB_BUCKET_1H:-sensor_readings_1h}" \
  --org "${DOCKER_INFLUXDB_INIT_ORG}" \
  --retention 43800h || true   # 43800h = 5 years

echo "→ Creating downsampling tasks (Flux)..."

# Task: raw → 1-minute mean (runs every 5 minutes, covers last 10 min)
influx task create --org "${DOCKER_INFLUXDB_INIT_ORG}" <<EOF || true
option task = {
  name: "downsample_1m",
  every: 5m,
  offset: 30s
}

from(bucket: "${DOCKER_INFLUXDB_INIT_BUCKET}")
  |> range(start: -10m)
  |> filter(fn: (r) => r._measurement == "sensor_readings")
  |> filter(fn: (r) => r._field == "value")
  |> aggregateWindow(every: 1m, fn: mean, createEmpty: false)
  |> set(key: "_measurement", value: "sensor_readings")
  |> to(bucket: "${INFLUXDB_BUCKET_1M:-sensor_readings_1m}", org: "${DOCKER_INFLUXDB_INIT_ORG}")
EOF

# Task: 1m → 1-hour mean (runs every hour)
influx task create --org "${DOCKER_INFLUXDB_INIT_ORG}" <<EOF || true
option task = {
  name: "downsample_1h",
  every: 1h,
  offset: 5m
}

from(bucket: "${INFLUXDB_BUCKET_1M:-sensor_readings_1m}")
  |> range(start: -2h)
  |> filter(fn: (r) => r._measurement == "sensor_readings")
  |> filter(fn: (r) => r._field == "value")
  |> aggregateWindow(every: 1h, fn: mean, createEmpty: false)
  |> set(key: "_measurement", value: "sensor_readings")
  |> to(bucket: "${INFLUXDB_BUCKET_1H:-sensor_readings_1h}", org: "${DOCKER_INFLUXDB_INIT_ORG}")
EOF

echo "✓ InfluxDB setup complete."
echo "  Buckets: raw (90d) | 1m (2yr) | 1h (5yr)"
echo "  Tasks:   downsample_1m | downsample_1h"

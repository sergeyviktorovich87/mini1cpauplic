#!/usr/bin/env bash
# Read-only; no installation, no secrets, no config dumps.
set -euo pipefail
[[ $# == 1 && "$1" =~ ^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$ ]] || { echo 'Usage: preflight.sh CADDY_CONTAINER'; exit 1; }
caddy=$1
echo '=== Mini1C VPS preflight (read-only) ==='
nproc
free -m
swapon --show
df -h / /var/lib/docker
df -ih / /var/lib/docker
docker version --format 'Docker server {{.Server.Version}}'
docker compose version
docker ps --format 'table {{.Names}}\t{{.Status}}\t{{.Ports}}'
docker stats --no-stream --format 'table {{.Name}}\t{{.MemUsage}}\t{{.CPUPerc}}'
docker network ls
docker system df
docker inspect -f '{{.State.Running}} {{.Config.Image}}' "$caddy"
docker inspect -f '{{range .Mounts}}{{println .Type .Source .Destination .RW}}{{end}}' "$caddy"
docker inspect -f '{{range $k,$v := .NetworkSettings.Networks}}{{println $k $v.IPAddress}}{{end}}' "$caddy"
docker exec "$caddy" caddy version
echo 'MINI_PREFLIGHT_OK (read-only; inspect outputs before proceeding)'

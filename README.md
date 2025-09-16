# hetzner_exporter

Prometheus-Exporter für die **Hetzner Cloud API v1** (https://api.hetzner.cloud).  
Liefert Meta-Metriken zu Servern, Volumes, Load Balancern und Floating IPs.

> Live OS-Metriken (CPU/RAM/Disk) kommen wie üblich über `node_exporter` auf den VMs.

## Start (Docker)

```bash
docker build -t hetzner-exporter .
docker run -e HETZNER_TOKEN=xxxx -p 9502:9502 hetzner-exporter
```

Oder via Compose:

```yaml
services:
  hetzner-exporter:
    build: .
    environment:
      HETZNER_TOKEN: ${HETZNER_TOKEN}
      HETZNER_SCOPE: "project-a"
    ports:
      - "9502:9502"
    restart: unless-stopped
```

## Prometheus

```yaml
- job_name: hetzner_exporter
  static_configs:
    - targets: ["hetzner-exporter:9502"]
```

## Environment

- `HETZNER_TOKEN` (**required**)
- `HETZNER_API_ENDPOINT` (default: `https://api.hetzner.cloud/v1`)
- `EXPORTER_PORT` (default: `9502`)
- `SCRAPE_INTERVAL` seconds (default: `30`)
- `HTTP_TIMEOUT` seconds (default: `10`)
- `HETZNER_SCOPE` (free label, default: `project`)

## Exponierte Metriken (Auszug)

- `hetzner_server_info{ id, name, status, type, datacenter, location, project_scope } 1`
- `hetzner_servers_total{ status, type, location } N`
- `hetzner_volume_info{ id, name, size_gb, location, attached, project_scope } 1`
- `hetzner_volumes_total{ location, attached } N`
- `hetzner_volumes_size_gb{ location, attached } SIZE`
- `hetzner_load_balancer_info{ id, name, location, type, project_scope } 1`
- `hetzner_lb_targets_healthy{ lb_id, lb_name } N`
- `hetzner_lb_targets_unhealthy{ lb_id, lb_name } N`
- `hetzner_floating_ips_total{ type, home_location } N`
- `hetzner_api_rate_limit_remaining N`

## Lizenz
MIT

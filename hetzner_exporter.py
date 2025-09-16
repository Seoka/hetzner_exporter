import os, time, requests
from typing import Iterator, Dict, Any
from prometheus_client import start_http_server, Gauge, Counter
from prometheus_client.core import CollectorRegistry

API = os.getenv("HETZNER_API_ENDPOINT", "https://api.hetzner.cloud/v1")
TOKEN = os.environ.get("HETZNER_TOKEN")
PORT = int(os.getenv("EXPORTER_PORT", "9502"))
SCRAPE_INTERVAL = int(os.getenv("SCRAPE_INTERVAL", "30"))
TIMEOUT = float(os.getenv("HTTP_TIMEOUT", "10"))
SCOPE = os.getenv("HETZNER_SCOPE", "project")
APP_NAME = os.getenv("APP_NAME", "hetzner_exporter")

if not TOKEN:
    raise SystemExit("HETZNER_TOKEN environment variable must be set")

HEADERS = {
    "Authorization": f"Bearer {TOKEN}",
    "Accept": "application/json",
    "User-Agent": f"{APP_NAME} (+https://prometheus.io)"
}

def paged(endpoint: str, params: Dict[str, Any] | None = None) -> Iterator[Dict[str, Any]]:
    params = dict(params or {})
    page = 1
    while True:
        q = dict(params)
        q["page"] = page
        r = requests.get(f"{API}/{endpoint}", headers=HEADERS, params=q, timeout=TIMEOUT)
        r.raise_for_status()
        data = r.json()
        # Resource key equals endpoint plural name (servers, volumes, load_balancers, floating_ips)
        resource_key = endpoint.split("?")[0].split("/")[0]
        if not resource_key.endswith("s"):
            resource_key += "s"
        items = data.get(resource_key, [])
        for it in items:
            yield it
        meta = data.get("meta", {})
        p = meta.get("pagination", {})
        if not p or page >= p.get("last_page", page):
            break
        page += 1

def main():
    reg = CollectorRegistry()

    scrape_ok = Counter("hetzner_scrape_total", "Total scrapes", ["status"], registry=reg)
    rate_limit_remaining = Gauge("hetzner_api_rate_limit_remaining", "Remaining requests per 5m window", registry=reg)

    server_info = Gauge(
        "hetzner_server_info",
        "Server metadata as labels; value always 1",
        ["id","name","status","type","datacenter","location","project_scope"],
        registry=reg
    )
    servers_total = Gauge("hetzner_servers_total", "Number of servers", ["status","type","location"], registry=reg)

    volume_info = Gauge(
        "hetzner_volume_info",
        "Volume metadata as labels; value always 1",
        ["id","name","size_gb","location","attached","project_scope"],
        registry=reg
    )
    volumes_total = Gauge("hetzner_volumes_total", "Number of volumes", ["location","attached"], registry=reg)
    volumes_size_gb = Gauge("hetzner_volumes_size_gb", "Sum of volume size in GB", ["location","attached"], registry=reg)

    lb_info = Gauge(
        "hetzner_load_balancer_info",
        "Load balancer metadata as labels; value always 1",
        ["id","name","location","type","project_scope"],
        registry=reg
    )
    lb_targets_healthy = Gauge("hetzner_lb_targets_healthy", "Healthy targets per LB", ["lb_id","lb_name"], registry=reg)
    lb_targets_unhealthy = Gauge("hetzner_lb_targets_unhealthy", "Unhealthy targets per LB", ["lb_id","lb_name"], registry=reg)

    fip_total = Gauge("hetzner_floating_ips_total", "Floating IPs by type", ["type","home_location"], registry=reg)

    start_http_server(PORT, registry=reg)

    while True:
        try:
            # Clear series — we rebuild each loop
            for g in (servers_total, volume_info, volumes_total, volumes_size_gb,
                      server_info, lb_info, lb_targets_healthy, lb_targets_unhealthy, fip_total):
                try:
                    g.clear()
                except Exception:
                    pass

            # Servers
            cnt_map: Dict[tuple[str,str,str], int] = {}
            for s in paged("servers"):
                sid = str(s["id"])
                name = s.get("name","")
                status = s.get("status","unknown")
                stype = (s.get("server_type") or {}).get("name","")
                dc = (s.get("datacenter") or {}).get("name","")
                loc = ((s.get("datacenter") or {}).get("location") or {}).get("name","")
                server_info.labels(sid, name, status, stype, dc, loc, SCOPE).set(1)
                key = (status, stype, loc)
                cnt_map[key] = cnt_map.get(key, 0) + 1
            for (status, stype, loc), val in cnt_map.items():
                servers_total.labels(status, stype, loc).set(val)

            # Volumes
            v_count: Dict[tuple[str,str], int] = {}
            v_size: Dict[tuple[str,str], float] = {}
            for v in paged("volumes"):
                vid = str(v["id"])
                name = v.get("name","")
                size = float(v.get("size", 0))
                loc = (v.get("location") or {}).get("name","")
                attached = "true" if v.get("server") else "false"
                volume_info.labels(vid, name, f"{size:.0f}", loc, attached, SCOPE).set(1)
                v_count[(loc, attached)] = v_count.get((loc, attached), 0) + 1
                v_size[(loc, attached)] = v_size.get((loc, attached), 0.0) + size
            for (loc, attached), n in v_count.items():
                volumes_total.labels(loc, attached).set(n)
            for (loc, attached), total_size in v_size.items():
                volumes_size_gb.labels(loc, attached).set(total_size)

            # Load Balancers
            for lb in paged("load_balancers"):
                lb_id = str(lb["id"])
                name = lb.get("name","")
                loc = (lb.get("location") or {}).get("name","")
                lbt = (lb.get("load_balancer_type") or {}).get("name","")
                lb_info.labels(lb_id, name, loc, lbt, SCOPE).set(1)

                healthy = 0
                unhealthy = 0
                for tgt in lb.get("targets") or []:
                    for h in tgt.get("health_status") or []:
                        if h.get("status") == "healthy":
                            healthy += 1
                        else:
                            unhealthy += 1
                lb_targets_healthy.labels(lb_id, name).set(healthy)
                lb_targets_unhealthy.labels(lb_id, name).set(unhealthy)

            # Floating IPs
            fip_counts: Dict[tuple[str,str], int] = {}
            for ip in paged("floating_ips"):
                ftype = ip.get("type","")
                home = (ip.get("home_location") or {}).get("name","")
                fip_counts[(ftype, home)] = fip_counts.get((ftype, home), 0) + 1
            for (ftype, home), n in fip_counts.items():
                fip_total.labels(ftype, home).set(n)

            # Rate limit probe
            try:
                r = requests.get(f"{API}/servers", headers=HEADERS, timeout=TIMEOUT)
                remaining = r.headers.get("Ratelimit-Remaining") or r.headers.get("X-RateLimit-Remaining") or 0
                rate_limit_remaining.set(float(remaining))
            except Exception:
                pass

            scrape_ok.labels("success").inc()
        except requests.HTTPError:
            scrape_ok.labels("http_error").inc()
        except Exception:
            scrape_ok.labels("error").inc()
        time.sleep(SCRAPE_INTERVAL)

if __name__ == "__main__":
    main()

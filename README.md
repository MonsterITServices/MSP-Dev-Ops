# Monster IT Operations Portal & High-Availability Failover

Unified operations dashboard for **Monster IT** (`status.monster-it.co.uk`) built with **FastAPI**, **SQLite**, **Docker**, and **Tailwind CSS**. Includes WHMCS health & ticketing, WordPress fleet management, Push Heartbeat uptime monitoring, and automated **WireGuard + Cloudflare Tunnel** high-availability failover.

---

## Architecture Overview

| Component | Primary (`status`) | Failover (`status1`) |
| :--- | :--- | :--- |
| **Public IP** | `62.84.166.88` | `81.150.2.67` (Zero open inbound ports) |
| **WireGuard IP (`wg-failover`)** | `10.250.0.1/24` | `10.250.0.2/24` |
| **App Directory** | `/opt/monster-ops` | `/opt/monster-ops-standby` (3-min `rsync`) |
| **Docker App Port** | `127.0.0.1:8050` (behind Nginx) | `127.0.0.1:8050` (behind Nginx + `cloudflared`) |
| **Public Ingress** | Cloudflare Proxied `A` record | Cloudflare Tunnel `CNAME` (`<TUNNEL_ID>.cfargotunnel.com`) |

### Key Subsystems
* **Operations Portal (`monster-ops` container):** FastAPI backend (`app.py`, `uptime_api.py`, `whmcs_api.py`, etc.) backed by `/app/data/ops.db`.
* **WhatsApp Bridge (`waha` container):** Self-hosted WhatsApp Web session for shared inbox and outage alerts.
* **WireGuard over SSH/TCP Relay:** Bypasses upstream UDP blocks using `wg-tcp-relay.service` (`status`) + `wg-ssh-forward.service` & `wg-udp-client.service` (`status1`).
* **Automated Sync:** `monster-ops-sync.timer` on `status1` mirrors `/opt/monster-ops/` every 3 minutes over `10.250.0.1`.
* **DNS Failover:** `cf-failover.timer` on `status1` probes `62.84.166.88:443` directly every 60 seconds and flips Cloudflare DNS to the Tunnel `CNAME` after 3 consecutive failures.

---

## 1. Portal Deployment & Updates

### Primary Server (`status`)
```bash
cd /opt/monster-ops
docker compose up -d --build monster-ops
docker logs --tail 25 monster-ops
```

### Failover Server (`status1`)
After code changes sync from `status` to `/opt/monster-ops-standby`, rebuild the standby container so failover runs the same version:
```bash
cd /opt/monster-ops-standby
docker compose up -d --build monster-ops
```

---

## 2. WordPress Push Heartbeat Monitoring

Eliminates WAF/Imunify360 false positives by having WordPress sites push signed 1-minute heartbeats to `https://status.monster-it.co.uk/api/heartbeat`.

### Setup per WordPress Site
1. Install/update **Monster Grafana Bridge v1.6.1** (`monster-grafana-bridge.php`).
2. In the **Operations Portal**, edit or add the site under **Website Uptime & Origin Monitor**:
   * Set **Probe Method** to **💓 Push Heartbeat (WP Plugin)**.
   * Copy the **Heartbeat Endpoint URL** and **Heartbeat Secret** from the cyan box.
   * Click **Save Monitor**.
3. In **WP Admin → Settings → Grafana Bridge**:
   * Check **Enable Push Heartbeat**.
   * Paste the **Heartbeat Endpoint URL** and **Heartbeat Secret** and click **Save Configuration**.
   * Click **Send Test Heartbeat Now** and confirm `OK (HTTP 200)`.
4. Configure a 1-minute server-side cron job (20i Scheduled Tasks or cPanel Cron) so low-traffic sites still fire `wp-cron.php`:
   ```bash
   * * * * * /usr/bin/curl -fsS -m 15 "[https://CLIENT-DOMAIN.co.uk/wp-cron.php?doing_wp_cron](https://CLIENT-DOMAIN.co.uk/wp-cron.php?doing_wp_cron)" >/dev/null 2>&1
   ```

---

## 3. Changing the WHMCS Installation URL

1. **Integrations & API Keys:** Go to **⚙ Settings → Integrations & API Keys**, update **WHMCS `grafana_status.php` URL** and **WHMCS `ServerUpdateTracker` URL**, and save.
2. **WHMCS Ticket Hub:** Open **🎫 WHMCS Ticket Hub → ⚙ API Setup**, update the WHMCS API URL, and save.
3. **Static Admin Links:** Update the two `WHMCS Admin ↗` links in `/opt/monster-ops/index.html` and rebuild `monster-ops`.
4. **WordPress Plugins:** Update the **WHMCS Tracker URL** in **WP Admin → Settings → Grafana Bridge** on each connected site.

---

## 4. Step-by-Step Failover & Failback Testing Checklist

Use this procedure to verify failover end-to-end without permanently breaking production.

### Pre-Flight Checks
1. **Verify WireGuard & Sync on `status1`:**
   ```bash
   ping -c 2 10.250.0.1
   systemctl status monster-ops-sync.timer cf-failover.timer cloudflared --no-pager
   ```
   *Expected:* `0% packet loss`, both timers `active (waiting)`, and `cloudflared` `active (running)`.
2. **Verify `status1` Local Web Stack:**
   ```bash
   curl -sI [http://127.0.0.1:8050](http://127.0.0.1:8050) | head -n 5
   ```
   *Expected:* `HTTP/1.1 200 OK` from Uvicorn on `status1`.

### Test 1: Simulate Primary Outage (Safe Dry-Run)
1. **Temporarily block `status1` from reaching `status` on port 443** (run on `status`, so public users are unaffected while `status1`'s health check fails):
   ```bash
   sudo ufw insert 1 deny from 81.150.2.67 to any port 443 proto tcp
   ```
2. **Watch `cf-failover.log` on `status1` for 3–4 minutes:**
   ```bash
   tail -f /var/log/cf-failover.log
   ```
   *Expected:* After 3 consecutive failures (`3/3`), the log prints `Switching status.monster-it.co.uk from A (62.84.166.88) to CNAME (<TUNNEL_ID>.cfargotunnel.com)... Cloudflare update OK`.
3. **Verify Traffic Is Served by `status1`:**
   * Load `https://status.monster-it.co.uk` in a browser and confirm the portal loads cleanly.
   * Run `docker logs --tail 10 monster-ops` on `status1` to confirm live requests are hitting `status1`.

### Test 2: Verify Automatic Failback
1. **Remove the temporary UFW block on `status`:**
   ```bash
   sudo ufw delete deny from 81.150.2.67 to any port 443 proto tcp
   ```
2. **Watch `cf-failover.log` on `status1` for 1–2 minutes:**
   ```bash
   tail -f /var/log/cf-failover.log
   ```
   *Expected:* Log prints `Primary 62.84.166.88 recovered.` followed by `Switching status.monster-it.co.uk from CNAME (...) to A (62.84.166.88)... Cloudflare update OK`.
3. **Confirm Primary Is Active Again:**
   * Run `docker logs --tail 10 monster-ops` on `status` and reload `https://status.monster-it.co.uk` to verify requests are back on `status`.

---

## 5. Quick Troubleshooting Commands

* **Check WireGuard tunnel (`status1`):**
  ```bash
  systemctl status wg-ssh-forward.service wg-udp-client.service wg-quick@wg-failover --no-pager
  sudo wg show wg-failover
  ```
* **Check `rsync` mirror logs (`status1`):**
  ```bash
  tail -n 30 /var/log/monster-ops-sync.log
  ```
* **Test Push Heartbeat locally (`status`):**
  ```bash
  curl -i -X POST [http://127.0.0.1:8050/api/heartbeat](http://127.0.0.1:8050/api/heartbeat) -d '{}'
  ```
  *(Expected: `401 Unauthorized` with `{"detail":"Invalid heartbeat signature."}`)*

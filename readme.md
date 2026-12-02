# Unified IT Operations Portal

A self-hosted, single-pane-of-glass operations dashboard built with **FastAPI**, **Tailwind CSS**, and **SQLite** for Managed Service Providers (MSPs) and IT teams. Monitor Linux, Windows, and Plesk servers, manage WordPress fleets, launch remote sessions via RustDesk and MeshCentral, action WHMCS support tickets, manage 20i hosting packages, and assist staff with an embedded **Google Gemini AI** assistant.

---

## Features

### Infrastructure & Server Monitoring
* **Direct Server & Backup Monitoring:** Track CPU usage/cores, RAM (used/total), storage capacity, disk count, RAID status, disk health, and backup status across **Plesk Backup Manager (PMM)**, **Acronis Cyber Protect**, **Windows Server Backup**, and **ZeroByte**.
* **1-Click Push Agent Generator:** Built-in Bash (Linux/Plesk) and PowerShell (Windows) push agent scripts pre-filled with each server's ID and webhook token. Also supports direct Prometheus `node_exporter` / `windows_exporter` scraping.
* **Plesk Obsidian Integration:** Automatically detects Plesk version, hosted domain count, and core service health (Web, DB, Mail).

### Remote Access & RMM Launchers
* **RustDesk Pro Fleet Integration:** Securely reads your local RustDesk Server SQLite database (`db.sqlite3`) in **read-only** mode to display device groups, live online/offline status, and 1-click launchers (**Connect**, **File Transfer**, **View Camera**, **Terminal**, and **Web Client**).
* **MeshCentral Token SSO:** Mints short-lived AES-256-GCM login tokens using MeshCentral's `loginKey` for passwordless 1-click **Desktop** and **Shell** launches.

### WordPress & 20i Hosting Management
* **WordPress Fleet & SSL Monitoring:** Tracks HTTP status, response time, SSL certificate days remaining, WooCommerce status, Wordfence security issues, and pending Core/Plugin/Theme updates.
* **One-Click & Batch Updates:** Update selected plugins on a single site or batch-update all pending plugins across your entire fleet, with automatic changelog logging to WHMCS.
* **20i Reseller Integration:** Lists 20i hosting packages, provides 1-click links to My20i Service Overview, and supports 1-click import of 20i sites into the WordPress monitor.

### WHMCS Operations Hub
* **Business Health Dashboard:** Live counts for Open Tickets, Pending Orders, Active Clients, Unpaid Invoices, and Overdue Invoices.
* **Full Ticket Management:** View, filter, search, create, reply to, add private staff notes to, update properties (Department, Priority, Status) on, close, and delete WHMCS tickets directly inside the portal.
* **Server Update Tracker:** View, filter, add, and delete changelog entries synced with WHMCS.

### AI & Alerting
* **Embedded Google Gemini AI Assistant:** Slide-out staff chat drawer powered by `google-genai` (`gemini-2.5-flash` / `gemini-2.5-pro`) with per-user chat history and live read-only awareness of your server health, SSL expiries, and pending updates.
* **Outage & Threshold Alerts:** Automatic Discord / Microsoft Teams webhook notifications (with 1-hour per-incident cooldown) for offline servers/sites, disk usage $\ge 90\%$, failed backups, and SSL certificates expiring within 14 days.

### Security Architecture
* **Hardened Authentication:** PBKDF2-SHA256 password hashing (310,000 iterations), IP-based brute-force lockout, `HttpOnly` + `SameSite=Strict` session cookies, CSRF token verification on all state-changing requests, and built-in **TOTP 2FA** (QR code setup).
* **Server-Side Secrets:** All API keys (Gemini, 20i, MeshCentral, WHMCS) remain strictly on the backend and are never returned to the browser.
* **Hardened Docker Container:** Runs as a non-root user (`10001:10001`) with a `read_only: true` root filesystem, `no-new-privileges:true`, and `cap_drop: [ALL]`.

---

## Project Structure

```text
.
├── app.py                     # Core FastAPI app, auth, 2FA, polling scheduler, server/WP CRUD
├── integrations.py            # 20i API, MeshCentral token SSO, Google Gemini AI router
├── rustdesk_api.py            # Read-only RustDesk SQLite inventory & group parser
├── whmcs_api.py               # WHMCS API hub (tickets, notes, orders, clients, invoices)
├── index.html                 # Responsive dark-mode UI (Tailwind CSS, collapsible sidebar)
├── Dockerfile                 # Non-root Python 3.12-slim container build
├── docker-compose.example.yml # Template Docker Compose file
├── .env.example               # Template environment variables
└── .gitignore                 # Prevents committing local databases & secrets
```

---

## Prerequisites

* Docker & Docker Compose
* A reverse proxy with HTTPS (e.g. Nginx, Caddy, or Traefik) in front of port `8050`
* *(Optional)* Self-hosted RustDesk Server (`db.sqlite3`), MeshCentral, WHMCS, 20i Reseller account, and a Google AI Studio Gemini API key

---

## Quick Start

1. **Clone the repository:**
   ```bash
   git clone https://github.com/YOUR_USERNAME/YOUR_REPO_NAME.git
   cd YOUR_REPO_NAME
   ```

2. **Prepare your configuration files:**
   ```bash
   cp docker-compose.example.yml docker-compose.yml
   cp .env.example .env
   mkdir -p data
   sudo chown -R 10001:10001 data
   ```

3. **Review `docker-compose.yml`:**
   * If you are **not** running a local RustDesk server on the same host, comment out or remove the `/app/rustdesk.sqlite3` volume lines in `docker-compose.yml`.
   * If you **are** mounting a local RustDesk database, ensure user `10001` has read access:
     ```bash
     sudo chmod o+rx /var/lib/rustdesk-server
     sudo chmod o+r /var/lib/rustdesk-server/db.sqlite3*
     ```

4. **Build and launch:**
   ```bash
   sudo docker compose up -d --build
   ```

5. **Log in and secure your account:**
   * Open the portal via your reverse proxy (or `http://127.0.0.1:8050`).
   * Sign in with the initial bootstrap account configured in `app.py` (change the password immediately under **Users & 2FA** and enable TOTP 2FA).

---

## Configuration Guide

All integrations are configured securely through the web UI and stored in `/app/data/ops.db`:

1. **Global Settings (`⚙ Settings`):**
   * **Google Gemini AI:** Paste your API key from [Google AI Studio](https://aistudio.google.com/apikey) and choose `gemini-2.5-flash` or `gemini-2.5-pro`.
   * **20i Reseller API:** Paste your **General API Key** (from My20i → Reseller Manage → API).
   * **MeshCentral SSO:** Add a 64-character hex `"loginKey"` to your MeshCentral `config.json` (`"settings"` block), restart MeshCentral, and paste the same key + username (`user//admin`) in Settings.
   * **RustDesk Web Client:** Optionally add your self-hosted RustDesk Web Client URL (e.g. `https://rustdesk.example.com/webclient2`).
   * **Outage Webhooks:** Paste a Discord or Microsoft Teams webhook URL for instant downtime, disk, SSL, and backup alerts.

2. **WHMCS Operations Hub (`🎫 WHMCS Ticket Hub` → `⚙ API Setup`):**
   * In WHMCS Admin, go to **Configuration → System Settings → Manage API Credentials**.
   * Create an API Role with permissions for:
     `GetTickets`, `GetTicket`, `AddTicketReply`, `AddTicketNote`, `UpdateTicket`, `DeleteTicket`, `OpenTicket`, `GetSupportDepartments`, `GetOrders`, `GetInvoices`, and `GetClients`.
   * Generate an API Credential, whitelist your portal server's IP in WHMCS **Security → API IP Access Restriction**, and save the Identifier, Secret, and your WHMCS Admin Username inside the hub.

3. **Adding Servers & Push Agents:**
   * Click **`+ Add Server`**, save the server details, then click **`📋 1-Click Agent`** on the server card to copy the pre-configured Linux Bash or Windows PowerShell cron/scheduled-task script.

---

## Reverse Proxy Example (Nginx)

```nginx
server {
    listen 443 ssl http2;
    server_name ops.example.com;

    location / {
        proxy_pass http://127.0.0.1:8050;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

---

## Contributing & License

Pull requests and issues are welcome. Please ensure no API keys, passwords, or `.sqlite3` database files are included in commits.

Released under the **MIT License**.
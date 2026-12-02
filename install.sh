#!/usr/bin/env bash
set -euo pipefail

# Monster IT Unified Server Installer & Disaster Recovery Restorer
# Supported OS: Ubuntu Server 22.04 LTS / 24.04 LTS (x86_64 & arm64)

OPS_DIR="/opt/monster-ops"
RUSTDESK_DIR="/var/lib/rustdesk-server"
WWW_HELP_DIR="/var/www/rustdesk-help"
CONTAINER_UID=10001
CONTAINER_GID=10001
DEFAULT_REPO="MonsterITServices/MSP-Dev-Ops"
DEFAULT_BRANCH="main"

if [[ "${EUID}" -ne 0 ]]; then
  echo "ERROR: Please run as root (sudo bash $0)"
  exit 1
fi

log()  { echo -e "\033[1;32m[Monster IT]\033[0m $*"; }
warn() { echo -e "\033[1;33m[Monster IT WARN]\033[0m $*"; }
err()  { echo -e "\033[1;31m[Monster IT ERROR]\033[0m $*" >&2; }

install_base_packages() {
  log "Updating apt and installing base packages..."
  export DEBIAN_FRONTEND=noninteractive
  apt-get update -y
  apt-get install -y --no-install-recommends \
    ca-certificates curl git gnupg lsb-release unzip tar ufw \
    nginx certbot python3-certbot-nginx python3 sqlite3
}

install_docker() {
  if command -v docker >/dev/null 2>&1 && docker compose version >/dev/null 2>&1; then
    log "Docker & Docker Compose plugin already installed."
    return
  fi
  log "Installing official Docker Engine & Compose plugin..."
  install -m 0755 -d /etc/apt/keyrings
  curl -fsSL https://download.docker.com/linux/ubuntu/gpg | gpg --dearmor --yes -o /etc/apt/keyrings/docker.gpg
  chmod a+r /etc/apt/keyrings/docker.gpg
  local codename
  codename="$(. /etc/os-release && echo "${VERSION_CODENAME}")"
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] https://download.docker.com/linux/ubuntu ${codename} stable" \
    > /etc/apt/sources.list.d/docker.list
  apt-get update -y
  apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
  systemctl enable --now docker
}

install_rustdesk_server() {
  mkdir -p "${RUSTDESK_DIR}"
  if command -v hbbs >/dev/null 2>&1 && command -v hbbr >/dev/null 2>&1; then
    log "RustDesk Server (hbbs/hbbr) already installed."
    return
  fi
  log "Installing RustDesk Server (hbbs/hbbr)..."
  local arch rd_arch tmp_dir
  arch="$(dpkg --print-architecture)"
  case "${arch}" in
    amd64) rd_arch="linux-amd64" ;;
    arm64) rd_arch="linux-arm64v8" ;;
    *) warn "Unsupported arch ${arch} for automatic RustDesk install; skipping binary download."; return ;;
  esac

  tmp_dir="$(mktemp -d)"
  local dl_url
  dl_url="$(curl -fsSL https://api.github.com/repos/rustdesk/rustdesk-server/releases/latest \
    | python3 -c "import sys,json; d=json.load(sys.stdin); print(next((a['browser_download_url'] for a in d.get('assets',[]) if '${rd_arch}' in a['name'] and a['name'].endswith('.zip')), ''))")"

  if [[ -n "${dl_url}" ]]; then
    curl -fsSL "${dl_url}" -o "${tmp_dir}/rustdesk-server.zip"
    unzip -qo "${tmp_dir}/rustdesk-server.zip" -d "${tmp_dir}"
    find "${tmp_dir}" -type f \( -name "hbbs" -o -name "hbbr" -o -name "rustdesk-utils" \) -exec install -m 0755 {} /usr/local/bin/ \;
    log "Installed hbbs/hbbr into /usr/local/bin/."
  else
    warn "Could not resolve latest RustDesk Server download URL. Install hbbs/hbbr manually if needed."
  fi
  rm -rf "${tmp_dir}"

  if [[ ! -f /etc/systemd/system/rustdesk-hbbr.service ]]; then
    cat > /etc/systemd/system/rustdesk-hbbr.service << 'UNIT'
[Unit]
Description=RustDesk Relay Server (hbbr)
After=network.target

[Service]
Type=simple
WorkingDirectory=/var/lib/rustdesk-server
ExecStart=/usr/local/bin/hbbr
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
UNIT
  fi

  if [[ ! -f /etc/systemd/system/rustdesk-hbbs.service ]]; then
    cat > /etc/systemd/system/rustdesk-hbbs.service << 'UNIT'
[Unit]
Description=RustDesk ID/Rendezvous Server (hbbs)
After=network.target rustdesk-hbbr.service

[Service]
Type=simple
WorkingDirectory=/var/lib/rustdesk-server
ExecStart=/usr/local/bin/hbbs -k _
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
UNIT
  fi
}

configure_firewall() {
  log "Configuring UFW firewall (SSH, HTTP/HTTPS, RustDesk)..."
  ufw allow 22/tcp >/dev/null || true
  ufw allow 80/tcp >/dev/null || true
  ufw allow 443/tcp >/dev/null || true
  ufw allow 21115:21119/tcp >/dev/null || true
  ufw allow 21116/udp >/dev/null || true
  ufw --force enable >/dev/null || true
}

install_host_backup_runner() {
  if [[ -f "${OPS_DIR}/monster-full-backup.sh" && ! -f /usr/local/bin/monster-full-backup.sh ]]; then
    install -m 0750 "${OPS_DIR}/monster-full-backup.sh" /usr/local/bin/monster-full-backup.sh
  elif [[ -f /usr/local/bin/monster-full-backup.sh ]]; then
    chmod 750 /usr/local/bin/monster-full-backup.sh
  fi
  if [[ ! -f /etc/systemd/system/monster-backup-runner.service ]]; then
    cat > /etc/systemd/system/monster-backup-runner.service << 'UNIT'
[Unit]
Description=Monster Ops Full Server Backup Runner

[Service]
Type=oneshot
ExecStart=/usr/local/bin/monster-full-backup.sh --process-queue
UNIT
  fi
  if [[ ! -f /etc/systemd/system/monster-backup-runner.path ]]; then
    cat > /etc/systemd/system/monster-backup-runner.path << 'UNIT'
[Unit]
Description=Watch for Monster Ops Full Server Backup Requests

[Path]
PathExistsGlob=/opt/monster-ops/data/backups/.requests/*.req
Unit=monster-backup-runner.service

[Install]
WantedBy=multi-user.target
UNIT
  fi
  systemctl daemon-reload
  systemctl enable --now monster-backup-runner.path || true
}

clone_from_github() {
  local repo="${1:-}"
  local branch="${2:-}"
  local gh_token="${3:-}"

  if [[ -z "${repo}" ]]; then
    read -r -p "GitHub repository (owner/repo) [${DEFAULT_REPO}]: " repo
    repo="${repo:-${DEFAULT_REPO}}"
  fi
  if [[ -z "${branch}" ]]; then
    read -r -p "Git branch [${DEFAULT_BRANCH}]: " branch
    branch="${branch:-${DEFAULT_BRANCH}}"
  fi
  if [[ -z "${gh_token}" ]]; then
    read -r -s -p "GitHub Personal Access Token (leave blank if repo is public): " gh_token
    echo ""
  fi

  local clone_url="https://github.com/${repo}.git"
  local clean_url="${clone_url}"
  if [[ -n "${gh_token}" ]]; then
    clone_url="https://x-access-token:${gh_token}@github.com/${repo}.git"
  fi

  local tmp_clone
  tmp_clone="$(mktemp -d)"
  log "Cloning ${repo} (branch: ${branch})..."
  if ! git clone --depth 1 --branch "${branch}" "${clone_url}" "${tmp_clone}"; then
    rm -rf "${tmp_clone}"
    err "GitHub clone failed. Check the repo name, branch, and Personal Access Token."
    exit 1
  fi

  # Strip PAT from remote URL so it is never stored in plaintext on disk
  git -C "${tmp_clone}" remote set-url origin "${clean_url}"

  mkdir -p "${OPS_DIR}"
  cp -a "${tmp_clone}/." "${OPS_DIR}/"
  rm -rf "${tmp_clone}"
  log "Codebase deployed into ${OPS_DIR}."
}

setup_clean_nginx() {
  read -r -p "Portal domain [status.monster-it.co.uk]: " PORTAL_DOMAIN
  PORTAL_DOMAIN="${PORTAL_DOMAIN:-status.monster-it.co.uk}"
  read -r -p "Support/Downloads domain [support.monster-it.co.uk]: " SUPPORT_DOMAIN
  SUPPORT_DOMAIN="${SUPPORT_DOMAIN:-support.monster-it.co.uk}"

  mkdir -p "${WWW_HELP_DIR}"
  cat > "/etc/nginx/sites-available/${PORTAL_DOMAIN}" << NGINX
server {
    listen 80;
    server_name ${PORTAL_DOMAIN};
    client_max_body_size 25M;

    location / {
        proxy_pass http://127.0.0.1:8050;
        proxy_http_version 1.1;
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto \$scheme;
        proxy_set_header Upgrade \$http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_read_timeout 120s;
    }
}
NGINX

  cat > "/etc/nginx/sites-available/${SUPPORT_DOMAIN}" << NGINX
server {
    listen 80;
    server_name ${SUPPORT_DOMAIN};

    location /help/ {
        alias ${WWW_HELP_DIR}/;
        autoindex off;
    }
}
NGINX

  ln -sf "/etc/nginx/sites-available/${PORTAL_DOMAIN}" "/etc/nginx/sites-enabled/${PORTAL_DOMAIN}"
  ln -sf "/etc/nginx/sites-available/${SUPPORT_DOMAIN}" "/etc/nginx/sites-enabled/${SUPPORT_DOMAIN}"
  rm -f /etc/nginx/sites-enabled/default
  nginx -t && systemctl reload nginx

  read -r -p "Run Certbot now to issue Let's Encrypt SSL certificates? [y/N]: " RUN_SSL
  if [[ "${RUN_SSL,,}" == "y" ]]; then
    read -r -p "Admin email for Let's Encrypt: " SSL_EMAIL
    certbot --nginx -d "${PORTAL_DOMAIN}" -d "${SUPPORT_DOMAIN}" --non-interactive --agree-tos -m "${SSL_EMAIL}" --redirect || warn "Certbot failed — ensure DNS A records point to this server and re-run certbot."
  fi
}

do_clean_install() {
  local repo="${1:-}"
  local branch="${2:-}"
  local gh_token="${GITHUB_TOKEN:-}"

  log "=== Starting Clean Ubuntu Server Install from GitHub ==="
  install_base_packages
  install_docker
  install_rustdesk_server
  configure_firewall
  clone_from_github "${repo}" "${branch}" "${gh_token}"

  mkdir -p "${OPS_DIR}/data/backups/.requests" "${OPS_DIR}/waha_sessions" "${WWW_HELP_DIR}"
  chown -R "${CONTAINER_UID}:${CONTAINER_GID}" "${OPS_DIR}/data"

  systemctl daemon-reload
  systemctl enable --now rustdesk-hbbr rustdesk-hbbs || true
  install_host_backup_runner
  setup_clean_nginx

  if [[ ! -f "${OPS_DIR}/.env" ]]; then
    local new_waha_key
    new_waha_key="$(python3 -c 'import secrets; print(secrets.token_hex(60))')"
    printf 'WAHA_API_KEY=%s\n' "${new_waha_key}" > "${OPS_DIR}/.env"
    chmod 600 "${OPS_DIR}/.env"
    log "Generated fresh WAHA_API_KEY in ${OPS_DIR}/.env: ${new_waha_key}"
  fi

  if [[ -f "${OPS_DIR}/docker-compose.yml" ]]; then
    log "Building and starting brand-new Monster Ops & WAHA stack..."
    (cd "${OPS_DIR}" && docker compose up -d --build)
    sleep 5
    docker ps --format "table {{.Names}}\t{{.Status}}\t{{.Ports}}"
    echo ""
    log "Initial admin login (fresh database):"
    docker logs monster-ops 2>&1 | grep -i "generated password" || echo "  Check 'docker logs monster-ops' if not shown above."
    if [[ -f "${RUSTDESK_DIR}/id_ed25519.pub" ]]; then
      echo -n "  New RustDesk Public Key: "
      cat "${RUSTDESK_DIR}/id_ed25519.pub"
      echo ""
    fi
  else
    warn "No docker-compose.yml found in cloned repository."
  fi

  log "=== Clean Installation Complete ==="
}

do_restore_backup() {
  local backup_file="${1:-}"
  if [[ -z "${backup_file}" ]]; then
    read -r -p "Full path to backup .tar.gz file: " backup_file
  fi
  if [[ ! -f "${backup_file}" ]]; then
    err "Backup archive not found: ${backup_file}"
    exit 1
  fi

  log "=== Starting Full Server Restore from ${backup_file} ==="
  install_base_packages
  install_docker
  install_rustdesk_server
  configure_firewall

  log "Stopping existing services before restoring data..."
  systemctl stop rustdesk-hbbs rustdesk-hbbr 2>/dev/null || true
  if [[ -f "${OPS_DIR}/docker-compose.yml" ]]; then
    (cd "${OPS_DIR}" && docker compose down 2>/dev/null) || true
  fi

  local stage
  stage="$(mktemp -d)"
  trap 'rm -rf "${stage}"' EXIT

  log "Extracting backup archive..."
  tar -xzpf "${backup_file}" -C "${stage}"

  if [[ -f "${stage}/manifest.json" ]]; then
    log "Archive manifest:"
    cat "${stage}/manifest.json"
    echo ""
  fi

  mkdir -p "${OPS_DIR}/data/backups/.requests" "${OPS_DIR}/waha_sessions"
  if [[ -d "${stage}/ops_app" ]]; then
    log "Restoring Monster Ops codebase into ${OPS_DIR}..."
    cp -a "${stage}/ops_app/." "${OPS_DIR}/"
  fi

  rm -f "${OPS_DIR}/data/ops.db-wal" "${OPS_DIR}/data/ops.db-shm"
  if [[ -d "${stage}/data" ]]; then
    log "Restoring Monster Ops database, media & assets..."
    cp -a "${stage}/data/." "${OPS_DIR}/data/"
  elif [[ -f "${stage}/ops.db" ]]; then
    log "Restoring ops.db from data-only backup..."
    cp -a "${stage}/ops.db" "${OPS_DIR}/data/ops.db"
    [[ -d "${stage}/lc_media" ]] && cp -a "${stage}/lc_media" "${OPS_DIR}/data/"
    [[ -d "${stage}/wa_media" ]] && cp -a "${stage}/wa_media" "${OPS_DIR}/data/"
    [[ -d "${stage}/assets" ]] && cp -a "${stage}/assets/." "${OPS_DIR}/data/"
  fi
  chown -R "${CONTAINER_UID}:${CONTAINER_GID}" "${OPS_DIR}/data"

  if [[ -d "${stage}/waha_sessions" ]]; then
    log "Restoring WAHA WhatsApp sessions..."
    rm -rf "${OPS_DIR}/waha_sessions"
    cp -a "${stage}/waha_sessions" "${OPS_DIR}/waha_sessions"
  fi

  mkdir -p "${RUSTDESK_DIR}"
  rm -f "${RUSTDESK_DIR}/db.sqlite3-wal" "${RUSTDESK_DIR}/db.sqlite3-shm"
  if [[ -d "${stage}/rustdesk" ]]; then
    log "Restoring RustDesk database & encryption keys..."
    cp -a "${stage}/rustdesk/." "${RUSTDESK_DIR}/"
  elif [[ -f "${stage}/rustdesk.sqlite3" ]]; then
    cp -a "${stage}/rustdesk.sqlite3" "${RUSTDESK_DIR}/db.sqlite3"
  fi

  if [[ -d "${stage}/www_help" ]]; then
    log "Restoring hosted downloads into ${WWW_HELP_DIR}..."
    mkdir -p "${WWW_HELP_DIR}"
    cp -a "${stage}/www_help/." "${WWW_HELP_DIR}/"
  fi

  if [[ -d "${stage}/letsencrypt" ]]; then
    log "Restoring Let's Encrypt SSL certificates..."
    mkdir -p /etc/letsencrypt
    cp -a "${stage}/letsencrypt/." /etc/letsencrypt/
  fi

  if [[ -d "${stage}/nginx" ]]; then
    log "Restoring Nginx configurations..."
    rm -f /etc/nginx/sites-enabled/default
    for sub in sites-available sites-enabled conf.d; do
      if [[ -d "${stage}/nginx/${sub}" ]]; then
        mkdir -p "/etc/nginx/${sub}"
        cp -a "${stage}/nginx/${sub}/." "/etc/nginx/${sub}/"
      fi
    done
    if nginx -t; then
      systemctl enable --now nginx
      systemctl reload nginx
      log "Nginx validated and reloaded cleanly."
    else
      warn "Nginx config test failed (likely missing SSL certs or IP change). Run 'nginx -t' to inspect."
    fi
  fi

  if [[ -d "${stage}/systemd" ]]; then
    log "Restoring systemd units..."
    cp -a "${stage}/systemd/." /etc/systemd/system/
  fi
  systemctl daemon-reload
  systemctl enable --now rustdesk-hbbr rustdesk-hbbs 2>/dev/null || true
  install_host_backup_runner

  if [[ -f "${OPS_DIR}/docker-compose.yml" ]]; then
    log "Building and starting Monster Ops & WAHA containers..."
    (cd "${OPS_DIR}" && docker compose up -d --build)
    sleep 4
    log "Running post-restore health checks..."
    docker ps --format "table {{.Names}}\t{{.Status}}\t{{.Ports}}"
    curl -sI http://127.0.0.1:8050/ | head -n 1 || warn "Portal did not respond on :8050 yet — check 'docker logs monster-ops'"
  else
    warn "No docker-compose.yml found in ${OPS_DIR}. If this was a DB-only archive, copy the codebase first."
  fi

  log "=== Full Server Restore Complete ==="
}

case "${1:-}" in
  --clean)
    do_clean_install "${2:-}" "${3:-}"
    ;;
  --restore)
    do_restore_backup "${2:-}"
    ;;
  *)
    echo "=============================================="
    echo "  Monster IT Server Installer & Restorer"
    echo "=============================================="
    echo "  1) Clean Ubuntu Server Install (Clone from GitHub)"
    echo "  2) Restore Entire Server from Backup (.tar.gz)"
    echo "  3) Exit"
    echo ""
    read -r -p "Select an option [1-3]: " CHOICE
    case "${CHOICE}" in
      1) do_clean_install ;;
      2) do_restore_backup "" ;;
      *) exit 0 ;;
    esac
    ;;
esac

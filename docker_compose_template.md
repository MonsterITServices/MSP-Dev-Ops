services:
  ops-portal:
    build: .
    container_name: ops-portal
    restart: unless-stopped
    ports:
      - "127.0.0.1:8050:8050"
    volumes:
      - ./data:/app/data
      # Optional: Mount your local RustDesk Server Pro/OSS SQLite DB read-only.
      # Remove or comment out these 3 lines if RustDesk is not installed on this host.
      - /var/lib/rustdesk-server/db.sqlite3:/app/rustdesk.sqlite3:ro
      - /var/lib/rustdesk-server/db.sqlite3-wal:/app/rustdesk.sqlite3-wal:ro
      - /var/lib/rustdesk-server/db.sqlite3-shm:/app/rustdesk.sqlite3-shm:ro
    environment:
      - TZ=Europe/London
    read_only: true
    tmpfs:
      - /tmp:size=64M,mode=1777
    security_opt:
      - no-new-privileges:true
    cap_drop:
      - ALL
    deploy:
      resources:
        limits:
          cpus: "1.0"
          memory: 512M
    logging:
      driver: "json-file"
      options:
        max-size: "10m"
        max-file: "3"
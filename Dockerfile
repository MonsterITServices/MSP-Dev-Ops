<<<<<<< HEAD
FROM python:3.12-slim AS css-builder

WORKDIR /build

RUN apt-get update && apt-get install -y --no-install-recommends curl ca-certificates && \
    ARCH=$(uname -m) && \
    case "$ARCH" in \
      x86_64) TW_ARCH="x64" ;; \
      aarch64) TW_ARCH="arm64" ;; \
      *) echo "Unsupported arch: $ARCH" && exit 1 ;; \
    esac && \
    curl -fsSL "https://github.com/tailwindlabs/tailwindcss/releases/download/v3.4.17/tailwindcss-linux-${TW_ARCH}" -o /usr/local/bin/tailwindcss && \
    chmod +x /usr/local/bin/tailwindcss && \
    rm -rf /var/lib/apt/lists/*

COPY tailwind.config.js tailwind.input.css index.html /build/
COPY static /build/static

RUN /usr/local/bin/tailwindcss -c /build/tailwind.config.js -i /build/tailwind.input.css -o /build/tailwind.css --minify

=======
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a
FROM python:3.12-slim

WORKDIR /app

RUN groupadd -g 10001 monsterops && \
    useradd -u 10001 -g monsterops -s /sbin/nologin -M monsterops && \
    pip install --no-cache-dir \
    fastapi==0.115.0 \
    "uvicorn[standard]==0.30.6" \
    "httpx>=0.28.1,<1.0.0" \
    apscheduler==3.10.4 \
    pydantic==2.9.2 \
    python-multipart==0.0.12 \
    pyotp==2.9.0 \
    google-genai==1.5.0 \
    cryptography==44.0.0

COPY --chown=monsterops:monsterops app.py /app/app.py
COPY --chown=monsterops:monsterops integrations.py /app/integrations.py
COPY --chown=monsterops:monsterops rustdesk_api.py /app/rustdesk_api.py
COPY --chown=monsterops:monsterops whmcs_api.py /app/whmcs_api.py
COPY --chown=monsterops:monsterops unifi_api.py /app/unifi_api.py
COPY --chown=monsterops:monsterops email_api.py /app/email_api.py
<<<<<<< HEAD
COPY --chown=monsterops:monsterops xcitium_api.py /app/xcitium_api.py
COPY --chown=monsterops:monsterops service_status_api.py /app/service_status_api.py
COPY --chown=monsterops:monsterops whatsapp_api.py /app/whatsapp_api.py
COPY --chown=monsterops:monsterops whatsapp_autoreply.py /app/whatsapp_autoreply.py
COPY --chown=monsterops:monsterops livechat_api.py /app/livechat_api.py
COPY --chown=monsterops:monsterops backup_api.py /app/backup_api.py
COPY --chown=monsterops:monsterops branding_api.py /app/branding_api.py
COPY --chown=monsterops:monsterops img /app/img
COPY --chown=monsterops:monsterops index.html /app/index.html
COPY --chown=monsterops:monsterops static /app/static
COPY --from=css-builder --chown=monsterops:monsterops /build/tailwind.css /app/static/css/tailwind.css
=======
COPY --chown=monsterops:monsterops index.html /app/index.html
COPY --chown=monsterops:monsterops static /app/static
>>>>>>> 1bbe10410d022c6716bfe06d5e7979f7844a718a

USER 10001:10001
EXPOSE 8050

CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8050", "--proxy-headers", "--forwarded-allow-ips=127.0.0.1"]

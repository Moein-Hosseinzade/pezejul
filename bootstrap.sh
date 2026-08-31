#!/usr/bin/env bash
# Pezejul Raiding Club - one-click server installer.
#
#   curl -fsSL https://raw.githubusercontent.com/Moein-Hosseinzade/pezejul/server/bootstrap.sh -o bootstrap.sh
#   chmod +x bootstrap.sh
#   sudo ./bootstrap.sh
#
# Installs system packages, fetches the code, sets up Python, creates the
# database, runs the app-level installer, and wires up systemd + nginx/HTTPS.
# Safe to re-run: each stage skips work that is already done.
set -euo pipefail

REPO_TARBALL_URL='https://codeload.github.com/Moein-Hosseinzade/pezejul/tar.gz/refs/heads/server'
CALLBACK_PATH='/auth/discord/callback'

log()  { printf '\n%s\n%s\n' "$1" "$(printf -- '-%.0s' $(seq 1 ${#1}))"; }
info() { printf '  [ok] %s\n' "$1"; }
warn() { printf '  [!!] %s\n' "$1" >&2; }
die()  { printf 'ERROR: %s\n' "$1" >&2; exit 1; }

ask() {
    # ask <var_name> <prompt> <default>
    local __var=$1 __prompt=$2 __default=${3:-} __reply
    if [ -n "$__default" ]; then
        read -rp "$__prompt [$__default]: " __reply
    else
        read -rp "$__prompt: " __reply
    fi
    printf -v "$__var" '%s' "${__reply:-$__default}"
}

ask_secret() {
    # ask_secret <var_name> <prompt>
    local __var=$1 __prompt=$2 __reply
    read -rsp "$__prompt: " __reply
    echo
    printf -v "$__var" '%s' "$__reply"
}

ask_yes_no() {
    # ask_yes_no <var_name> <prompt> <default: y|n>
    local __var=$1 __prompt=$2 __default=${3:-y} __hint='Y/n' __reply
    if [ "$__default" = n ]; then __hint='y/N'; fi
    read -rp "$__prompt [$__hint]: " __reply
    __reply=${__reply:-$__default}
    case "$__reply" in
        y|Y|yes|Yes) printf -v "$__var" '1' ;;
        *)           printf -v "$__var" '0' ;;
    esac
}

# ---------------------------------------------------------------------------
log 'Preflight'

[ "$(id -u)" -eq 0 ] || die 'Run as root:  sudo ./bootstrap.sh'

if [ -r /etc/os-release ]; then
    . /etc/os-release
else
    die 'Cannot read /etc/os-release - unsupported system.'
fi
case " ${ID:-} ${ID_LIKE:-} " in
    *debian*|*ubuntu*) : ;;
    *) die "This installer supports Debian/Ubuntu only (detected: ${PRETTY_NAME:-unknown})." ;;
esac
export DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=a
info "Detected ${PRETTY_NAME:-$ID}"

# ---------------------------------------------------------------------------
log 'System packages'

apt-get update -y
apt-get install -y python3 python3-venv python3-pip mariadb-server mariadb-client nginx curl ca-certificates
systemctl enable --now mariadb
info 'Python, MariaDB and nginx installed and running'

# ---------------------------------------------------------------------------
log 'Application code'

ask INSTALL_DIR 'Install directory' '/opt/pezejul'

if [ -f "$INSTALL_DIR/app.py" ]; then
    info "Code already present at $INSTALL_DIR - skipping download"
else
    mkdir -p "$INSTALL_DIR"
    tmp_tar=$(mktemp)
    curl -fsSL "$REPO_TARBALL_URL" -o "$tmp_tar"
    tar -xzf "$tmp_tar" -C "$INSTALL_DIR" --strip-components=1
    rm -f "$tmp_tar"
    info "Downloaded code to $INSTALL_DIR"
fi
cd "$INSTALL_DIR"

# ---------------------------------------------------------------------------
log 'Python environment'

if [ ! -x venv/bin/python ]; then
    python3 -m venv venv
    info 'Created venv'
fi
venv/bin/pip install --upgrade pip -q
venv/bin/pip install -q -r requirements.txt gunicorn
info 'Installed Python dependencies'

# ---------------------------------------------------------------------------
ALREADY_INSTALLED=0
if [ -f "$INSTALL_DIR/.installed" ]; then ALREADY_INSTALLED=1; fi

if [ "$ALREADY_INSTALLED" -eq 1 ]; then
    log 'App configuration'
    info 'Already configured (.installed present) - skipping database/admin/Discord setup'
    info 'Delete .installed to redo app-level configuration from scratch'
else
    log 'Database'
    ask DB_NAME 'Database name' 'pezejul'
    ask DB_USER 'Database username' 'pezejul'
    DB_PASS=$(openssl rand -hex 16 2>/dev/null || tr -dc 'A-Za-z0-9' </dev/urandom | head -c32)

    mariadb -e "CREATE DATABASE IF NOT EXISTS \`${DB_NAME}\` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;"
    mariadb -e "CREATE USER IF NOT EXISTS '${DB_USER}'@'localhost' IDENTIFIED BY '${DB_PASS}';"
    mariadb -e "ALTER USER '${DB_USER}'@'localhost' IDENTIFIED BY '${DB_PASS}';"
    mariadb -e "GRANT ALL PRIVILEGES ON \`${DB_NAME}\`.* TO '${DB_USER}'@'localhost'; FLUSH PRIVILEGES;"
    info "Database \`${DB_NAME}\` and user '${DB_USER}' ready"

    log 'Administrator account'
    ask ADMIN_USER 'Admin username' 'admin'
    while true; do
        ask_secret ADMIN_PASS 'Admin password'
        [ ${#ADMIN_PASS} -ge 6 ] || { warn 'Use at least 6 characters.'; continue; }
        ask_secret ADMIN_PASS_CONFIRM 'Confirm password'
        [ "$ADMIN_PASS" = "$ADMIN_PASS_CONFIRM" ] || { warn 'Passwords do not match.'; continue; }
        break
    done

    log 'Site address'
    printf 'The public address people will use - a domain or the server IP.\n'
    printf 'Include the port if the app is reached directly (e.g. http://203.0.113.9:5000).\n\n'
    while true; do
        ask BASE_URL 'Public URL' 'http://127.0.0.1:5000'
        BASE_URL=${BASE_URL%/}
        case "$BASE_URL" in
            http://*|https://*) break ;;
            *) warn 'Must start with http:// or https://' ;;
        esac
    done
    default_proxy=y
    if [[ "$BASE_URL" == http://* ]]; then default_proxy=n; fi
    ask_yes_no BEHIND_PROXY 'Put this behind nginx (recommended)?' "$default_proxy"

    log 'Discord application'
    printf 'From https://discord.com/developers/applications -> your app -> OAuth2\n\n'
    ask DISCORD_CLIENT_ID 'Client ID' ''
    ask_secret DISCORD_CLIENT_SECRET 'Client Secret'

    log 'Running app-level installer'
    INSTALL_NONINTERACTIVE=1 \
    INSTALL_DB_HOST=127.0.0.1 \
    INSTALL_DB_PORT=3306 \
    INSTALL_DB_USER="$DB_USER" \
    INSTALL_DB_PASSWORD="$DB_PASS" \
    INSTALL_DB_NAME="$DB_NAME" \
    INSTALL_ADMIN_USER="$ADMIN_USER" \
    INSTALL_ADMIN_PASSWORD="$ADMIN_PASS" \
    INSTALL_BASE_URL="$BASE_URL" \
    INSTALL_BEHIND_PROXY="$BEHIND_PROXY" \
    INSTALL_DISCORD_CLIENT_ID="$DISCORD_CLIENT_ID" \
    INSTALL_DISCORD_CLIENT_SECRET="$DISCORD_CLIENT_SECRET" \
        venv/bin/python install.py
fi

# ---------------------------------------------------------------------------
log 'systemd service'

APP_PORT=$(grep -E '^PORT=' "$INSTALL_DIR/.env" | tail -1 | cut -d= -f2) || true
APP_PORT=${APP_PORT:-5000}
APP_BASE_URL=$(grep -E '^BASE_URL=' "$INSTALL_DIR/.env" | tail -1 | cut -d= -f2-) || true
APP_TRUST_PROXY=$(grep -E '^TRUST_PROXY=' "$INSTALL_DIR/.env" | tail -1 | cut -d= -f2) || true

cat > /etc/systemd/system/pezejul.service <<EOF
[Unit]
Description=Pezejul Raiding Club
After=network.target mariadb.service

[Service]
User=www-data
WorkingDirectory=${INSTALL_DIR}
ExecStart=${INSTALL_DIR}/venv/bin/gunicorn -w 3 -b 127.0.0.1:${APP_PORT} app:app
Restart=always

[Install]
WantedBy=multi-user.target
EOF

chown -R www-data:www-data "$INSTALL_DIR"
systemctl daemon-reload
systemctl enable --now pezejul
sleep 1
if systemctl is-active --quiet pezejul; then
    info "pezejul.service is running on 127.0.0.1:${APP_PORT}"
else
    warn 'pezejul.service failed to start - recent log:'
    journalctl -u pezejul -n 30 --no-pager || true
    die 'Fix the error above, then:  systemctl restart pezejul'
fi

# ---------------------------------------------------------------------------
if [ "${APP_TRUST_PROXY:-0}" = '1' ]; then
    log 'nginx'

    DOMAIN=$(venv/bin/python -c "from urllib.parse import urlparse; print(urlparse('${APP_BASE_URL}').hostname or '')")
    [ -n "$DOMAIN" ] || die "Could not parse a hostname out of BASE_URL=${APP_BASE_URL}"

    cat > /etc/nginx/sites-available/pezejul.conf <<EOF
server {
    listen 80;
    server_name ${DOMAIN};

    location / {
        proxy_pass http://127.0.0.1:${APP_PORT};
        proxy_set_header Host              \$host;
        proxy_set_header X-Real-IP         \$remote_addr;
        proxy_set_header X-Forwarded-For   \$proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto \$scheme;
    }
}
EOF
    ln -sf /etc/nginx/sites-available/pezejul.conf /etc/nginx/sites-enabled/pezejul.conf

    if nginx -t; then
        systemctl reload nginx
        info "nginx reverse proxy configured for ${DOMAIN}"
    else
        die 'nginx config test failed - left the previous config running. Check `nginx -t` output above.'
    fi

    if command -v ufw >/dev/null && ufw status | grep -q '^Status: active'; then
        warn "ufw is active - if the site is unreachable, run:  ufw allow 'Nginx Full'"
    fi

    if [[ "$DOMAIN" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
        info "BASE_URL host ($DOMAIN) is an IP address - skipping HTTPS (certbot needs a real domain)"
    else
        ask_yes_no WANT_HTTPS "Issue a free HTTPS certificate for ${DOMAIN} now (requires DNS already pointing here)?" y
        if [ "$WANT_HTTPS" = 1 ]; then
            ask CERTBOT_EMAIL 'Email for renewal notices' ''
            apt-get install -y certbot python3-certbot-nginx
            if certbot --nginx -d "$DOMAIN" -m "$CERTBOT_EMAIL" --agree-tos --non-interactive --redirect; then
                info 'HTTPS enabled'
            else
                warn "certbot failed - the site still works over HTTP. Retry later with:"
                warn "  certbot --nginx -d ${DOMAIN} -m ${CERTBOT_EMAIL}"
            fi
        fi
    fi
fi

# ---------------------------------------------------------------------------
log 'Done'
printf 'Open:          %s\n' "$APP_BASE_URL"
printf 'Service:       systemctl status pezejul\n'
printf 'Logs:          journalctl -u pezejul -f\n'
printf 'Update later:  re-run this script from %s\n' "$INSTALL_DIR"

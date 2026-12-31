#!/usr/bin/env bash
set -Eeuo pipefail

# Host-side installer for the daily development server's browser-trusted HTTPS
# entry. This file is streamed over the governed Make entry; it is never run
# from the host's application repository.
#
# The script does not replace the unrelated server already serving host port
# 80. It uses that server's existing IP document root only for ACME HTTP-01,
# writes a dedicated IP-name virtual server for port 443, and verifies the
# resulting chain with the host's normal CA trust store.

readonly public_ip="1.95.85.92"
readonly upstream_url="http://127.0.0.1:18081"
readonly cert_name="daily-entry-1-95-85-92"
readonly cert_profile="shortlived"
readonly cert_webroot="/www/wwwroot/1.95.85.92"
readonly cert_live="/etc/letsencrypt/live/${cert_name}"
readonly nginx_binary="/www/server/nginx/sbin/nginx"
readonly nginx_config="/www/server/nginx/conf/nginx.conf"
readonly nginx_vhost_dir="/www/server/panel/vhost/nginx"
readonly nginx_vhost="${nginx_vhost_dir}/0.daily-entry-https.conf"
readonly nginx_port80_vhost="${nginx_vhost_dir}/${public_ip}.conf"
readonly https_access_log="/www/wwwlogs/daily-entry-https.log"
readonly https_error_log="/www/wwwlogs/daily-entry-https.error.log"
readonly logrotate_config="/etc/logrotate.d/daily-entry-https"
readonly renewal_hook="/etc/letsencrypt/renewal-hooks/deploy/reload-daily-entry-nginx"
readonly renewal_script="/usr/local/sbin/renew-daily-entry-https-certificate"
readonly renewal_service="daily-entry-https-certificate.service"
readonly renewal_timer="daily-entry-https-certificate.timer"
readonly backup_root="/opt/sce/backups/daily-entry-https"
readonly confirmation="INSTALL_DAILY_ENTRY_HTTPS"
readonly acme_rule_tag="daily-entry-acme-temp"

mode="${1:-}"
if [ "${mode}" != "plan" ] && [ "${mode}" != "apply" ]; then
  echo "usage: install_https.sh plan|apply" >&2
  exit 2
fi

log() {
  printf '[daily-entry-https] %s\n' "$*" >&2
}

require_command() {
  command -v "$1" >/dev/null 2>&1 || {
    echo "[daily-entry-https] required command is missing: $1" >&2
    exit 2
  }
}

certbot_version() {
  if command -v certbot >/dev/null 2>&1; then
    certbot --version 2>&1 | awk '{print $2}' | head -n 1
  fi
}

certbot_major() {
  local version="${1:-}"
  version="${version%%.*}"
  case "${version}" in
    ''|*[!0-9]*) printf '0' ;;
    *) printf '%s' "${version}" ;;
  esac
}

certificate_matches_ip() {
  [ -s "${cert_live}/fullchain.pem" ] &&
    [ -s "${cert_live}/privkey.pem" ] &&
    openssl x509 -in "${cert_live}/fullchain.pem" -noout -checkip "${public_ip}" >/dev/null 2>&1 &&
    openssl x509 -in "${cert_live}/fullchain.pem" -noout -checkend 86400 >/dev/null 2>&1
}

upstream_healthy() {
  curl --noproxy '*' --fail --silent --show-error --max-time 15 \
    "${upstream_url}/healthz" >/dev/null
}

cert_expiry() {
  if [ -s "${cert_live}/fullchain.pem" ]; then
    openssl x509 -in "${cert_live}/fullchain.pem" -noout -enddate 2>/dev/null |
      cut -d= -f2-
  fi
}

cert_subject() {
  if [ -s "${cert_live}/fullchain.pem" ]; then
    openssl x509 -in "${cert_live}/fullchain.pem" -noout -subject 2>/dev/null |
      sed 's/^subject= *//'
  fi
}

active_renewal_timer() {
  local timer
  for timer in \
    "${renewal_timer}" \
    "snap.certbot.renew.timer" \
    "certbot.timer"; do
    if systemctl list-unit-files "${timer}" --no-legend 2>/dev/null |
      awk '{print $1}' |
      grep -Fqx "${timer}"; then
      printf '%s' "${timer}"
      return 0
    fi
  done
}

port_443_listener() {
  ss -ltnpH '( sport = :443 )' 2>/dev/null || true
}

nginx_validate() {
  "${nginx_binary}" -c "${nginx_config}" -t
}

nginx_reload() {
  "${nginx_binary}" -c "${nginx_config}" -s reload
}

remove_temporary_acme_allow() {
  while iptables -w -C INPUT \
    -p tcp --dport 80 \
    -m conntrack --ctstate NEW \
    -m comment --comment "${acme_rule_tag}" \
    -j ACCEPT >/dev/null 2>&1; do
    iptables -w -D INPUT \
      -p tcp --dport 80 \
      -m conntrack --ctstate NEW \
      -m comment --comment "${acme_rule_tag}" \
      -j ACCEPT
  done
}

open_temporary_acme_allow() {
  remove_temporary_acme_allow
  iptables -w -I INPUT 1 \
    -p tcp --dport 80 \
    -m conntrack --ctstate NEW \
    -m comment --comment "${acme_rule_tag}" \
    -j ACCEPT
  temporary_acme_rule_open="yes"
}

close_temporary_acme_allow() {
  remove_temporary_acme_allow
  temporary_acme_rule_open="no"
}

emit_report() {
  local status="$1"
  local certificate_matches="$2"
  local verified="$3"
  local nginx_version_value="${4:-}"
  local certbot_version_value="${5:-}"
  local timer_value="${6:-}"
  local listener_value="${7:-}"
  local certificate_subject_value="${8:-}"
  local certificate_expiry_value="${9:-}"
  python3 - \
    "${status}" \
    "${public_ip}" \
    "https://${public_ip}" \
    "${upstream_url}" \
    "${cert_name}" \
    "${cert_profile}" \
    "${certificate_matches}" \
    "${verified}" \
    "${certificate_subject_value}" \
    "${certificate_expiry_value}" \
    "${nginx_version_value}" \
    "${certbot_version_value}" \
    "${timer_value}" \
    "${listener_value}" <<'PY'
import json
import sys

(
    status,
    public_ip,
    canonical_url,
    upstream,
    certificate_name,
    certificate_profile,
    certificate_matches,
    verified,
    certificate_subject,
    certificate_expires,
    nginx_version,
    certbot_version,
    renewal_timer,
    listener,
) = sys.argv[1:]

print(json.dumps({
    "status": status,
    "entry": {
        "canonical_url": canonical_url,
        "host": public_ip,
        "port": 443,
        "upstream": upstream,
    },
    "certificate": {
        "name": certificate_name,
        "profile": certificate_profile,
        "matches_ip": certificate_matches == "yes",
        "subject": certificate_subject,
        "expires": certificate_expires,
    },
    "nginx": {
        "version": nginx_version,
        "config": "/www/server/panel/vhost/nginx/0.daily-entry-https.conf",
        "listener_443": bool(listener.strip()),
    },
    "renewal": {
        "certbot_version": certbot_version,
        "timer": renewal_timer,
        "hook": "/etc/letsencrypt/renewal-hooks/deploy/reload-daily-entry-nginx",
    },
    "observability": {
        "access_log": "/www/wwwlogs/daily-entry-https.log",
        "error_log": "/www/wwwlogs/daily-entry-https.error.log",
        "logrotate": "/etc/logrotate.d/daily-entry-https",
    },
    "verified_https": verified == "yes",
}, ensure_ascii=False, sort_keys=True))
PY
}

require_command python3
require_command openssl
require_command curl
require_command iptables
require_command flock
require_command logrotate

temporary_acme_rule_open="no"
tmp_vhost=""
tmp_hook=""
tmp_service=""
tmp_timer=""
tmp_renewal_script=""
tmp_logrotate=""

cleanup_remote_artifacts() {
  rm -f "${tmp_vhost:-}" "${tmp_hook:-}" "${tmp_service:-}" \
    "${tmp_timer:-}" "${tmp_renewal_script:-}" "${tmp_logrotate:-}"
  if [ "${temporary_acme_rule_open}" = "yes" ]; then
    close_temporary_acme_allow
  fi
}
trap cleanup_remote_artifacts EXIT

nginx_version_value=""
if [ -x "${nginx_binary}" ]; then
  nginx_version_value="$("${nginx_binary}" -v 2>&1 | head -n 1)"
fi
certbot_version_value="$(certbot_version || true)"
timer_value="$(active_renewal_timer)"
listener_value="$(port_443_listener)"

if [ "${mode}" = "plan" ]; then
  certificate_state="no"
  if certificate_matches_ip; then
    certificate_state="yes"
  fi
  verified_state="no"
  if curl --noproxy '*' --fail --silent --show-error --max-time 15 \
    --connect-to "${public_ip}:443:127.0.0.1:443" \
    "https://${public_ip}/healthz" >/dev/null 2>&1; then
    verified_state="yes"
  fi
  emit_report \
    "PLAN" \
    "${certificate_state}" \
    "${verified_state}" \
    "${nginx_version_value}" \
    "${certbot_version_value}" \
    "${timer_value}" \
    "${listener_value}" \
    "$(cert_subject || true)" \
    "$(cert_expiry || true)"
  exit 0
fi

if [ "$(id -u)" -ne 0 ]; then
  echo "[daily-entry-https] apply requires root" >&2
  exit 2
fi
if [ "${DAILY_ENTRY_HTTPS_CONFIRM:-}" != "${confirmation}" ]; then
  echo "[daily-entry-https] exact confirmation is required: ${confirmation}" >&2
  exit 2
fi
[ -x "${nginx_binary}" ] || {
  echo "[daily-entry-https] nginx binary is missing: ${nginx_binary}" >&2
  exit 2
}
[ -d "${nginx_vhost_dir}" ] || {
  echo "[daily-entry-https] nginx vhost directory is missing: ${nginx_vhost_dir}" >&2
  exit 2
}
[ -f "${nginx_port80_vhost}" ] || {
  echo "[daily-entry-https] existing IP port-80 vhost is missing: ${nginx_port80_vhost}" >&2
  exit 2
}
grep -Fq "server_name ${public_ip};" "${nginx_port80_vhost}" || {
  echo "[daily-entry-https] existing IP port-80 vhost does not own ${public_ip}" >&2
  exit 2
}
grep -Fq "root ${cert_webroot};" "${nginx_port80_vhost}" || {
  echo "[daily-entry-https] existing port-80 webroot does not match the declared ACME path" >&2
  exit 2
}
upstream_healthy || {
  echo "[daily-entry-https] daily entry health check failed: ${upstream_url}/healthz" >&2
  exit 2
}

listener_owner_non_nginx="$(port_443_listener | grep -v nginx || true)"
if [ -n "${listener_owner_non_nginx}" ]; then
  echo "[daily-entry-https] port 443 is owned by a non-nginx process" >&2
  exit 2
fi
conflicting_vhost=""
while IFS= read -r candidate; do
  [ -n "${candidate}" ] || continue
  [ "${candidate}" = "${nginx_vhost}" ] && continue
  if grep -Eq "listen[[:space:]]+[^;]*443([[:space:]]|;).*ssl" "${candidate}" &&
    grep -Eq "server_name[[:space:]]+([^;]*[[:space:]])?${public_ip}([[:space:]]|;)" "${candidate}"; then
    conflicting_vhost="${candidate}"
    break
  fi
done < <(find "${nginx_vhost_dir}" -maxdepth 1 -type f -name '*.conf' -print 2>/dev/null)
if [ -n "${conflicting_vhost}" ]; then
  echo "[daily-entry-https] another vhost already owns ${public_ip} on port 443: ${conflicting_vhost}" >&2
  exit 2
fi

if [ "$(certbot_major "${certbot_version_value}")" -lt 5 ]; then
  log "installing Certbot 5.x from snap for short-lived IP certificates"
  if ! command -v snap >/dev/null 2>&1; then
    export DEBIAN_FRONTEND=noninteractive
    apt-get update
    apt-get install -y --no-install-recommends snapd
  fi
  if snap list core >/dev/null 2>&1; then
    snap refresh core >/dev/null 2>&1 || true
  else
    snap install core
  fi
  if snap list certbot >/dev/null 2>&1; then
    snap refresh certbot
  else
    snap install --classic certbot
  fi
  ln -sfn /snap/bin/certbot /usr/local/bin/certbot
  certbot_version_value="$(certbot_version)"
fi
[ "$(certbot_major "${certbot_version_value}")" -ge 5 ] || {
  echo "[daily-entry-https] Certbot 5.x is required, got ${certbot_version_value:-missing}" >&2
  exit 2
}

install -d -o www-data -g www-data -m 0755 \
  "${cert_webroot}/.well-known/acme-challenge"
close_temporary_acme_allow
if ! certificate_matches_ip; then
  log "issuing the short-lived public-IP certificate for ${public_ip}"
  open_temporary_acme_allow
  if ! certbot certonly \
      --non-interactive \
      --agree-tos \
      --register-unsafely-without-email \
      --preferred-profile "${cert_profile}" \
      --webroot \
      --webroot-path "${cert_webroot}" \
      --ip-address "${public_ip}" \
      --cert-name "${cert_name}"; then
    close_temporary_acme_allow
    exit 1
  fi
  close_temporary_acme_allow
fi
certificate_matches_ip || {
  echo "[daily-entry-https] issued certificate does not match ${public_ip} or expires too soon" >&2
  exit 2
}

install -d -m 0750 "${backup_root}"
backup_path=""
if [ -f "${nginx_vhost}" ]; then
  backup_path="${backup_root}/$(date -u +%Y%m%dT%H%M%SZ).conf"
  cp -a "${nginx_vhost}" "${backup_path}"
fi

tmp_vhost="$(mktemp "${nginx_vhost_dir}/.daily-entry-https.XXXXXX")"
cat >"${tmp_vhost}" <<EOF
# Managed by sce-backend-odoo deploy/daily-entry/install_https.sh.
# The existing server_name ${public_ip} block on port 80 remains untouched.
log_format daily_entry_https_tls escape=json
  '{"time":"\$time_iso8601","connection":"\$connection","connection_requests":"\$connection_requests","remote_addr":"\$remote_addr","host":"\$host","sni":"\$ssl_server_name","method":"\$request_method","uri":"\$uri","protocol":"\$server_protocol","status":\$status,"tls_version":"\$ssl_protocol","cipher":"\$ssl_cipher","session_reused":"\$ssl_session_reused","request_time":\$request_time,"upstream_addr":"\$upstream_addr","upstream_status":"\$upstream_status","user_agent":"\$http_user_agent"}';

map \$http_upgrade \$daily_entry_https_connection_upgrade {
  default upgrade;
  '' close;
}

server {
  listen 443 ssl;
  server_name ${public_ip};
  access_log ${https_access_log} daily_entry_https_tls;
  error_log ${https_error_log} info;

  ssl_certificate ${cert_live}/fullchain.pem;
  ssl_certificate_key ${cert_live}/privkey.pem;
  ssl_protocols TLSv1.2 TLSv1.3;
  ssl_session_tickets off;

  client_max_body_size 512m;
  proxy_http_version 1.1;
  proxy_read_timeout 1800s;
  proxy_send_timeout 1800s;
  proxy_connect_timeout 60s;
  proxy_redirect off;

  location / {
    proxy_pass ${upstream_url};
    proxy_set_header Host \$http_host;
    proxy_set_header X-Real-IP \$remote_addr;
    proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Host \$http_host;
    proxy_set_header X-Forwarded-Proto https;
    proxy_set_header X-Forwarded-Port 443;
    proxy_set_header Upgrade \$http_upgrade;
    proxy_set_header Connection \$daily_entry_https_connection_upgrade;
  }
}
EOF

install -m 0644 "${tmp_vhost}" "${nginx_vhost}"
if ! nginx_validate; then
  if [ -n "${backup_path}" ]; then
    cp -a "${backup_path}" "${nginx_vhost}"
  else
    rm -f "${nginx_vhost}"
  fi
  echo "[daily-entry-https] nginx rejected the candidate configuration; prior state restored" >&2
  exit 2
fi

tmp_logrotate="$(mktemp /etc/logrotate.d/.daily-entry-https.XXXXXX)"
cat >"${tmp_logrotate}" <<EOF
${https_access_log}
${https_error_log} {
    daily
    rotate 14
    compress
    delaycompress
    missingok
    notifempty
    create 0600 www www
    sharedscripts
    postrotate
        ${nginx_binary} -c ${nginx_config} -s reopen
    endscript
}
EOF
chmod 0644 "${tmp_logrotate}"
mv -f "${tmp_logrotate}" "${logrotate_config}"
if ! logrotate -d "${logrotate_config}" >/dev/null 2>&1; then
  echo "[daily-entry-https] logrotate rejected ${logrotate_config}" >&2
  exit 2
fi

install -d -m 0755 "$(dirname "${renewal_hook}")"
tmp_hook="$(mktemp "$(dirname "${renewal_hook}")/.reload-daily-entry.XXXXXX")"
cat >"${tmp_hook}" <<EOF
#!/bin/sh
set -eu
${nginx_binary} -c ${nginx_config} -t
${nginx_binary} -c ${nginx_config} -s reload
EOF
chmod 0755 "${tmp_hook}"
mv -f "${tmp_hook}" "${renewal_hook}"

tmp_renewal_script="$(mktemp /usr/local/sbin/.renew-daily-entry.XXXXXX)"
cat >"${tmp_renewal_script}" <<EOF
#!/usr/bin/env bash
set -Eeuo pipefail

readonly certificate="${cert_live}/fullchain.pem"
readonly rule_tag="${acme_rule_tag}"

exec 9>/run/daily-entry-https-certificate.lock
flock -n 9

if [ -s "\${certificate}" ] &&
  openssl x509 -in "\${certificate}" -noout -checkend 172800 >/dev/null 2>&1; then
  exit 0
fi

remove_rule() {
  while iptables -w -C INPUT \
    -p tcp --dport 80 \
    -m conntrack --ctstate NEW \
    -m comment --comment "\${rule_tag}" \
    -j ACCEPT >/dev/null 2>&1; do
    iptables -w -D INPUT \
      -p tcp --dport 80 \
      -m conntrack --ctstate NEW \
      -m comment --comment "\${rule_tag}" \
      -j ACCEPT
  done
}
cleanup() {
  remove_rule
}
trap cleanup EXIT

remove_rule
iptables -w -I INPUT 1 \
  -p tcp --dport 80 \
  -m conntrack --ctstate NEW \
  -m comment --comment "\${rule_tag}" \
  -j ACCEPT
/usr/local/bin/certbot renew --non-interactive --cert-name "${cert_name}"
EOF
chmod 0750 "${tmp_renewal_script}"
mv -f "${tmp_renewal_script}" "${renewal_script}"

tmp_service="$(mktemp /etc/systemd/system/.daily-entry-https-service.XXXXXX)"
cat >"${tmp_service}" <<EOF
[Unit]
Description=Renew the daily entry public-IP HTTPS certificate
Wants=network-online.target
After=network-online.target

[Service]
Type=oneshot
ExecStart=${renewal_script}
User=root
Group=root
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
# Snap-installed Certbot needs writable private state beneath /root/snap.
ProtectHome=read-only
ReadWritePaths=/etc/letsencrypt /root/snap /run /var/lib/snapd /var/log/letsencrypt /var/snap ${cert_webroot}
EOF
chmod 0644 "${tmp_service}"
mv -f "${tmp_service}" "/etc/systemd/system/${renewal_service}"

tmp_timer="$(mktemp /etc/systemd/system/.daily-entry-https-timer.XXXXXX)"
cat >"${tmp_timer}" <<EOF
[Unit]
Description=Renew the daily entry public-IP HTTPS certificate periodically

[Timer]
OnBootSec=10min
OnUnitActiveSec=6h
RandomizedDelaySec=30min
Persistent=true
Unit=${renewal_service}

[Install]
WantedBy=timers.target
EOF
chmod 0644 "${tmp_timer}"
mv -f "${tmp_timer}" "/etc/systemd/system/${renewal_timer}"

systemctl daemon-reload
for default_timer in snap.certbot.renew.timer certbot.timer; do
  if systemctl list-unit-files "${default_timer}" --no-legend 2>/dev/null |
    awk '{print $1}' |
    grep -Fqx "${default_timer}"; then
    systemctl disable --now "${default_timer}" >/dev/null
  fi
done
systemctl enable --now "${renewal_timer}"
timer_value="${renewal_timer}"

nginx_reload
listener_value="$(port_443_listener)"
for _attempt in $(seq 1 30); do
  [ -n "${listener_value}" ] && break
  sleep 1
  listener_value="$(port_443_listener)"
done
[ -n "${listener_value}" ] || {
  echo "[daily-entry-https] nginx did not open port 443" >&2
  exit 2
}

if command -v ufw >/dev/null 2>&1 && ufw status 2>/dev/null | grep -q '^Status: active$'; then
  ufw allow 443/tcp comment 'daily-entry HTTPS' >/dev/null
fi

tls_output="$(openssl s_client \
  -connect 127.0.0.1:443 \
  -servername "${public_ip}" \
  -verify_ip "${public_ip}" \
  -verify_return_error \
  -CApath /etc/ssl/certs </dev/null 2>&1)"
printf '%s\n' "${tls_output}" | grep -Fq 'Verify return code: 0 (ok)' || {
  echo "[daily-entry-https] system-trust TLS verification failed for ${public_ip}" >&2
  printf '%s\n' "${tls_output}" >&2
  exit 2
}
curl --noproxy '*' --fail --silent --show-error --max-time 30 \
  --connect-to "${public_ip}:443:127.0.0.1:443" \
  "https://${public_ip}/healthz" >/dev/null

log "HTTPS entry is active at https://${public_ip}"
emit_report \
  "PASS" \
  "yes" \
  "yes" \
  "${nginx_version_value}" \
  "$(certbot_version)" \
  "${timer_value}" \
  "${listener_value}" \
  "$(cert_subject || true)" \
  "$(cert_expiry || true)"

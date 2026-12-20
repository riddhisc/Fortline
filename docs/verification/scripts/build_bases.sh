#!/bin/bash
# Stand-in base images (Docker Hub is unreachable here). Same tags as the Dockerfiles use.
set -x
mk() { # name pkgs extra
  rm -rf /tmp/r_$1; cp -a /tmp/rootfs /tmp/r_$1
  mount --bind /proc /tmp/r_$1/proc 2>/dev/null
  cp /etc/resolv.conf /tmp/r_$1/etc/resolv.conf
  chroot /tmp/r_$1 /bin/bash -c "export DEBIAN_FRONTEND=noninteractive; apt-get update -qq && apt-get install -y -qq --no-install-recommends ca-certificates curl $2 && apt-get clean && rm -rf /var/lib/apt/lists/*; $3"
  umount /tmp/r_$1/proc 2>/dev/null
  tar -C /tmp/r_$1 -c . | docker import --change 'CMD ["/bin/bash"]' - $4
}
mk py "python3 python3-pip python3-venv" "rm -f /usr/lib/python3*/EXTERNALLY-MANAGED; ln -sf /usr/bin/python3 /usr/bin/python; ln -sf /usr/bin/pip3 /usr/bin/pip" python:3.12-slim
mk node "nodejs npm" "" node:20-alpine
mk nginx "nginx" "rm -f /etc/nginx/sites-enabled/default; sed -i 's#include /etc/nginx/sites-enabled/\*;##' /etc/nginx/nginx.conf; ln -sf /dev/stdout /var/log/nginx/access.log; ln -sf /dev/stderr /var/log/nginx/error.log" nginx:1.27-alpine
mk pg "postgresql-16 postgresql-client-16" "cat > /entrypoint.sh <<'X'
#!/bin/bash
export PATH=/usr/lib/postgresql/16/bin:\$PATH
D=/var/lib/postgresql/data
mkdir -p \$D; chown -R postgres:postgres /var/lib/postgresql
if [ ! -s \$D/PG_VERSION ]; then
  su postgres -c \"initdb -D \$D -A trust\" >/dev/null
  echo \"host all all all scram-sha-256\" >> \$D/pg_hba.conf
  su postgres -c \"pg_ctl -D \$D -o '-c listen_addresses=localhost' -w start\" >/dev/null
  su postgres -c \"psql -c \\\"create user \$POSTGRES_USER superuser password '\$POSTGRES_PASSWORD'\\\"\"
  su postgres -c \"createdb -O \$POSTGRES_USER \$POSTGRES_DB\"
  su postgres -c \"pg_ctl -D \$D -m fast -w stop\" >/dev/null
fi
exec su postgres -c \"postgres -D \$D -c listen_addresses=*\"
X
chmod +x /entrypoint.sh" postgres:16-alpine
docker images | cat
echo BASES_DONE

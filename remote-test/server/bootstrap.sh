#!/bin/bash
# EC2 user-data for the remote-test server (Ubuntu 24.04). __JOB__, __IDLE_STOP__ and __PUBKEY__ are filled in by infra.py.
set -eux
export DEBIAN_FRONTEND=noninteractive
echo iptables-persistent iptables-persistent/autosave_v4 boolean true | debconf-set-selections
mkdir -p /opt/remote-test /srv/jobs /var/lib/remote-test
echo '__JOB__' | base64 -d > /opt/remote-test/job.sh
echo '__IDLE_STOP__' | base64 -d > /opt/remote-test/idle-stop.sh
echo '__SAMPLE__' | base64 -d > /opt/remote-test/sample.sh
chmod 755 /opt/remote-test/*.sh
touch /var/lib/remote-test/last-activity
cat > /etc/systemd/system/remote-test-idle.service <<'U'
[Unit]
Description=remote-test idle stop
[Service]
Type=oneshot
ExecStart=/opt/remote-test/idle-stop.sh

U
cat > /etc/systemd/system/remote-test-idle.timer <<'U'
[Unit]
Description=remote-test idle stop every 2 minutes
[Timer]
OnBootSec=5min
OnUnitActiveSec=2min
[Install]
WantedBy=timers.target
U
cat > /etc/systemd/system/remote-test-clean.service <<'U'
[Unit]
Description=remote-test: remove job folders left by a stop
[Service]
Type=oneshot
ExecStart=/bin/sh -c 'rm -rf /srv/jobs/* /srv/cache/homes/*'
[Install]
WantedBy=multi-user.target
U
cat > /etc/systemd/system/remote-test-sample.service <<'U'
[Unit]
Description=remote-test: memory and CPU sample
[Service]
ExecStart=/opt/remote-test/sample.sh
Nice=10
[Install]
WantedBy=multi-user.target
U
systemctl daemon-reload
systemctl enable --now remote-test-sample.service
systemctl enable remote-test-clean.service
systemctl enable --now remote-test-idle.timer
id runner || useradd -m -s /bin/bash runner
chown runner:runner /srv/jobs /var/lib/remote-test; chmod 755 /srv/jobs
chown runner:runner /var/lib/remote-test/last-activity
# /tmp lives in RAM: the disk's fsync (about 4 ms) made tests time out. Job folders stay on disk: Bun 1.3.6 compiles a zero-filled program on tmpfs.
grep -q remote-test-tmp /etc/fstab || echo 'remote-test-tmp /tmp tmpfs size=10G,mode=1777,nosuid,nodev 0 0' >> /etc/fstab
systemctl daemon-reload; mount /tmp
install -d -m 755 /etc/ssh/authorized_keys
echo '__PUBKEY__' > /etc/ssh/authorized_keys/runner; chmod 644 /etc/ssh/authorized_keys/runner
printf 'PasswordAuthentication no\nPermitRootLogin no\nAllowUsers runner\nAuthorizedKeysFile /etc/ssh/authorized_keys/%%u\nAllowAgentForwarding no\nAllowTcpForwarding no\nX11Forwarding no\nClientAliveInterval 60\n' > /etc/ssh/sshd_config.d/remote-test.conf
install -d -m 755 -o runner -g runner /srv/cache
# Base's shadow harness denies network with `unshare -rn`; Ubuntu 24.04 blocks user namespaces by default.
echo 'kernel.apparmor_restrict_unprivileged_userns=0' > /etc/sysctl.d/60-remote-test-userns.conf
sysctl -p /etc/sysctl.d/60-remote-test-userns.conf || true
# Jobs must not reach the instance metadata service (role credentials).
iptables -C OUTPUT -d 169.254.169.254 -m owner --uid-owner runner -j REJECT 2>/dev/null || iptables -A OUTPUT -d 169.254.169.254 -m owner --uid-owner runner -j REJECT

systemctl restart ssh || true
apt-get update
apt-get install -y git curl unzip zip jq build-essential python3 python3-venv python3-pip \
  openjdk-11-jdk-headless openjdk-17-jdk-headless maven ca-certificates iptables-persistent bubblewrap socat
netfilter-persistent save
update-alternatives --set java /usr/lib/jvm/java-11-openjdk-amd64/bin/java || true
curl -fsSL https://deb.nodesource.com/setup_22.x | bash -
apt-get install -y nodejs
sudo -u runner -H bash -c 'curl -fsSL https://bun.sh/install | bash'
npx -y playwright@latest install-deps chromium || true
echo done > /var/lib/remote-test/bootstrap-done

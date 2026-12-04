#!/bin/bash
set -e
cd "$(dirname "$0")"
install -m755 ../predator-control/predator-helper /usr/local/libexec/predator-helper
install -m644 cpu-power-limit.service /etc/systemd/system/cpu-power-limit.service
rm -f /usr/local/bin/cpu-power-limit.sh
systemctl daemon-reload
systemctl enable cpu-power-limit.service
systemctl restart cpu-power-limit.service
install -m644 predator-ac.service /etc/systemd/system/predator-ac.service
install -m644 99-predator-ac.rules /etc/udev/rules.d/99-predator-ac.rules
systemctl daemon-reload
udevadm control --reload-rules

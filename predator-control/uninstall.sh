#!/usr/bin/env bash
set -euo pipefail
[ "$(id -u)" -eq 0 ] || { echo "Rode com sudo"; exit 1; }
systemctl disable --now predator-control-restore.service 2>/dev/null || true
for n in 1 2; do  # devolve os fans ao modo automático
  for d in /sys/class/hwmon/hwmon*; do [ "$(cat $d/name)" = acer ] && echo 2 > $d/pwm${n}_enable || true; done
done
rm -rf /run/fan-curve   # modos das ventoinhas escolhidos no app
rm -f /usr/local/libexec/predator-helper /usr/local/bin/predator-control \
  /usr/share/polkit-1/actions/local.predator-control.policy \
  /etc/systemd/system/predator-control-restore.service \
  /usr/share/applications/predator-control.desktop /usr/share/icons/hicolor/scalable/apps/predator-control.svg /etc/modules-load.d/acpi_call.conf \
  /etc/predator-control.json
systemctl daemon-reload
echo "Removido. (acpi-call-dkms continua instalado: sudo apt remove acpi-call-dkms)"

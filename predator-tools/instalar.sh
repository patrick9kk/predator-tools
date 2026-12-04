#!/bin/bash
set -e
cd "$(dirname "$0")"
# copia um .desktop trocando @HOME@ pela pasta do usuário
desktop() { mkdir -p "$(dirname "$2")"; sed "s#@HOME@#$HOME#g" "$1" > "$2"; chmod 644 "$2"; }

# GPU toggle (usuário)
install -Dm755 alternar-gpu.sh ~/.local/bin/alternar-gpu.sh
desktop alternar-gpu.desktop ~/.local/share/applications/alternar-gpu.desktop
command -v zenity >/dev/null || sudo apt install -y zenity
python3 -c 'import dbus' 2>/dev/null || sudo apt install -y python3-dbus
# Curva de ventoinha (sistema)
sudo install -m755 fan-curve.py /usr/local/bin/fan-curve
sudo rm -f /usr/local/bin/fan-curve.sh
sudo install -m644 fan-curve.service /etc/systemd/system/fan-curve.service
sudo systemctl daemon-reload
sudo install -Dm755 ../predator-control/predator-helper /usr/local/libexec/predator-helper   # helper novo antes da curva (modos do app)
sudo systemctl enable fan-curve.service
sudo systemctl restart fan-curve.service
sleep 6
H=$(dirname "$(grep -l '^acer$' /sys/class/hwmon/hwmon*/name)")
echo "=== Verificação ==="
systemctl is-active fan-curve.service
echo "modo: $(cat $H/pwm1_enable) (1=curva ativa)  pwm: $(cat $H/pwm1)/255  ventoinhas: $(cat $H/fan1_input)/$(cat $H/fan2_input) RPM"
# Ícone de temperatura na barra (usuário, inicia com a sessão)
install -Dm755 temp-tray.py ~/.local/bin/temp-tray
install -Dm644 -t ~/.local/share/icons/hicolor/scalable/apps icons/temp-tray-*-symbolic.svg
desktop temp-tray.desktop ~/.config/autostart/temp-tray.desktop
# Ícone da placa de vídeo na barra (usuário, inicia com a sessão)
install -Dm755 gpu-tray.py ~/.local/bin/gpu-tray
install -Dm644 -t ~/.local/share/icons/hicolor/scalable/status icons/gpu-tray-*-symbolic.svg
desktop gpu-tray.desktop ~/.config/autostart/gpu-tray.desktop
gtk-update-icon-cache -q -f -t ~/.local/share/icons/hicolor 2>/dev/null || true
sudo bash instalar-power-limit.sh   # limite de potência da CPU (usa ../predator-control/predator-helper)

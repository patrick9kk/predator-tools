#!/usr/bin/env bash
# Instala o Predator Control (rode com: sudo ./install.sh)
set -euo pipefail
[ "$(id -u)" -eq 0 ] || { echo "Rode com sudo: sudo ./install.sh"; exit 1; }
cd "$(dirname "$0")"

echo "==> Instalando acpi-call-dkms (acesso ao WMI do teclado RGB)"
apt-get install -y acpi-call-dkms
modprobe acpi_call
echo acpi_call > /etc/modules-load.d/acpi_call.conf

echo "==> Copiando arquivos"
install -Dm755 predator-helper /usr/local/libexec/predator-helper
install -Dm755 predator-control.py /usr/local/bin/predator-control
install -Dm644 predator-control.svg /usr/share/icons/hicolor/scalable/apps/predator-control.svg
gtk-update-icon-cache -f -t /usr/share/icons/hicolor || true

echo "==> Regra polkit (usuário logado pode aplicar sem senha)"
cat > /usr/share/polkit-1/actions/local.predator-control.policy <<'EOF'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE policyconfig PUBLIC "-//freedesktop//DTD PolicyKit Policy Configuration 1.0//EN"
 "http://www.freedesktop.org/standards/PolicyKit/1/policyconfig.dtd">
<policyconfig>
  <action id="local.predator-control.helper">
    <description>Controlar RGB do teclado e fans do Predator</description>
    <message>Autenticação necessária para controlar o hardware do Predator</message>
    <defaults>
      <allow_any>auth_admin</allow_any>
      <allow_inactive>auth_admin</allow_inactive>
      <allow_active>yes</allow_active>
    </defaults>
    <annotate key="org.freedesktop.policykit.exec.path">/usr/local/libexec/predator-helper</annotate>
  </action>
</policyconfig>
EOF

echo "==> Serviço para restaurar as configurações no boot"
cat > /etc/systemd/system/predator-control-restore.service <<'EOF'
[Unit]
Description=Restaurar RGB do teclado e fans do Predator
After=multi-user.target systemd-modules-load.service

[Service]
Type=oneshot
ExecStart=/usr/local/libexec/predator-helper restore

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable predator-control-restore.service

echo "==> Atalho no menu de aplicativos"
cat > /usr/share/applications/predator-control.desktop <<'EOF'
[Desktop Entry]
Name=Predator Control
Comment=RGB do teclado e controle de fans
Exec=/usr/local/bin/predator-control
Icon=predator-control
Terminal=false
Type=Application
Categories=Settings;HardwareSettings;
EOF
# remove o atalho local do usuário (aponta para a pasta de desenvolvimento)
rm -f /home/*/.local/share/applications/predator-control.desktop

echo
echo "Pronto! Abra 'Predator Control' no menu ou rode: predator-control"
echo "Teste rápido do teclado: pkexec /usr/local/libexec/predator-helper kb-static 100 ff0000 00ff00 0000ff ffffff"

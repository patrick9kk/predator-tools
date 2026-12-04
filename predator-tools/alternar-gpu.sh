#!/bin/bash
# Liga/desliga a placa NVIDIA (system76-power). Precisa reiniciar para aplicar.
# Independente do perfil de desempenho (escolhido à parte no menu da bandeja).
atual=$(system76-power graphics)
nome() { case $1 in integrated) echo "integrado (só Intel)";; hybrid) echo "híbrido";; nvidia) echo "dedicado (só NVIDIA)";; compute) echo "computação";; *) echo "$1";; esac; }
if [ "$atual" = "integrated" ]; then novo=hybrid; msg="LIGAR a NVIDIA"
else novo=integrated; msg="DESLIGAR a NVIDIA"; fi
zenity --question --title="Placa de vídeo" --width=380 \
  --text="Modo atual: <b>$(nome $atual)</b>\n\nDeseja $msg?\nO perfil de desempenho não muda.\n\nSerá necessário reiniciar." || exit 0
if pkexec system76-power graphics "$novo"; then
  zenity --question --title="Placa de vídeo" --text="Modo alterado para <b>$(nome $novo)</b>.\nA placa muda após reiniciar.\nReiniciar agora?" \
    --ok-label="Reiniciar" --cancel-label="Depois" && systemctl reboot
else
  zenity --error --text="Falha ao trocar o modo da GPU."
fi

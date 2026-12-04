#!/bin/bash
# Diagnóstico do LED do teclado (Acer Predator PHN16-72). Rode: sudo bash diag-teclado.sh
[ "$(id -u)" -eq 0 ] || { echo "Rode com sudo"; exit 1; }
modprobe acpi_call
M='\_SB.PC00.WMID.WMBH'
call() { echo "$M 0 $1 $2" > /proc/acpi/call; printf '  metodo %-3s %-36s -> %s\n' "$1" "$2" "$(tr -d '\0' < /proc/acpi/call)"; }

echo "== Leituras (estado atual) =="
call 21 b01000000
call 21 b00000000
call 7  b0100000000000000
call 7  b0f00000000000000

echo "== Efeito estático, brilho 100 (método 20) =="
call 20 b00006400000000000000010000000000
echo "== Cores das 4 zonas em branco (método 6) =="
for z in 01 02 04 08; do call 6 b${z}ffffff00000000; done
sleep 1
echo "== Leituras depois =="
call 21 b01000000
call 7  b0f00000000000000
echo
echo "Kernel: $(uname -r)   perfil: $(cat /sys/firmware/acpi/platform_profile)"

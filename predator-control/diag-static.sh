#!/bin/bash
modprobe acpi_call
M='\_SB.PC00.WMID.WMBH'
c() { echo "$M 0 $1 $2" > /proc/acpi/call; echo "$1 $2 -> $(tr -d '\0' < /proc/acpi/call)"; }
arm() { c 5 b0000000000000000; c 2 b08000000000f0000; }
echo "1 verde: armar + cor 4 bytes + config facer"
arm; for m in 01 02 04 08; do c 6 b${m}00ff00; done; c 20 b00006400000000000000010000000000; sleep 8
echo "2 azul: armar + config linuwu (b8=3) + cores 8 bytes"
arm; c 20 b00006400000000000003010000000000; for m in 01 02 04 08; do c 6 b${m}0000ff00000000; done; sleep 8
echo "3 magenta: armar + config b3=8 b8=3 + cores"
arm; c 20 b00006408000000000003010000000000; for m in 01 02 04 08; do c 6 b${m}ff00ff00000000; done; sleep 8
c 21 b01000000

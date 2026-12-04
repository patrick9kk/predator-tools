#!/bin/bash
# Curva de ventoinha por temperatura - Acer Predator PHN16-72
# Sobe rápido quando esquenta, desce devagar quando esfria. Ao parar, devolve o controle ao firmware.
H=$(dirname "$(grep -l '^acer$' /sys/class/hwmon/hwmon*/name)")
C=$(dirname "$(grep -l '^coretemp$' /sys/class/hwmon/hwmon*/name)")

# Curva: temperatura (°C) -> velocidade (%)
curve() {
  local t=$1
  if   (( t < 50 )); then echo 30
  elif (( t < 60 )); then echo $(( 30 + (t-50)*2 ))      # 30 -> 50%
  elif (( t < 70 )); then echo $(( 50 + (t-60)*5/2 ))    # 50 -> 75%
  elif (( t < 80 )); then echo $(( 75 + (t-70)*5/2 ))    # 75 -> 100%
  else echo 100; fi
}

restore() { echo 2 > "$H/pwm1_enable"; echo 2 > "$H/pwm2_enable"; }
trap 'restore; exit 0' TERM INT
trap restore EXIT

cur=100
while true; do
  t=0
  for f in "$C/temp1_input" "$H"/temp*_input; do
    v=$(( $(cat "$f" 2>/dev/null || echo 0) / 1000 )); (( v > t )) && t=$v
  done
  if (( t <= 0 )); then target=100; else target=$(curve "$t"); fi   # falha de leitura = 100%
  if (( target > cur )); then cur=$target; elif (( target < cur )); then cur=$(( cur - 2 )); fi
  pwm=$(( cur * 255 / 100 ))
  for n in 1 2; do
    [ "$(cat "$H/pwm${n}_enable")" = 1 ] || echo 1 > "$H/pwm${n}_enable"   # reaplica após suspensão
    echo $pwm > "$H/pwm$n"
  done
  sleep 2
done

#!/bin/bash
# Curva de ventoinha por temperatura - Acer Predator PHN16-72
# Suave e progressiva:
#   · a temperatura é suavizada (média móvel), então picos de 1 s não mexem na ventoinha;
#   · a curva é contínua (smoothstep): começa e termina devagar, sem degraus;
#   · a velocidade muda aos poucos: sobe até 2%/s e desce 0,8%/s;
#   · emergência: a partir de 90 °C vai direto a 100%.
# Ao parar, devolve o controle ao firmware.
H=$(dirname "$(grep -l '^acer$' /sys/class/hwmon/hwmon*/name)")
C=$(dirname "$(grep -l '^coretemp$' /sys/class/hwmon/hwmon*/name)")

T_LOW=450        # décimos de °C: abaixo disto, velocidade mínima
T_HIGH=850       # décimos de °C: a partir disto, 100%
T_EMERG=900      # décimos de °C: pula direto para 100%
P_MIN=250        # décimos de %: velocidade mínima (25%)
UP=20            # décimos de % por segundo ao subir   (2%/s)
DOWN=8           # décimos de % por segundo ao descer  (0,8%/s)

# Curva: temperatura (décimos de °C) -> velocidade (décimos de %), smoothstep entre T_LOW e T_HIGH
curve() {
  local t=$1 x
  (( t <= T_LOW )) && { echo $P_MIN; return; }
  (( t >= T_HIGH )) && { echo 1000; return; }
  x=$(( (t - T_LOW) * 1000 / (T_HIGH - T_LOW) ))             # 0..1000
  echo $(( P_MIN + (1000 - P_MIN) * (x * x * (3000 - 2 * x) / 1000000) / 1000 ))
}

restore() { echo 2 > "$H/pwm1_enable"; echo 2 > "$H/pwm2_enable"; }
trap 'restore; exit 0' TERM INT
trap restore EXIT

cur=1000         # começa em 100% e desce suave até o ponto certo
ts=-1            # temperatura suavizada (décimos de °C)
last=-1
while true; do
  t=0
  for f in "$C/temp1_input" "$H"/temp*_input; do
    v=$(( $(cat "$f" 2>/dev/null || echo 0) / 100 )); (( v > t )) && t=$v    # décimos de °C
  done
  if (( t <= 0 )); then
    target=1000                                               # falha de leitura = 100%
  else
    (( ts < 0 )) && ts=$t
    ts=$(( ts + (t - ts) * 3 / 10 ))                          # média móvel: ~3 s para acompanhar
    target=$(curve "$ts")
    (( t >= T_EMERG )) && { target=1000; cur=1000; }          # emergência: sem rampa
  fi
  if (( target > cur )); then
    cur=$(( cur + UP > target ? target : cur + UP ))
  elif (( target < cur )); then
    cur=$(( cur - DOWN < target ? target : cur - DOWN ))
  fi
  pwm=$(( cur * 255 / 1000 ))
  for n in 1 2; do
    [ "$(cat "$H/pwm${n}_enable")" = 1 ] || { echo 1 > "$H/pwm${n}_enable"; last=-1; }   # reaplica após suspensão
  done
  if (( pwm != last )); then
    for n in 1 2; do echo $pwm > "$H/pwm$n"; done
    last=$pwm
  fi
  sleep 1
done

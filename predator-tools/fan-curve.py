#!/usr/bin/env python3
"""Curva de ventoinha suave e progressiva - Acer Predator PHN16-72 (roda como root, via systemd).

Cada ventoinha tem a sua curva (pontos temperatura °C -> velocidade %, interpolação linear):
  fan1 (CPU) olha max(CPU, GPU - 5) · fan2 (GPU) olha max(GPU, CPU - 10)
Suavidade:
  · temperatura filtrada (média móvel, alfa 0,2 por segundo): rajadas de turbo de 1-2 s não mexem na ventoinha;
  · sobe até 3%/s; só começa a descer 12 s depois da última subida, e desce 1%/s;
  · histerese de 3 °C na descida e banda morta de 2%: sem "ronda" de rotação;
  · emergência (filtrada >= 95 °C, ou bruta >= 97 °C por 3 s) sobe a 10%/s até 100%, sem salto seco;
  · falha de leitura: 100% na hora.
Perfis silenciosos (quiet/low-power): curva 5 °C mais tarde e teto de 70%, que só vale abaixo de 90 °C (CPU)
e 85 °C (GPU); a emergência ignora o teto. A GPU tem emergência própria a 88 °C (ela limita o clock perto de 87).

Modo de cada ventoinha em /run/fan-curve/fanN (escrito pelo predator-helper / app Predator Control):
  auto (padrão) = esta curva · firmware = controle do firmware · max · <0-100> = manual
Manual e Máximo também vão a 100% em emergência ou falha de leitura. Ao parar, as duas voltam ao firmware.
"""
import glob
import os
import signal
import sys
import time

MODE_DIR = "/run/fan-curve"
CURVE_SETS = {   # escolhida em /run/fan-curve/curve (ícone da barra ou predator-helper fan-curve <nome>)
    "silenciosa": {
        "1": [(50, 18), (60, 23), (70, 37), (78, 55), (85, 72), (90, 85), (95, 100)],
        "2": [(50, 20), (60, 27), (70, 45), (78, 68), (83, 85), (87, 100)],
    },
    "equilibrada": {
        "1": [(50, 22), (60, 28), (70, 40), (78, 55), (85, 72), (90, 85), (95, 100)],
        "2": [(50, 25), (60, 32), (70, 48), (78, 68), (83, 85), (87, 100)],
    },
}
DEFAULT_CURVE = "silenciosa"


def curve_set():
    try:
        name = open(f"{MODE_DIR}/curve").read().strip()
    except OSError:
        name = ""
    return CURVE_SETS.get(name, CURVE_SETS[DEFAULT_CURVE])
ALPHA = 0.2
UP, UP_HOT, UP_FAST, DOWN = 3.0, 5.0, 10.0, 1.0   # %/s (normal, acima de 90 °C, emergência, descida)
HOLD = 12                                 # s parado antes de começar a descer
HYST, DEADBAND = 3.0, 2.0                 # °C, %
EMERG_SMOOTH, EMERG_RAW, EMERG_SECS = 95.0, 97.0, 3
QUIET = {"quiet", "low-power"}
QUIET_SHIFT, QUIET_CAP = 5.0, 70.0
CAP_UNTIL = {"1": 90.0, "2": 85.0}       # acima disto o teto do perfil silencioso não vale
GPU_EMERG = 88.0
GPU_MISS = 3                              # leituras seguidas sem GPU (0 = desligada) antes de esquecê-la


def hwmon(name):
    for f in glob.glob("/sys/class/hwmon/hwmon*/name"):
        try:
            if open(f).read().strip() == name:
                return os.path.dirname(f)
        except OSError:
            pass
    return None


def read_int(path):
    try:
        return int(open(path).read().strip())
    except (OSError, ValueError):
        return None


def write(path, value):
    with open(path, "w") as f:      # só caminhos absolutos de /sys: nunca cria arquivos soltos
        f.write(str(value))


def curve(points, t):
    if t <= points[0][0]:
        return float(points[0][1])
    for (t0, p0), (t1, p1) in zip(points, points[1:]):
        if t <= t1:
            return p0 + (p1 - p0) * (t - t0) / (t1 - t0)
    return 100.0


def mode(n):
    try:
        m = open(f"{MODE_DIR}/fan{n}").read().strip()
    except OSError:
        return "auto"
    return m or "auto"


def profile():
    try:
        return open("/sys/firmware/acpi/platform_profile").read().strip()
    except OSError:
        return ""


class Fan:
    def __init__(self, n, H):
        self.n, self.H = n, H
        raw = read_int(f"{H}/pwm{n}")
        self.cur = (raw or 255) * 100 / 255           # começa de onde a ventoinha está, sem rajada no boot
        self.last_up = 0.0

    def ensure_manual(self):
        if read_int(f"{self.H}/pwm{self.n}_enable") != 1:
            write(f"{self.H}/pwm{self.n}_enable", 1)  # reaplica após suspensão

    def put(self, pct):
        self.ensure_manual()
        pwm = round(max(0.0, min(100.0, pct)) * 255 / 100)
        if read_int(f"{self.H}/pwm{self.n}") != pwm:  # confere o hardware, não um cache
            write(f"{self.H}/pwm{self.n}", pwm)

    def step(self, temp, emergency, fail, quiet, now):
        pts = curve_set()[self.n]
        shift = QUIET_SHIFT if quiet else 0.0
        if fail:
            self.cur = 100.0
            self.put(self.cur)
            return
        up_target = curve(pts, temp - shift)
        down_target = curve(pts, temp - shift + HYST)  # histerese: só desce de verdade quando esfriou 3 °C
        if quiet and temp < CAP_UNTIL[self.n]:
            up_target, down_target = min(up_target, QUIET_CAP), min(down_target, QUIET_CAP)
        if emergency:
            up_target = down_target = 100.0
        if up_target > self.cur + DEADBAND or (emergency and self.cur < 100):
            rate = UP_FAST if emergency else UP_HOT if temp >= 90 else UP
            self.cur = min(up_target, self.cur + rate)
            self.last_up = now
        elif down_target < self.cur - DEADBAND and now - self.last_up >= HOLD:
            self.cur = max(down_target, self.cur - DOWN)
        self.put(self.cur)


def main():
    H, C = hwmon("acer"), hwmon("coretemp")
    if not H or not os.path.exists(f"{H}/pwm1"):
        print("fan-curve: hwmon 'acer' (acer_wmi) não encontrado; o systemd tenta de novo", file=sys.stderr)
        sys.exit(1)
    fans = {n: Fan(n, H) for n in ("1", "2")}
    controlled = set()

    def restore(*_):
        for n in controlled:
            try:
                write(f"{H}/pwm{n}_enable", 2)
            except OSError:
                pass
        sys.exit(0)

    signal.signal(signal.SIGTERM, restore)
    signal.signal(signal.SIGINT, restore)

    cpu_s = gpu_s = None
    hot = 0
    gpu_miss = 0
    try:
        while True:
            if not os.path.exists(f"{H}/pwm1"):          # módulo recarregado: sai para o systemd reencontrar
                print("fan-curve: hwmon sumiu; reiniciando", file=sys.stderr)
                sys.exit(1)
            vals = [read_int(p) for p in ([f"{C}/temp1_input"] if C else []) + [f"{H}/temp1_input"]]
            vals = [v / 1000 for v in vals if v and 0 < v < 130000]
            cpu = max(vals) if vals else None
            g = read_int(f"{H}/temp2_input")
            gpu = g / 1000 if g and 0 < g < 130000 else None   # 0 = GPU desligada
            fail = cpu is None
            if not fail:
                cpu_s = cpu if cpu_s is None else cpu_s + (cpu - cpu_s) * ALPHA
                if gpu is not None:
                    gpu_miss = 0
                    gpu_s = gpu if gpu_s is None else gpu_s + (gpu - gpu_s) * ALPHA
                else:
                    gpu_miss += 1
                    if gpu_miss >= GPU_MISS:
                        gpu_s = None                         # GPU desligada: não fica presa no último valor
                raw = max(cpu, gpu or 0)
                hot = hot + 1 if raw >= EMERG_RAW else 0
            emergency = not fail and (max(cpu_s, gpu_s or 0) >= EMERG_SMOOTH or hot >= EMERG_SECS)
            quiet = profile() in QUIET
            now = time.monotonic()
            for n, fan in fans.items():
                m = mode(n)
                if m == "firmware":
                    controlled.discard(n)
                    if read_int(f"{H}/pwm{n}_enable") != 2:
                        write(f"{H}/pwm{n}_enable", 2)
                    continue
                if m == "max" or (m.isascii() and m.isdigit()):   # manual: mantém o valor mesmo após suspensão
                    controlled.discard(n)
                    fan.cur = 100.0 if m == "max" or emergency or fail else float(min(100, int(m)))
                    fan.put(fan.cur)
                    continue
                if n not in controlled:                      # voltou para a curva: parte do valor atual
                    fan.cur = (read_int(f"{H}/pwm{n}") or 255) * 100 / 255
                    controlled.add(n)
                if fail:
                    fan.step(0, False, True, quiet, now)
                    continue
                if n == "1":
                    t = max(cpu_s, (gpu_s - 5) if gpu_s is not None else 0)
                else:
                    t = max(gpu_s or 0, cpu_s - 10)
                emerg = emergency or (n == "2" and gpu_s is not None and gpu_s >= GPU_EMERG)
                fan.step(t, emerg, False, quiet, now)
            time.sleep(1)
    finally:
        for n in controlled:
            try:
                write(f"{H}/pwm{n}_enable", 2)
            except OSError:
                pass


if __name__ == "__main__":
    main()

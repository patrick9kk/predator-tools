#!/usr/bin/env python3
"""Predator Control — GUI para RGB do teclado e fans do Acer Predator PHN16-72."""
import glob
import json
import subprocess
import threading

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

HELPER = "/usr/local/libexec/predator-helper"
STATE_FILE = "/etc/predator-control.json"
MODES = [  # (label, id) — id 0 = estático por zona, -1 = desligado
    ("Estático (4 zonas)", 0), ("Respirar", 1), ("Neon", 2), ("Onda", 3),
    ("Alternar", 4), ("Zoom", 5), ("Meteoro", 6), ("Cintilar", 7), ("Desligado", -1),
]
PROFILES = [("Silencioso", "quiet"), ("Equilibrado", "balanced"),
            ("Desempenho", "performance"), ("Economia", "low-power"),
            ("Equilibrado+", "balanced-performance")]
DEFAULT_ZONES = ["ff0000", "ff00ff", "0000ff", "00ffff"]


def hwmon(name):
    for d in glob.glob("/sys/class/hwmon/hwmon*"):
        try:
            if open(f"{d}/name").read().strip() == name:
                return d
        except OSError:
            pass
    return None


def read_int(path):
    try:
        return int(open(path).read().strip())
    except (OSError, ValueError):
        return None


def rgba_from_hex(h):
    c = Gdk.RGBA()
    c.parse("#" + h.lstrip("#"))
    return c


def hex_from_rgba(c):
    return "{:02x}{:02x}{:02x}".format(round(c.red * 255), round(c.green * 255), round(c.blue * 255))


class App(Gtk.Window):
    def __init__(self):
        super().__init__(title="Predator Control")
        self.set_default_size(560, 0)
        self.set_border_width(14)
        self.set_icon_name("predator-control")
        try:
            self.state = json.load(open(STATE_FILE))
        except (OSError, ValueError):
            self.state = {}
        self.acer = hwmon("acer")
        self.core = hwmon("coretemp")

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.add(root)
        nb = Gtk.Notebook()
        root.pack_start(nb, True, True, 0)
        nb.append_page(self.build_keyboard(), Gtk.Label(label="Teclado RGB"))
        nb.append_page(self.build_fans(), Gtk.Label(label="Fans / Desempenho"))

        self.status = Gtk.Label(xalign=0)
        self.status.get_style_context().add_class("dim-label")
        root.pack_start(self.status, False, False, 0)

        self.refresh_sensors()
        GLib.timeout_add_seconds(2, self.refresh_sensors)

    # ---------------- helpers ----------------
    def grid(self):
        g = Gtk.Grid(column_spacing=12, row_spacing=10, margin=12)
        return g

    def run_helper(self, *args):
        self.status.set_text("Aplicando…")

        def work():
            p = subprocess.run(["pkexec", HELPER, *map(str, args)], capture_output=True, text=True)
            msg = "Aplicado ✔" if p.returncode == 0 else (p.stderr.strip() or "Falhou")
            GLib.idle_add(self.status.set_text, msg)

        threading.Thread(target=work, daemon=True).start()

    # ---------------- teclado ----------------
    def build_keyboard(self):
        g = self.grid()
        kb = self.state.get("kb", {})

        g.attach(Gtk.Label(label="Modo", xalign=0), 0, 0, 1, 1)
        self.mode = Gtk.ComboBoxText(hexpand=True)
        for label, _ in MODES:
            self.mode.append_text(label)
        idx = 0
        if kb.get("type") == "effect":
            idx = next((i for i, m in enumerate(MODES) if m[1] == kb.get("mode")), 0)
        elif kb.get("type") == "off":
            idx = len(MODES) - 1
        self.mode.set_active(idx)
        self.mode.connect("changed", lambda *_: self.update_kb_sensitivity())
        g.attach(self.mode, 1, 0, 4, 1)

        g.attach(Gtk.Label(label="Zonas", xalign=0), 0, 1, 1, 1)
        zones = kb.get("zones", DEFAULT_ZONES)
        self.zone_btns = []
        for i in range(4):
            b = Gtk.ColorButton.new_with_rgba(rgba_from_hex(zones[i]))
            b.set_title(f"Zona {i + 1}")
            b.set_tooltip_text(f"Zona {i + 1} (esquerda → direita)")
            self.zone_btns.append(b)
            g.attach(b, 1 + i, 1, 1, 1)

        self.same_btn = Gtk.Button(label="Usar cor da zona 1 em todas")
        self.same_btn.connect("clicked", self.copy_zone1)
        g.attach(self.same_btn, 1, 2, 4, 1)

        g.attach(Gtk.Label(label="Cor do efeito", xalign=0), 0, 3, 1, 1)
        self.effect_color = Gtk.ColorButton.new_with_rgba(rgba_from_hex(kb.get("color", "00aaff")))
        g.attach(self.effect_color, 1, 3, 1, 1)

        self.brightness = self.scale(0, 100, kb.get("brightness", 100))
        g.attach(Gtk.Label(label="Brilho", xalign=0), 0, 4, 1, 1)
        g.attach(self.brightness, 1, 4, 4, 1)

        self.speed = self.scale(0, 9, kb.get("speed", 4))
        g.attach(Gtk.Label(label="Velocidade", xalign=0), 0, 5, 1, 1)
        g.attach(self.speed, 1, 5, 4, 1)

        g.attach(Gtk.Label(label="Direção", xalign=0), 0, 6, 1, 1)
        self.direction = Gtk.ComboBoxText()
        self.direction.append_text("Direita → Esquerda")
        self.direction.append_text("Esquerda → Direita")
        self.direction.set_active(kb.get("direction", 1) - 1)
        g.attach(self.direction, 1, 6, 4, 1)

        apply = Gtk.Button(label="Aplicar ao teclado")
        apply.get_style_context().add_class("suggested-action")
        apply.connect("clicked", self.apply_kb)
        g.attach(apply, 0, 7, 5, 1)

        self.update_kb_sensitivity()
        return g

    def scale(self, lo, hi, val):
        s = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, lo, hi, 1)
        s.set_value(val)
        s.set_hexpand(True)
        s.set_digits(0)
        return s

    def copy_zone1(self, *_):
        c = self.zone_btns[0].get_rgba()
        for b in self.zone_btns[1:]:
            b.set_rgba(c)

    def update_kb_sensitivity(self):
        mode = MODES[self.mode.get_active()][1]
        static, off = mode == 0, mode == -1
        for b in self.zone_btns:
            b.set_sensitive(static)
        self.same_btn.set_sensitive(static)
        self.effect_color.set_sensitive(mode in (1, 2, 4, 5, 6, 7))  # efeitos com cor
        self.brightness.set_sensitive(not off)
        self.speed.set_sensitive(not static and not off)
        self.direction.set_sensitive(mode in (3, 4, 5))

    def apply_kb(self, *_):
        mode = MODES[self.mode.get_active()][1]
        br = int(self.brightness.get_value())
        if mode == -1:
            self.run_helper("kb-off")
        elif mode == 0:
            self.run_helper("kb-static", br, *[hex_from_rgba(b.get_rgba()) for b in self.zone_btns])
        else:
            self.run_helper("kb-effect", mode, int(self.speed.get_value()), br,
                            self.direction.get_active() + 1, hex_from_rgba(self.effect_color.get_rgba()))

    # ---------------- fans ----------------
    def build_fans(self):
        g = self.grid()
        self.sensor_lbl = Gtk.Label(xalign=0)
        self.sensor_lbl.set_markup("")
        g.attach(self.sensor_lbl, 0, 0, 3, 1)

        g.attach(Gtk.Label(label="Perfil térmico", xalign=0), 0, 1, 1, 1)
        self.profile = Gtk.ComboBoxText(hexpand=True)
        for label, _ in PROFILES:
            self.profile.append_text(label)
        try:
            cur = open("/sys/firmware/acpi/platform_profile").read().strip()
        except OSError:
            cur = "balanced"
        self.profile.set_active(next((i for i, p in enumerate(PROFILES) if p[1] == cur), 1))
        g.attach(self.profile, 1, 1, 1, 1)
        b = Gtk.Button(label="Aplicar")
        b.connect("clicked", lambda *_: self.run_helper("profile", PROFILES[self.profile.get_active()][1]))
        g.attach(b, 2, 1, 1, 1)

        g.attach(Gtk.Separator(), 0, 2, 3, 1)

        self.fan_widgets = {}
        for row, (n, name) in enumerate((("1", "Fan CPU"), ("2", "Fan GPU"))):
            r = 3 + row * 2
            g.attach(Gtk.Label(label=name, xalign=0), 0, r, 1, 1)
            combo = Gtk.ComboBoxText()
            for t in ("Curva suave (recomendado)", "Firmware", "Máximo", "Manual"):
                combo.append_text(t)
            saved = self.state.get(f"fan{n}", "auto")
            combo.set_active({"auto": 0, "firmware": 1, "max": 2}.get(saved, 3))
            g.attach(combo, 1, r, 1, 1)
            sc = self.scale(0, 100, int(saved) if saved.isdigit() else 60)
            sc.add_mark(0, Gtk.PositionType.BOTTOM, None)
            g.attach(Gtk.Label(label="Velocidade %", xalign=0), 0, r + 1, 1, 1)
            g.attach(sc, 1, r + 1, 2, 1)
            combo.connect("changed", lambda c, s=sc: s.set_sensitive(c.get_active() == 3))
            sc.set_sensitive(combo.get_active() == 3)
            self.fan_widgets[n] = (combo, sc)

        apply = Gtk.Button(label="Aplicar fans")
        apply.get_style_context().add_class("suggested-action")
        apply.connect("clicked", self.apply_fans)
        g.attach(apply, 0, 7, 3, 1)

        warn = Gtk.Label(xalign=0, wrap=True)
        warn.set_markup("<small>⚠ Em Manual, valores baixos podem superaquecer o notebook sob carga. "
                        "Use a Curva suave no dia a dia.</small>")
        g.attach(warn, 0, 8, 3, 1)
        return g

    def apply_fans(self, *_):
        cmds = []
        for n, (combo, sc) in self.fan_widgets.items():
            v = ["auto", "firmware", "max", str(int(sc.get_value()))][combo.get_active()]
            cmds.append((n, v))

        self.status.set_text("Aplicando…")

        def work():
            ok, err = True, ""
            for n, v in cmds:
                p = subprocess.run(["pkexec", HELPER, "fan", n, v], capture_output=True, text=True)
                if p.returncode != 0:
                    ok, err = False, p.stderr.strip()
                    break
            GLib.idle_add(self.status.set_text, "Aplicado ✔" if ok else (err or "Falhou"))

        threading.Thread(target=work, daemon=True).start()

    def refresh_sensors(self):
        parts = []
        if self.acer:
            f1, f2 = read_int(f"{self.acer}/fan1_input"), read_int(f"{self.acer}/fan2_input")
            parts.append(f"<b>Fan CPU:</b> {f1 or 0} RPM    <b>Fan GPU:</b> {f2 or 0} RPM")
            temps = [read_int(f"{self.acer}/temp{i}_input") for i in (1, 2, 3)]
            t = "    ".join(f"Sensor {i + 1}: {v // 1000}°C" for i, v in enumerate(temps) if v)
            parts.append(f"<b>EC:</b> {t}")
        if self.core:
            pkg = read_int(f"{self.core}/temp1_input")
            if pkg:
                parts.append(f"<b>CPU (pacote):</b> {pkg // 1000}°C")
        self.sensor_lbl.set_markup("\n".join(parts) or "Sensores indisponíveis")
        return True


if __name__ == "__main__":
    w = App()
    w.connect("destroy", Gtk.main_quit)
    w.show_all()
    Gtk.main()

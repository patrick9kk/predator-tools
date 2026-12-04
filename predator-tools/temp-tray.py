#!/usr/bin/python3
"""Ícone na barra superior (StatusNotifierItem) para a curva de ventoinha (fan-curve.service)."""
import glob, os, subprocess, collections, dbus, dbus.service
from dbus.mainloop.glib import DBusGMainLoop
from gi.repository import GLib

SNI, MENU = "org.kde.StatusNotifierItem", "com.canonical.dbusmenu"
PROPS = "org.freedesktop.DBus.Properties"
SERVICE = "fan-curve.service"
HELPER = "/usr/local/libexec/predator-helper"
CURVE_FILE = "/run/fan-curve/curve"
CURVES = (("silenciosa", "Curva silenciosa"), ("equilibrada", "Curva equilibrada"))
AVG_WINDOW = 6          # amostras (a cada 2 s) -> média dos últimos ~12 s
_hist = collections.deque(maxlen=AVG_WINDOW)

def hwmon(name):
    for d in glob.glob("/sys/class/hwmon/hwmon*"):
        try:
            if open(f"{d}/name").read().strip() == name: return d
        except OSError: pass
    return None

def rd(path):
    try: return int(open(path).read().strip())
    except (OSError, ValueError): return None

ACER, CORE = hwmon("acer"), hwmon("coretemp")

def current_curve():
    try:
        name = open(CURVE_FILE).read().strip()
    except OSError:
        name = ""
    return name if name in dict(CURVES) else "silenciosa"


def state():
    temps = [rd(f) for f in ([f"{CORE}/temp1_input"] if CORE else []) + (glob.glob(f"{ACER}/temp*_input") if ACER else [])]
    temps = [t // 1000 for t in temps if t]
    t = None
    if temps:
        _hist.append(max(temps))
        t = round(sum(_hist) / len(_hist))
    f1 = rd(f"{ACER}/fan1_input") if ACER else None
    f2 = rd(f"{ACER}/fan2_input") if ACER else None
    pwm = rd(f"{ACER}/pwm1") if ACER else None
    mode = rd(f"{ACER}/pwm1_enable") if ACER else None
    active = subprocess.run(["systemctl", "is-active", "--quiet", SERVICE]).returncode == 0
    return t, f1, f2, pwm, mode, active, current_curve()   # a curva entra no estado: o menu atualiza ao trocar

class Tray(dbus.service.Object):
    def __init__(self, bus):
        self.bus, self.rev, self.st = bus, 1, None
        super().__init__(bus, "/StatusNotifierItem")
        self.menu = Menu(bus, self)
        self.refresh()

    def refresh(self):
        st = state()
        if st != self.st:
            old_icon = self.icon() if self.st else None
            self.st = st
            self.rev += 1
            if self.icon() != old_icon: self.NewIcon()
            self.NewToolTip(); self.NewTitle()
            self.menu.LayoutUpdated(self.rev, 0)
        return True

    @property
    def active(self): return self.st[5]

    def icon(self):
        t = self.st[0] or 100
        lvl = "cool" if t < 60 else "warm" if t < 75 else "hot"
        return f"temp-tray-{lvl}-symbolic"

    def temp_txt(self):
        return f"{self.st[0]} °C (média 12 s)" if self.st[0] is not None else "? °C"

    def fans_txt(self):
        t, f1, f2, pwm, mode, *_ = self.st
        pct = f"{round(pwm * 100 / 255)}%" if pwm is not None else "?"
        modo = "curva" if mode == 1 else "automático (firmware)" if mode == 2 else str(mode)
        return f"Ventoinhas: {f1 or 0} / {f2 or 0} RPM — {pct} ({modo})"

    def summary(self):
        return f"{self.temp_txt()} — curva {'ativa' if self.active else 'desligada'}"

    def props(self):
        return {"Category": "Hardware", "Id": "temp-tray", "Title": self.summary(),
                "Status": "NeedsAttention" if (self.st[0] or 0) >= 90 else "Active",
                "IconName": self.icon(),
                "IconThemePath": os.path.expanduser("~/.local/share/icons"),
                "ItemIsMenu": True, "Menu": dbus.ObjectPath("/MenuBar"),
                "ToolTip": dbus.Struct(("", dbus.Array([], signature="(iiay)"), "Temperatura", f"{self.summary()}\n{self.fans_txt()}"), signature="sa(iiay)ss")}

    @dbus.service.method(PROPS, in_signature="ss", out_signature="v")
    def Get(self, i, p): return self.props()[p]
    @dbus.service.method(PROPS, in_signature="s", out_signature="a{sv}")
    def GetAll(self, i): return self.props()
    @dbus.service.method(SNI, in_signature="ii")
    def Activate(self, x, y): pass
    @dbus.service.method(SNI, in_signature="ii")
    def SecondaryActivate(self, x, y): pass
    @dbus.service.method(SNI, in_signature="ii")
    def ContextMenu(self, x, y): pass
    @dbus.service.method(SNI, in_signature="is")
    def Scroll(self, d, o): pass
    @dbus.service.signal(SNI)
    def NewIcon(self): pass
    @dbus.service.signal(SNI)
    def NewToolTip(self): pass
    @dbus.service.signal(SNI)
    def NewTitle(self): pass

class Menu(dbus.service.Object):
    def __init__(self, bus, tray):
        self.tray = tray
        super().__init__(bus, "/MenuBar")

    def items(self):
        t = self.tray
        acao = "Desligar curva (voltar ao automático)…" if t.active else "Ligar curva de ventoinha…"
        return [
            (1, {"label": f"Temperatura: {t.temp_txt()}", "enabled": False}),
            (2, {"label": t.fans_txt(), "enabled": False}),
            (3, {"label": f"Curva de ventoinha: {'ativa' if t.active else 'desligada'}", "enabled": False}),
            (4, {"type": "separator"}),
            *[(10 + k, {"label": label, "toggle-type": "radio", "toggle-state": int(name == current_curve()),
                        "enabled": t.active}) for k, (name, label) in enumerate(CURVES)],
            (6, {"type": "separator"}),
            (5, {"label": acao, "icon-name": "emblem-system-symbolic"}),
            (7, {"type": "separator"}),
            (8, {"label": "Sair", "icon-name": "application-exit-symbolic"}),
        ]

    def node(self, i, p):
        return dbus.Struct((i, dbus.Dictionary(p, signature="sv"), dbus.Array([], signature="v")), signature="ia{sv}av")

    @dbus.service.method(MENU, in_signature="iias", out_signature="u(ia{sv}av)")
    def GetLayout(self, parent, depth, names):
        kids = dbus.Array([self.node(i, p) for i, p in self.items()], signature="v")
        root = dbus.Struct((0, dbus.Dictionary({"children-display": "submenu"}, signature="sv"), kids), signature="ia{sv}av")
        return self.tray.rev, root

    @dbus.service.method(MENU, in_signature="aias", out_signature="a(ia{sv})")
    def GetGroupProperties(self, ids, names):
        d = dict(self.items())
        return dbus.Array([dbus.Struct((i, dbus.Dictionary(d.get(i, {}), signature="sv")), signature="ia{sv}") for i in (ids or d)], signature="(ia{sv})")

    @dbus.service.method(MENU, in_signature="is", out_signature="v")
    def GetProperty(self, i, name): return dict(self.items()).get(i, {}).get(name, "")

    @dbus.service.method(MENU, in_signature="isvu")
    def Event(self, i, ev, data, ts):
        if ev != "clicked": return
        if i == 5:
            verb = "stop" if self.tray.active else "start"
            subprocess.Popen(["pkexec", "systemctl", verb, SERVICE])
            for s in (2, 5, 10): GLib.timeout_add_seconds(s, lambda: self.tray.refresh() and False)
        elif i - 10 in range(len(CURVES)):
            subprocess.Popen(["pkexec", HELPER, "fan-curve", CURVES[i - 10][0]])
            for s in (2, 5, 10): GLib.timeout_add_seconds(s, lambda: self.tray.refresh() and False)
        elif i == 8: loop.quit()

    @dbus.service.method(MENU, in_signature="a(isvu)", out_signature="ai")
    def EventGroup(self, evs):
        for e in evs: self.Event(*e)
        return dbus.Array([], signature="i")

    @dbus.service.method(MENU, in_signature="i", out_signature="b")
    def AboutToShow(self, i): self.tray.refresh(); return False

    @dbus.service.method(MENU, in_signature="ai", out_signature="aiai")
    def AboutToShowGroup(self, ids): self.tray.refresh(); return dbus.Array([], signature="i"), dbus.Array([], signature="i")

    @dbus.service.method(PROPS, in_signature="ss", out_signature="v")
    def Get(self, i, p): return self.GetAll(i)[p]
    @dbus.service.method(PROPS, in_signature="s", out_signature="a{sv}")
    def GetAll(self, i):
        return {"Version": dbus.UInt32(3), "TextDirection": "ltr", "Status": "normal", "IconThemePath": dbus.Array([], signature="s")}

    @dbus.service.signal(MENU, signature="ui")
    def LayoutUpdated(self, rev, parent): pass

def register(*_):
    try:
        bus.get_object("org.kde.StatusNotifierWatcher", "/StatusNotifierWatcher") \
           .RegisterStatusNotifierItem(name, dbus_interface="org.kde.StatusNotifierWatcher")
    except dbus.DBusException as e:
        print("temp-tray: watcher indisponível:", e)

if __name__ == "__main__":
    DBusGMainLoop(set_as_default=True)
    bus = dbus.SessionBus()
    name = f"org.kde.StatusNotifierItem-{os.getpid()}-1"
    bn = dbus.service.BusName(name, bus)
    tray = Tray(bus)
    register()
    bus.add_signal_receiver(lambda n, o, new: new and register(), "NameOwnerChanged",
                            "org.freedesktop.DBus", arg0="org.kde.StatusNotifierWatcher")
    GLib.timeout_add_seconds(2, tray.refresh)
    loop = GLib.MainLoop()
    loop.run()

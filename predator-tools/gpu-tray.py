#!/usr/bin/python3
"""Ícone na barra superior (StatusNotifierItem) para ligar/desligar a NVIDIA via system76-power."""
import json, os, subprocess, dbus, dbus.service
from dbus.mainloop.glib import DBusGMainLoop
from gi.repository import GLib

SNI, MENU = "org.kde.StatusNotifierItem", "com.canonical.dbusmenu"
PROPS = "org.freedesktop.DBus.Properties"
TOGGLE = os.path.expanduser("~/.local/bin/alternar-gpu.sh")
PCI = "/sys/bus/pci/devices/0000:01:00.0/power/runtime_status"

MODOS = {"integrated": "integrado (só Intel)", "hybrid": "híbrido", "nvidia": "dedicado (só NVIDIA)", "compute": "computação"}

HELPER = "/usr/local/libexec/predator-helper"
PERFIS = [("auto", "Automático — bateria fora da tomada; na tomada segue a NVIDIA"),
          ("bateria", "Bateria — CPU 35 W, sem turbo"), ("eco", "Econômico — CPU 90 W"),
          ("desempenho", "Desempenho — padrão de fábrica"), ("maximo", "Máximo — CPU 200 W, firmware em performance")]
NOMES = {"auto": "Automático", "bateria": "Bateria", "eco": "Econômico", "desempenho": "Desempenho", "maximo": "Máximo"}

def power_mode():
    try: st = json.load(open("/etc/predator-control.json"))
    except (OSError, ValueError): return None, None
    return st.get("power"), st.get("power_eff")

def power_limit():
    try: return round(int(open("/sys/class/powercap/intel-rapl:0/constraint_0_power_limit_uw").read()) / 1e6)
    except (OSError, ValueError): return None

def state():
    try: cfg = subprocess.run(["system76-power", "graphics"], capture_output=True, text=True, timeout=5).stdout.strip()
    except Exception: cfg = "?"
    loaded = os.path.isdir("/sys/module/nvidia")
    try: rt = open(PCI).read().strip()
    except OSError: rt = "off"
    return (cfg, loaded, rt, power_limit()) + power_mode()

class Tray(dbus.service.Object):
    def __init__(self, bus):
        self.bus, self.rev, self.st = bus, 1, None
        super().__init__(bus, "/StatusNotifierItem")
        self.menu = Menu(bus, self)
        self.refresh()

    # ---------- estado ----------
    def refresh(self):
        st = state()
        if st != self.st:
            self.st = st
            self.rev += 1
            self.NewIcon(); self.NewToolTip(); self.NewTitle()
            self.menu.LayoutUpdated(self.rev, 0)
        return True

    @property
    def on(self): return self.st[1]                  # driver carregado = placa ligada
    @property
    def pending(self): return (self.st[0] != "integrated") != self.st[1]

    def summary(self):
        cfg, loaded, rt = self.st[:3]
        s = "NVIDIA ligada" if loaded else "NVIDIA desligada"
        if loaded: s += " (em uso)" if rt == "active" else " (ociosa)"
        if self.pending: s += " — reinício pendente"
        return s

    def props(self):
        return {"Category": "Hardware", "Id": "gpu-tray", "Title": self.summary(),
                "Status": "Active",
                "IconName": "gpu-tray-on-symbolic" if self.on else "gpu-tray-off-symbolic",
                "IconThemePath": os.path.expanduser("~/.local/share/icons"),
                "ItemIsMenu": True, "Menu": dbus.ObjectPath("/MenuBar"),
                "ToolTip": dbus.Struct(("", dbus.Array([], signature="(iiay)"), "Placa de vídeo", self.summary()), signature="sa(iiay)ss")}

    # ---------- D-Bus ----------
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
        acao = "Desligar NVIDIA…" if t.st[0] != "integrated" else "Ligar NVIDIA…"
        pl, modo, eff = t.st[3], t.st[4], t.st[5]
        perfil = NOMES.get(modo, "?") + (f" ({NOMES.get(eff, eff)})" if modo == "auto" and eff else "") + (f" — CPU até {pl} W" if pl else "")
        return [
            (1, {"label": t.summary(), "enabled": False}),
            (2, {"label": f"Perfil: {perfil}", "enabled": False}),
            (7, {"label": f"Modo configurado: {MODOS.get(t.st[0], t.st[0])}", "enabled": False}),
            (3, {"type": "separator"}),
            (4, {"label": acao, "icon-name": "video-display-symbolic"}),
            (5, {"type": "separator"}),
            (8, {"label": "Perfil de desempenho:", "enabled": False}),
        ] + [
            (100 + i, {"label": nome, "toggle-type": "radio", "toggle-state": 1 if t.st[4] == k else 0})
            for i, (k, nome) in enumerate(PERFIS)
        ] + [
            (9, {"type": "separator"}),
            (6, {"label": "Sair", "icon-name": "application-exit-symbolic"}),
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
        if i == 4: subprocess.Popen([TOGGLE]); GLib.timeout_add_seconds(3, self.tray.refresh)
        elif 100 <= i < 100 + len(PERFIS):
            subprocess.Popen(["pkexec", HELPER, "power", PERFIS[i - 100][0]])
            for s in (2, 4): GLib.timeout_add_seconds(s, lambda: self.tray.refresh() and False)
        elif i == 6: loop.quit()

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
        print("gpu-tray: watcher indisponível:", e)

if __name__ == "__main__":
    DBusGMainLoop(set_as_default=True)
    bus = dbus.SessionBus()
    name = f"org.kde.StatusNotifierItem-{os.getpid()}-1"
    bn = dbus.service.BusName(name, bus)
    tray = Tray(bus)
    register()
    bus.add_signal_receiver(lambda n, o, new: new and register(), "NameOwnerChanged",
                            "org.freedesktop.DBus", arg0="org.kde.StatusNotifierWatcher")
    GLib.timeout_add_seconds(5, tray.refresh)
    loop = GLib.MainLoop()
    loop.run()

/*
 * bateria-tray — ícone de bandeja mínimo que mostra a bateria dos
 * dispositivos conectados (mouse, teclado, fones, controle, notebook...).
 *
 * - Dados: UPower (barramento do sistema), inclui dispositivos Bluetooth.
 * - Bandeja: StatusNotifierItem + com.canonical.dbusmenu (barramento da sessão).
 * - Totalmente orientado a eventos: sem polling, CPU ~0% em repouso.
 * - Depende apenas da libsystemd (sd-bus / sd-event).
 */
#define _GNU_SOURCE
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <systemd/sd-bus.h>
#include <systemd/sd-event.h>

#define MAXDEV 32
#define LOW_PCT 20
#define CRIT_PCT 10
#define ID_QUIT 1000
#define ID_SEP 999

#define UP_SVC "org.freedesktop.UPower"
#define SNI_PATH "/StatusNotifierItem"
#define SNI_IFACE "org.kde.StatusNotifierItem"
#define MENU_PATH "/MenuBar"
#define MENU_IFACE "com.canonical.dbusmenu"
#define WATCHER "org.kde.StatusNotifierWatcher"

typedef struct {
    char path[160];
    char name[128];
    char label[200];
    char icon[64];
    uint32_t type, state;
    double pct;
    int laptop;
    int warned; /* 0 = nenhum, 1 = baixo, 2 = crítico */
} Dev;

static Dev devs[MAXDEV];
static int ndev;
static sd_bus *sys_bus, *usr_bus;
static sd_event *ev;
static sd_event_source *debounce;
static char svc_name[64];
static char cur_icon[64] = "battery-missing-symbolic";
static char cur_tip[2048] = "";
static char cur_menu_sig[4096] = "";
static uint32_t revision = 1;

/* ---------- utilidades ---------- */

static const char *type_name(uint32_t t) {
    switch (t) {
    case 2: return "Bateria";
    case 3: return "Nobreak";
    case 4: return "Monitor";
    case 5: return "Mouse";
    case 6: return "Teclado";
    case 7: return "PDA";
    case 8: return "Celular";
    case 9: return "Player";
    case 10: return "Tablet";
    case 11: return "Computador";
    case 12: return "Controle";
    case 13: return "Caneta";
    case 14: return "Touchpad";
    case 17: return "Headset";
    case 18: return "Caixa de som";
    case 19: return "Fone de ouvido";
    case 20: return "Vídeo";
    case 21: return "Áudio";
    case 22: return "Controle remoto";
    case 25: return "Câmera";
    case 26: return "Wearable";
    case 27: return "Brinquedo";
    case 28: return "Bluetooth";
    default: return "Dispositivo";
    }
}

static void level_icon(char *out, size_t n, double pct, uint32_t state) {
    int lvl = (int)(pct + 5) / 10 * 10;
    if (lvl < 0) lvl = 0;
    if (lvl > 100) lvl = 100;
    if (state == 4 || (state == 1 && lvl == 100))
        snprintf(out, n, "battery-level-100-charged-symbolic");
    else if (state == 1 || state == 5)
        snprintf(out, n, "battery-level-%d-charging-symbolic", lvl);
    else
        snprintf(out, n, "battery-level-%d-symbolic", lvl);
}

static const char *state_suffix(uint32_t s) {
    switch (s) {
    case 1: return " · carregando";
    case 4: return " · carregado";
    case 5: return " · aguardando carga";
    default: return "";
    }
}

/* ---------- leitura do UPower ---------- */

static int read_device(const char *path, Dev *d) {
    sd_bus_error err = SD_BUS_ERROR_NULL;
    sd_bus_message *m = NULL;
    int present = 1, psupply = 0, r;
    const char *model = "";

    memset(d, 0, sizeof *d);
    snprintf(d->path, sizeof d->path, "%s", path);

    r = sd_bus_call_method(sys_bus, UP_SVC, path, "org.freedesktop.DBus.Properties",
                           "GetAll", &err, &m, "s", "org.freedesktop.UPower.Device");
    sd_bus_error_free(&err);
    if (r < 0) return r;

    if (sd_bus_message_enter_container(m, 'a', "{sv}") < 0) goto out;
    while (sd_bus_message_enter_container(m, 'e', "sv") > 0) {
        const char *k;
        int b;
        sd_bus_message_read(m, "s", &k);
        if (!strcmp(k, "Type")) sd_bus_message_read(m, "v", "u", &d->type);
        else if (!strcmp(k, "State")) sd_bus_message_read(m, "v", "u", &d->state);
        else if (!strcmp(k, "Percentage")) sd_bus_message_read(m, "v", "d", &d->pct);
        else if (!strcmp(k, "Model")) {
            sd_bus_message_read(m, "v", "s", &model);
            snprintf(d->name, sizeof d->name, "%s", model);
        } else if (!strcmp(k, "IsPresent")) { sd_bus_message_read(m, "v", "b", &b); present = b; }
        else if (!strcmp(k, "PowerSupply")) { sd_bus_message_read(m, "v", "b", &b); psupply = b; }
        else sd_bus_message_skip(m, "v");
        sd_bus_message_exit_container(m);
    }
    sd_bus_message_exit_container(m);
out:
    sd_bus_message_unref(m);

    if (d->type == 1 || d->type == 0) return -1;  /* fonte AC / desconhecido */
    if (!present) return -1;
    d->laptop = (d->type == 2 && psupply);
    if (d->laptop) return -1;  /* ignora a bateria do próprio notebook */

    if (d->laptop) snprintf(d->name, sizeof d->name, "Notebook");
    else if (!d->name[0]) snprintf(d->name, sizeof d->name, "%s", type_name(d->type));
    else {
        char tmp[128];
        snprintf(tmp, sizeof tmp, "%s", d->name);
        snprintf(d->name, sizeof d->name, "%s (%s)", tmp, type_name(d->type));
    }
    snprintf(d->label, sizeof d->label, "%s — %.0f%%%s", d->name, d->pct, state_suffix(d->state));
    level_icon(d->icon, sizeof d->icon, d->pct, d->state);
    return 0;
}

static int cmp_dev(const void *a, const void *b) {
    const Dev *x = a, *y = b;
    if (x->laptop != y->laptop) return y->laptop - x->laptop;
    return strcmp(x->name, y->name);
}

static void notify(const Dev *d, int critical) {
    char sum[160], body[200];
    snprintf(sum, sizeof sum, "Bateria %s: %s", critical ? "crítica" : "baixa", d->name);
    snprintf(body, sizeof body, "Restam %.0f%%. Conecte o carregador.", d->pct);
    sd_bus_call_method_async(usr_bus, NULL, "org.freedesktop.Notifications",
                             "/org/freedesktop/Notifications", "org.freedesktop.Notifications",
                             "Notify", NULL, NULL, "susssasa{sv}i",
                             "Bateria", (uint32_t)0, d->icon, sum, body,
                             0, 1, "urgency", "y", (uint8_t)(critical ? 2 : 1), -1);
}

static void refresh(void) {
    sd_bus_error err = SD_BUS_ERROR_NULL;
    sd_bus_message *m = NULL;
    Dev old[MAXDEV];
    int nold = ndev;
    const char *p;

    memcpy(old, devs, sizeof(Dev) * ndev);
    ndev = 0;

    if (sd_bus_call_method(sys_bus, UP_SVC, "/org/freedesktop/UPower", UP_SVC,
                           "EnumerateDevices", &err, &m, NULL) >= 0) {
        sd_bus_message_enter_container(m, 'a', "o");
        while (ndev < MAXDEV && sd_bus_message_read(m, "o", &p) > 0)
            if (read_device(p, &devs[ndev]) == 0) ndev++;
        sd_bus_message_unref(m);
    }
    sd_bus_error_free(&err);
    qsort(devs, ndev, sizeof(Dev), cmp_dev);

    /* alertas de bateria baixa (só periféricos/notebook descarregando) */
    for (int i = 0; i < ndev; i++) {
        Dev *d = &devs[i];
        for (int j = 0; j < nold; j++)
            if (!strcmp(old[j].path, d->path)) { d->warned = old[j].warned; break; }
        int charging = (d->state == 1 || d->state == 4 || d->state == 5);
        if (charging || d->pct > LOW_PCT + 5) d->warned = 0;
        else if (d->pct <= CRIT_PCT && d->warned < 2) { d->warned = 2; notify(d, 1); }
        else if (d->pct <= LOW_PCT && d->warned < 1) { d->warned = 1; notify(d, 0); }
    }

    /* ícone: periférico com menor carga; senão o notebook */
    const Dev *pick = NULL;
    for (int i = 0; i < ndev; i++)
        if (!devs[i].laptop && (!pick || devs[i].pct < pick->pct)) pick = &devs[i];
    if (!pick && ndev) pick = &devs[0];

    char icon[64], tip[2048] = "", sig[4096] = "";
    snprintf(icon, sizeof icon, "%s", pick ? pick->icon : "battery-missing-symbolic");
    for (int i = 0; i < ndev; i++) {
        size_t l = strlen(tip);
        snprintf(tip + l, sizeof tip - l, "%s%s", i ? "\n" : "", devs[i].label);
        l = strlen(sig);
        snprintf(sig + l, sizeof sig - l, "%s|%s;", devs[i].label, devs[i].icon);
    }
    if (!ndev) snprintf(tip, sizeof tip, "Nenhum dispositivo com bateria");

    if (strcmp(icon, cur_icon)) {
        strcpy(cur_icon, icon);
        sd_bus_emit_signal(usr_bus, SNI_PATH, SNI_IFACE, "NewIcon", "");
    }
    if (strcmp(tip, cur_tip)) {
        strcpy(cur_tip, tip);
        sd_bus_emit_signal(usr_bus, SNI_PATH, SNI_IFACE, "NewToolTip", "");
    }
    if (strcmp(sig, cur_menu_sig)) {
        strcpy(cur_menu_sig, sig);
        revision++;
        sd_bus_emit_signal(usr_bus, MENU_PATH, MENU_IFACE, "LayoutUpdated", "ui", revision, 0);
    }
}

static int on_debounce(sd_event_source *s, uint64_t usec, void *u) {
    (void)s; (void)usec; (void)u;
    refresh();
    return 0;
}

/* agrupa rajadas de sinais em uma única atualização */
static int on_upower(sd_bus_message *m, void *u, sd_bus_error *e) {
    (void)m; (void)u; (void)e;
    uint64_t now;
    sd_event_now(ev, CLOCK_MONOTONIC, &now);
    if (debounce) {
        sd_event_source_set_time(debounce, now + 400000);
        sd_event_source_set_enabled(debounce, SD_EVENT_ONESHOT);
    } else {
        sd_event_add_time(ev, &debounce, CLOCK_MONOTONIC, now + 400000, 0, on_debounce, NULL);
    }
    return 0;
}

/* ---------- StatusNotifierItem ---------- */

static int p_sni_str(sd_bus *b, const char *p, const char *i, const char *prop,
                     sd_bus_message *r, void *u, sd_bus_error *e) {
    (void)b; (void)p; (void)i; (void)u; (void)e;
    const char *v = "";
    if (!strcmp(prop, "Category")) v = "Hardware";
    else if (!strcmp(prop, "Id")) v = "bateria-tray";
    else if (!strcmp(prop, "Title")) v = "Bateria dos dispositivos";
    else if (!strcmp(prop, "Status")) v = "Active";
    else if (!strcmp(prop, "IconName")) v = cur_icon;
    return sd_bus_message_append(r, "s", v);
}

static int p_tooltip(sd_bus *b, const char *p, const char *i, const char *prop,
                     sd_bus_message *r, void *u, sd_bus_error *e) {
    (void)b; (void)p; (void)i; (void)prop; (void)u; (void)e;
    return sd_bus_message_append(r, "(sa(iiay)ss)", cur_icon, 0, "Bateria dos dispositivos", cur_tip);
}
static int p_menu(sd_bus *b, const char *p, const char *i, const char *prop,
                  sd_bus_message *r, void *u, sd_bus_error *e) {
    (void)b; (void)p; (void)i; (void)prop; (void)u; (void)e;
    return sd_bus_message_append(r, "o", MENU_PATH);
}
static int p_true(sd_bus *b, const char *p, const char *i, const char *prop,
                  sd_bus_message *r, void *u, sd_bus_error *e) {
    (void)b; (void)p; (void)i; (void)prop; (void)u; (void)e;
    return sd_bus_message_append(r, "b", 1);
}
static int p_zero_i(sd_bus *b, const char *p, const char *i, const char *prop,
                    sd_bus_message *r, void *u, sd_bus_error *e) {
    (void)b; (void)p; (void)i; (void)prop; (void)u; (void)e;
    return sd_bus_message_append(r, "i", 0);
}
static int p_pixmap(sd_bus *b, const char *p, const char *i, const char *prop,
                    sd_bus_message *r, void *u, sd_bus_error *e) {
    (void)b; (void)p; (void)i; (void)prop; (void)u; (void)e;
    return sd_bus_message_append(r, "a(iiay)", 0);
}

static int m_activate(sd_bus_message *m, void *u, sd_bus_error *e) {
    (void)u; (void)e;
    refresh();
    sd_bus_call_method_async(usr_bus, NULL, "org.freedesktop.Notifications",
                             "/org/freedesktop/Notifications", "org.freedesktop.Notifications",
                             "Notify", NULL, NULL, "susssasa{sv}i",
                             "Bateria", (uint32_t)0, cur_icon, "Bateria dos dispositivos",
                             cur_tip, 0, 0, 3000);
    return sd_bus_reply_method_return(m, "");
}
static int m_noop(sd_bus_message *m, void *u, sd_bus_error *e) {
    (void)u; (void)e;
    return sd_bus_reply_method_return(m, "");
}

static const sd_bus_vtable sni_vt[] = {
    SD_BUS_VTABLE_START(0),
    SD_BUS_PROPERTY("Category", "s", p_sni_str, 0, SD_BUS_VTABLE_PROPERTY_CONST),
    SD_BUS_PROPERTY("Id", "s", p_sni_str, 0, SD_BUS_VTABLE_PROPERTY_CONST),
    SD_BUS_PROPERTY("Title", "s", p_sni_str, 0, SD_BUS_VTABLE_PROPERTY_CONST),
    SD_BUS_PROPERTY("Status", "s", p_sni_str, 0, SD_BUS_VTABLE_PROPERTY_CONST),
    SD_BUS_PROPERTY("IconName", "s", p_sni_str, 0, 0),
    SD_BUS_PROPERTY("IconThemePath", "s", p_sni_str, 0, SD_BUS_VTABLE_PROPERTY_CONST),
    SD_BUS_PROPERTY("IconPixmap", "a(iiay)", p_pixmap, 0, SD_BUS_VTABLE_PROPERTY_CONST),
    SD_BUS_PROPERTY("OverlayIconName", "s", p_sni_str, 0, SD_BUS_VTABLE_PROPERTY_CONST),
    SD_BUS_PROPERTY("AttentionIconName", "s", p_sni_str, 0, SD_BUS_VTABLE_PROPERTY_CONST),
    SD_BUS_PROPERTY("ToolTip", "(sa(iiay)ss)", p_tooltip, 0, 0),
    SD_BUS_PROPERTY("Menu", "o", p_menu, 0, SD_BUS_VTABLE_PROPERTY_CONST),
    SD_BUS_PROPERTY("ItemIsMenu", "b", p_true, 0, SD_BUS_VTABLE_PROPERTY_CONST),
    SD_BUS_PROPERTY("WindowId", "i", p_zero_i, 0, SD_BUS_VTABLE_PROPERTY_CONST),
    SD_BUS_METHOD("Activate", "ii", "", m_activate, SD_BUS_VTABLE_UNPRIVILEGED),
    SD_BUS_METHOD("SecondaryActivate", "ii", "", m_activate, SD_BUS_VTABLE_UNPRIVILEGED),
    SD_BUS_METHOD("ContextMenu", "ii", "", m_noop, SD_BUS_VTABLE_UNPRIVILEGED),
    SD_BUS_METHOD("Scroll", "is", "", m_noop, SD_BUS_VTABLE_UNPRIVILEGED),
    SD_BUS_SIGNAL("NewIcon", "", 0),
    SD_BUS_SIGNAL("NewToolTip", "", 0),
    SD_BUS_SIGNAL("NewTitle", "", 0),
    SD_BUS_SIGNAL("NewStatus", "s", 0),
    SD_BUS_VTABLE_END
};

/* ---------- dbusmenu ---------- */

static int item_props(sd_bus_message *m, int id) {
    sd_bus_message_open_container(m, 'a', "{sv}");
    if (id == 0) {
        sd_bus_message_append(m, "{sv}", "children-display", "s", "submenu");
    } else if (id == ID_SEP) {
        sd_bus_message_append(m, "{sv}", "type", "s", "separator");
    } else if (id == ID_QUIT) {
        sd_bus_message_append(m, "{sv}", "label", "s", "Sair");
        sd_bus_message_append(m, "{sv}", "icon-name", "s", "application-exit-symbolic");
    } else if (id >= 1 && id <= ndev) {
        const Dev *d = &devs[id - 1];
        sd_bus_message_append(m, "{sv}", "label", "s", d->label);
        sd_bus_message_append(m, "{sv}", "icon-name", "s", d->icon);
    } else if (id == 1 && ndev == 0) {
        sd_bus_message_append(m, "{sv}", "label", "s", "Nenhum dispositivo com bateria");
        sd_bus_message_append(m, "{sv}", "enabled", "b", 0);
    }
    return sd_bus_message_close_container(m);
}

static int append_node(sd_bus_message *m, int id, int with_children) {
    sd_bus_message_open_container(m, 'r', "ia{sv}av");
    sd_bus_message_append(m, "i", id);
    item_props(m, id);
    sd_bus_message_open_container(m, 'a', "v");
    if (id == 0 && with_children) {
        int ids[MAXDEV + 3], n = 0;
        if (ndev == 0) ids[n++] = 1;
        for (int i = 1; i <= ndev; i++) ids[n++] = i;
        ids[n++] = ID_SEP;
        ids[n++] = ID_QUIT;
        for (int k = 0; k < n; k++) {
            sd_bus_message_open_container(m, 'v', "(ia{sv}av)");
            append_node(m, ids[k], 0);
            sd_bus_message_close_container(m);
        }
    }
    sd_bus_message_close_container(m);
    return sd_bus_message_close_container(m);
}

static int m_getlayout(sd_bus_message *m, void *u, sd_bus_error *e) {
    (void)u; (void)e;
    int parent, depth;
    sd_bus_message *r = NULL;
    sd_bus_message_read(m, "ii", &parent, &depth);
    sd_bus_message_new_method_return(m, &r);
    sd_bus_message_append(r, "u", revision);
    append_node(r, parent, depth != 0);
    int ret = sd_bus_send(NULL, r, NULL);
    sd_bus_message_unref(r);
    return ret;
}

static int m_groupprops(sd_bus_message *m, void *u, sd_bus_error *e) {
    (void)u; (void)e;
    sd_bus_message *r = NULL;
    int id;
    sd_bus_message_new_method_return(m, &r);
    sd_bus_message_open_container(r, 'a', "(ia{sv})");
    sd_bus_message_enter_container(m, 'a', "i");
    while (sd_bus_message_read(m, "i", &id) > 0) {
        sd_bus_message_open_container(r, 'r', "ia{sv}");
        sd_bus_message_append(r, "i", id);
        item_props(r, id);
        sd_bus_message_close_container(r);
    }
    sd_bus_message_close_container(r);
    int ret = sd_bus_send(NULL, r, NULL);
    sd_bus_message_unref(r);
    return ret;
}

static int m_getprop(sd_bus_message *m, void *u, sd_bus_error *e) {
    (void)u; (void)e;
    return sd_bus_reply_method_return(m, "v", "s", "");
}

static void handle_click(int id, const char *evname) {
    if (!strcmp(evname, "clicked") && id == ID_QUIT) sd_event_exit(ev, 0);
}

static int m_event(sd_bus_message *m, void *u, sd_bus_error *e) {
    (void)u; (void)e;
    int id;
    const char *evname;
    sd_bus_message_read(m, "is", &id, &evname);
    handle_click(id, evname);
    return sd_bus_reply_method_return(m, "");
}

static int m_eventgroup(sd_bus_message *m, void *u, sd_bus_error *e) {
    (void)u; (void)e;
    int id;
    const char *evname;
    sd_bus_message_enter_container(m, 'a', "(isvu)");
    while (sd_bus_message_enter_container(m, 'r', "isvu") > 0) {
        sd_bus_message_read(m, "is", &id, &evname);
        handle_click(id, evname);
        sd_bus_message_skip(m, "vu");
        sd_bus_message_exit_container(m);
    }
    return sd_bus_reply_method_return(m, "ai", 0);
}

static int m_abouttoshow(sd_bus_message *m, void *u, sd_bus_error *e) {
    (void)u; (void)e;
    uint32_t rev = revision;
    refresh(); /* garante valores frescos ao abrir o menu */
    return sd_bus_reply_method_return(m, "b", rev != revision);
}

static int m_abouttoshowgroup(sd_bus_message *m, void *u, sd_bus_error *e) {
    (void)u; (void)e;
    refresh();
    return sd_bus_reply_method_return(m, "aiai", 0, 0);
}

static int p_version(sd_bus *b, const char *p, const char *i, const char *prop,
                     sd_bus_message *r, void *u, sd_bus_error *e) {
    (void)b; (void)p; (void)i; (void)prop; (void)u; (void)e;
    return sd_bus_message_append(r, "u", 3);
}
static int p_menu_str(sd_bus *b, const char *p, const char *i, const char *prop,
                      sd_bus_message *r, void *u, sd_bus_error *e) {
    (void)b; (void)p; (void)i; (void)u; (void)e;
    return sd_bus_message_append(r, "s", !strcmp(prop, "TextDirection") ? "ltr" : "normal");
}
static int p_empty_as(sd_bus *b, const char *p, const char *i, const char *prop,
                      sd_bus_message *r, void *u, sd_bus_error *e) {
    (void)b; (void)p; (void)i; (void)prop; (void)u; (void)e;
    return sd_bus_message_append(r, "as", 0);
}

static const sd_bus_vtable menu_vt[] = {
    SD_BUS_VTABLE_START(0),
    SD_BUS_METHOD("GetLayout", "iias", "u(ia{sv}av)", m_getlayout, SD_BUS_VTABLE_UNPRIVILEGED),
    SD_BUS_METHOD("GetGroupProperties", "aias", "a(ia{sv})", m_groupprops, SD_BUS_VTABLE_UNPRIVILEGED),
    SD_BUS_METHOD("GetProperty", "is", "v", m_getprop, SD_BUS_VTABLE_UNPRIVILEGED),
    SD_BUS_METHOD("Event", "isvu", "", m_event, SD_BUS_VTABLE_UNPRIVILEGED),
    SD_BUS_METHOD("EventGroup", "a(isvu)", "ai", m_eventgroup, SD_BUS_VTABLE_UNPRIVILEGED),
    SD_BUS_METHOD("AboutToShow", "i", "b", m_abouttoshow, SD_BUS_VTABLE_UNPRIVILEGED),
    SD_BUS_METHOD("AboutToShowGroup", "ai", "aiai", m_abouttoshowgroup, SD_BUS_VTABLE_UNPRIVILEGED),
    SD_BUS_PROPERTY("Version", "u", p_version, 0, SD_BUS_VTABLE_PROPERTY_CONST),
    SD_BUS_PROPERTY("TextDirection", "s", p_menu_str, 0, SD_BUS_VTABLE_PROPERTY_CONST),
    SD_BUS_PROPERTY("Status", "s", p_menu_str, 0, SD_BUS_VTABLE_PROPERTY_CONST),
    SD_BUS_PROPERTY("IconThemePath", "as", p_empty_as, 0, SD_BUS_VTABLE_PROPERTY_CONST),
    SD_BUS_SIGNAL("LayoutUpdated", "ui", 0),
    SD_BUS_SIGNAL("ItemsPropertiesUpdated", "a(ia{sv})a(ias)", 0),
    SD_BUS_VTABLE_END
};

/* ---------- registro na bandeja ---------- */

static void register_item(void) {
    sd_bus_call_method_async(usr_bus, NULL, WATCHER, "/StatusNotifierWatcher", WATCHER,
                             "RegisterStatusNotifierItem", NULL, NULL, "s", svc_name);
}

/* re-registra se o painel/bandeja reiniciar */
static int on_owner_changed(sd_bus_message *m, void *u, sd_bus_error *e) {
    (void)u; (void)e;
    const char *name, *old, *new_;
    if (sd_bus_message_read(m, "sss", &name, &old, &new_) >= 0 && new_ && *new_)
        register_item();
    return 0;
}

int main(void) {
    int r;
    if (sd_event_default(&ev) < 0 || sd_bus_open_system(&sys_bus) < 0 ||
        sd_bus_open_user(&usr_bus) < 0) {
        fprintf(stderr, "bateria-tray: falha ao conectar no D-Bus\n");
        return 1;
    }
    sd_bus_attach_event(sys_bus, ev, 0);
    sd_bus_attach_event(usr_bus, ev, 0);

    sd_bus_add_object_vtable(usr_bus, NULL, SNI_PATH, SNI_IFACE, sni_vt, NULL);
    sd_bus_add_object_vtable(usr_bus, NULL, MENU_PATH, MENU_IFACE, menu_vt, NULL);

    snprintf(svc_name, sizeof svc_name, "org.kde.StatusNotifierItem-%d-1", (int)getpid());
    if ((r = sd_bus_request_name(usr_bus, svc_name, 0)) < 0) {
        fprintf(stderr, "bateria-tray: não foi possível obter nome no D-Bus\n");
        return 1;
    }

    sd_bus_match_signal(sys_bus, NULL, UP_SVC, "/org/freedesktop/UPower", UP_SVC,
                        "DeviceAdded", on_upower, NULL);
    sd_bus_match_signal(sys_bus, NULL, UP_SVC, "/org/freedesktop/UPower", UP_SVC,
                        "DeviceRemoved", on_upower, NULL);
    sd_bus_add_match(sys_bus, NULL,
                     "type='signal',sender='" UP_SVC "',"
                     "interface='org.freedesktop.DBus.Properties',member='PropertiesChanged',"
                     "path_namespace='/org/freedesktop/UPower/devices'",
                     on_upower, NULL);
    sd_bus_add_match(usr_bus, NULL,
                     "type='signal',sender='org.freedesktop.DBus',member='NameOwnerChanged',"
                     "arg0='" WATCHER "'",
                     on_owner_changed, NULL);

    refresh();
    register_item();

    sd_event_add_signal(ev, NULL, SIGTERM | SD_EVENT_SIGNAL_PROCMASK, NULL, NULL);
    sd_event_add_signal(ev, NULL, SIGINT | SD_EVENT_SIGNAL_PROCMASK, NULL, NULL);

    r = sd_event_loop(ev);

    sd_bus_flush_close_unref(usr_bus);
    sd_bus_flush_close_unref(sys_bus);
    sd_event_unref(ev);
    return r < 0 ? 1 : 0;
}

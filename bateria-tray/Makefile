PREFIX ?= $(HOME)/.local
CFLAGS ?= -Os -Wall -Wno-format-truncation -Wno-restrict

bateria-tray: bateria-tray.c
	$(CC) $(CFLAGS) -o $@ $< -lsystemd
	strip $@

install: bateria-tray
	install -Dm755 bateria-tray $(PREFIX)/bin/bateria-tray
	sed "s#@BIN@#$(PREFIX)/bin/bateria-tray#" bateria-tray.desktop.in > bateria-tray.desktop
	install -Dm644 bateria-tray.desktop $(HOME)/.config/autostart/bateria-tray.desktop

uninstall:
	-pkill -x bateria-tray
	rm -f $(PREFIX)/bin/bateria-tray $(HOME)/.config/autostart/bateria-tray.desktop

clean:
	rm -f bateria-tray bateria-tray.desktop

.PHONY: install uninstall clean

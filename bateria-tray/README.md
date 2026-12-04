# bateria-tray

Ícone de bandeja ultraleve que mostra a bateria dos dispositivos conectados
(mouse, teclado, fones/headsets Bluetooth, controles, celular, notebook).

- Binário C de ~27 KB, ~3 MB de RAM, 0% de CPU em repouso (só acorda quando o UPower avisa uma mudança)
- Ícone = dispositivo com **menor** carga; clique para ver a lista de todos
- Notificação ao chegar em 20% (baixa) e 10% (crítica)
- Única dependência: libsystemd (já vem no sistema)

## Compilar / instalar
    make && make install            # instala em ~/.local/bin e liga o início automático
    setsid ~/.local/bin/bateria-tray &   # iniciar agora
    make uninstall

## Fones Bluetooth que não mostram bateria
Alguns headsets só reportam bateria com o recurso experimental do BlueZ:
edite `/etc/bluetooth/main.conf`, em `[General]` defina `Experimental = true`,
e rode `sudo systemctl restart bluetooth`.

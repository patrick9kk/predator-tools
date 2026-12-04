# predator-tools

Ferramentas para o notebook **Acer Predator Helios Neo 16 (PHN16-72)** no **Pop!_OS 24.04 (COSMIC)**:
ícones na barra superior, curva de ventoinha, perfis de energia e controle do RGB do teclado.

> Projeto pessoal e não oficial, sem relação com a Acer. Os comandos WMI e os caminhos de hardware
> foram feitos e testados **só no PHN16-72**. Em outro modelo podem não funcionar ou se comportar de
> outro jeito. Use por sua conta e risco.

## Botões na barra superior

Todos usam o protocolo StatusNotifierItem e aparecem na área de status do painel do COSMIC.
Clique no ícone para abrir o menu.

| Botão | O que mostra | O que faz |
|---|---|---|
| **Bateria** (`bateria-tray/`) | O dispositivo com menos carga (mouse, teclado, fones, controle, celular) | Lista todos os dispositivos e avisa ao chegar em 20% e 10%. Binário em C de ~27 KB, sem CPU em repouso |
| **Placa de vídeo** (`predator-tools/gpu-tray.py`) | Se a NVIDIA está ligada, ociosa ou em uso | Liga/desliga a NVIDIA (`system76-power`, pede reinício) e escolhe o perfil de desempenho: Automático, Bateria, Econômico, Desempenho, Máximo |
| **Temperatura** (`predator-tools/temp-tray.py`) | Temperatura média (o ícone muda de cor: frio, morno, quente) e RPM das ventoinhas | Liga/desliga a curva de ventoinha |

## Serviços do sistema

| Arquivo | Função |
|---|---|
| `predator-tools/fan-curve.py` + `fan-curve.service` | Curva de ventoinha suave e progressiva, uma por ventoinha em duas opções, escolhidas no ícone de temperatura da barra: **silenciosa** (padrão; CPU 18% até 50 °C → 23% a 60 °C → 55% a 78 °C → 100% a 95 °C; GPU 20% → 100% a 87 °C) e **equilibrada** (piso 22%/25%, um pouco mais de ar no uso leve). Também por `predator-helper fan-curve silenciosa|equilibrada`. Temperatura filtrada, sobe até 3%/s, espera 12 s antes de descer (1%/s), histerese de 3 °C. Emergência (≥ 95 °C) sobe rápido sem salto seco. No perfil silencioso, curva 5 °C mais tarde e teto de 70%. Respeita os modos do Predator Control (Curva suave, Firmware, Máximo, Manual). Ao parar, devolve o controle ao firmware |
| `predator-tools/cpu-power-limit.service` | Reaplica o perfil de desempenho no boot e ao voltar da suspensão |
| `predator-tools/predator-ac.service` + `99-predator-ac.rules` | No modo Automático, troca o perfil ao ligar ou tirar o carregador |
| `predator-control/predator-helper` | Helper root (via `pkexec`) que fala com o hardware: RGB do teclado (WMI/`acpi_call`), ventoinhas, perfis de energia. Guarda o estado em `/etc/predator-control.json` |
| `predator-control/predator-control.py` | Janela (GTK) para RGB do teclado por zona, efeitos e ventoinhas |

## Instalação

A ordem importa: o `predator-control` instala o helper que os outros usam.

```bash
sudo predator-control/install.sh      # helper, painel, regra polkit, restauração no boot
predator-tools/instalar.sh            # curva de ventoinha, perfis, ícones de GPU e temperatura
cd bateria-tray && make && make install && setsid ~/.local/bin/bateria-tray &
```

Os ícones de GPU e temperatura iniciam sozinhos no próximo login (`~/.config/autostart`).

Dependências: `python3-dbus`, `zenity`, `acpi-call-dkms` e `libsystemd-dev` (para compilar o `bateria-tray`).
Os instaladores instalam as três primeiras.

**Segurança:** a regra polkit permite que o usuário com sessão ativa rode o `predator-helper` como
root **sem senha**. Assim os menus respondem na hora, mas qualquer programa da sua sessão também
consegue chamar o helper. Para pedir senha, troque `allow_active` para `auth_admin` em
`/usr/share/polkit-1/actions/local.predator-control.policy`.

## Desinstalação

```bash
sudo predator-control/uninstall.sh
cd bateria-tray && make uninstall
```

## Diagnóstico

`predator-control/diag-teclado.sh` e `diag-static.sh` testam as chamadas WMI do LED do teclado
(rode com `sudo`).

## Licença

MIT. Veja [LICENSE](LICENSE).

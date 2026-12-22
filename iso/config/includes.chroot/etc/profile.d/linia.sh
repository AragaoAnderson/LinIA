# shellcheck shell=sh
# Abre a tela inicial apenas no primeiro terminal.
if [ "$(tty)" = "/dev/tty1" ] && [ "$(id -un)" = "linia" ]; then
    exec /usr/local/bin/linia-inicio
fi

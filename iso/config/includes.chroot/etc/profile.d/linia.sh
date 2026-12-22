# shellcheck shell=sh
# Abre a interface apenas no primeiro terminal.
if [ "$(tty)" = "/dev/tty1" ] && [ "$(id -un)" = "linia" ]; then
    exec /usr/local/bin/linia-sessao
fi

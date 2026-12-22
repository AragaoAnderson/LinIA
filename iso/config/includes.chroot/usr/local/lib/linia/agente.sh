#!/bin/sh
# Abre um chaveiro só na memória, exigido pelo Antigravity, e inicia o serviço.
echo | gnome-keyring-daemon --unlock --components=secrets >/dev/null 2>&1 || true
exec /usr/local/lib/linia/agente.py

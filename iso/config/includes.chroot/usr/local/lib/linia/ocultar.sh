#!/bin/sh
# Na oficina Linux, tira do alcance da IA os volumes que só têm dados pessoais (/home
# separado, disco D:) e os discos de máquinas virtuais do Proxmox.
#
# Uso: ocultar.sh ocultar | mostrar | lista
OCULTAS=/run/linia-ocultas
VISTAS=/run/linia-vistas
VER=/run/linia-ver
touch "$OCULTAS" "$VISTAS"

so_dados() {
    achou=1
    for caminho in "$1"/* "$1"/.[!.]*; do
        [ -e "$caminho" ] || continue
        nome=$(basename "$caminho" | tr '[:upper:]' '[:lower:]')
        case "$nome" in
            lost+found | "system volume information") ;;
            etc | usr | var | bin | lib | log | cache | boot | grub | grub2 | loader | efi | vmlinuz* | initr* | root | @ | @rootfs) return 1 ;;
            journal | syslog | messages | dpkg.log) return 1 ;;
            windows | recovery | bootmgr | bootnxt | "\$winreagent") return 1 ;;
            *) achou=0 ;;
        esac
    done
    return $achou
}

# Guarda "nome dispositivo número" e apaga o dispositivo. Os atalhos em /dev/mapper continuam.
fechar() {
    dispositivo=$(readlink -f "$1")
    [ -b "$dispositivo" ] || return 0
    grep -qxF "$1 $dispositivo $2" "$OCULTAS" || echo "$1 $dispositivo $2" >> "$OCULTAS"
    rm -f "$dispositivo"
}

ocultar() {
    existentes=$(lsblk -nrpo NAME,MAJ:MIN)
    while read -r nome dispositivo numero; do
        # Um volume religado volta a aparecer. O número pode ter passado para outro volume.
        if [ -b "$dispositivo" ] && echo "$existentes" | grep -qxF "$nome $numero"; then rm -f "$dispositivo"; fi
    done < "$OCULTAS"
    for item in $(lsblk -nrpo NAME,MAJ:MIN,TYPE | awk '$3 == "lvm" && $1 ~ /-(vm|base)--[0-9]+--/ { print $1 "|" $2 }' | sort -u); do
        fechar "${item%|*}" "${item#*|}"
    done
    for item in $(lsblk -nrpo NAME,FSTYPE,MAJ:MIN | awk '$2 ~ /^(ext[234]|xfs|btrfs|f2fs|ntfs|vfat|exfat)$/ { print $1 "|" $2 "|" $3 }' | sort -u); do
        disco=${item%%|*}
        tipo=${item#*|}
        tipo=${tipo%|*}
        if [ ! -b "$disco" ] || grep -qxF "$item" "$VISTAS" || findmnt -n "$disco" > /dev/null; then continue; fi
        case "$tipo" in
            ext*) opcoes=ro,noload ;;
            xfs) opcoes=ro,norecovery,nouuid ;;
            *) opcoes=ro ;;
        esac
        [ "$tipo" != ntfs ] || tipo=ntfs3
        mkdir -p "$VER"
        /usr/bin/mount -t "$tipo" -o "$opcoes" "$disco" "$VER" 2> /dev/null || continue
        echo "$item" >> "$VISTAS"
        if so_dados "$VER"; then fechar "$disco" "${item##*|}"; fi
        /usr/bin/umount "$VER"
    done
}

mostrar() {
    while read -r _ dispositivo numero; do
        [ -b "$dispositivo" ] || mknod "$dispositivo" b "${numero%:*}" "${numero#*:}"
    done < "$OCULTAS"
    : > "$OCULTAS"
}

case "$1" in
    ocultar | mostrar) "$1" ;;
    lista) cut -d' ' -f1 "$OCULTAS" | sort -u | tr '\n' ' ' | sed 's/ $//' ;;
esac

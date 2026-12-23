#!/bin/sh
# Na oficina Linux, tira do alcance da IA os volumes que só têm dados pessoais (/home
# separado, disco D:) e os discos de máquinas virtuais do Proxmox.
#
# Uso: ocultar.sh ligar | ocultar | mostrar | lista
OCULTAS=/run/linia-ocultas
VISTAS=/run/linia-vistas
VER=/run/linia-ver
ZFS=/run/linia-zfs
touch "$OCULTAS" "$VISTAS" "$ZFS"

# RAID, LVM e ZFS precisam estar prontos antes do primeiro comando da IA, para que os
# volumes pessoais já estejam fechados. O RAID só passa a gravar se algo for alterado.
ligar() {
    modprobe md_mod 2> /dev/null
    echo 1 > /sys/module/md_mod/parameters/start_ro
    timeout 60 mdadm --assemble --scan --config=/dev/null
    timeout 90 vgchange -ay
    udevadm settle --timeout=20
    # O ZFS é bloqueado em /etc/modprobe.d para o pendrive. Aqui, os discos são cópias.
    if lsblk -nro FSTYPE | grep -q zfs_member; then modprobe --ignore-install zfs; fi
} > /dev/null 2>&1

so_dados() {
    achou=1
    for caminho in "$1"/* "$1"/.[!.]*; do
        [ -e "$caminho" ] || continue
        nome=$(basename "$caminho" | tr '[:upper:]' '[:lower:]')
        case "$nome" in
            lost+found | "system volume information") ;;
            root | boot) [ "$(basename "$caminho")" = "$nome" ] && return 1 ;; # ROOT e BOOT são do ZFS
            etc | usr | var | bin | lib | log | cache | grub | grub2 | loader | efi | vmlinuz* | initr* | @ | @rootfs) return 1 ;;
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
    # No ZFS do Proxmox, os volumes em bloco são discos de máquinas virtuais.
    for item in $(lsblk -nrpo NAME,MAJ:MIN | awk '$1 ~ /^\/dev\/zd[0-9]/ { print $1 "|" $2 }' | sort -u); do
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

# Os volumes do ZFS não têm um dispositivo próprio para esconder. Os pessoais são desmontados.
zfs() {
    findmnt -nrt zfs -o SOURCE,TARGET | tac | while read -r volume pasta; do
        case "/$volume/" in
            */home/* | */Users/* | */USERDATA/* | */subvol-[0-9]* | */basevol-[0-9]*) ;;
            */ROOT/*) continue ;;
            *)
                case "$pasta/" in */usr/* | */var/* | */opt/* | */boot/* | */etc/*) continue ;; esac
                so_dados "$pasta" || continue
                ;;
        esac
        /usr/bin/umount "$pasta" 2> /dev/null || continue
        grep -qxF "$volume" "$ZFS" || echo "$volume" >> "$ZFS"
    done
}

mostrar() {
    while read -r _ dispositivo numero; do
        [ -b "$dispositivo" ] || mknod "$dispositivo" b "${numero%:*}" "${numero#*:}"
    done < "$OCULTAS"
    : > "$OCULTAS"
    : > "$ZFS"
}

case "$1" in
    ligar | mostrar) "$1" ;;
    ocultar) ocultar; zfs ;;
    lista) cut -d' ' -f1 "$OCULTAS" "$ZFS" | sort -u | tr '\n' ' ' | sed 's/ $//' ;;
esac

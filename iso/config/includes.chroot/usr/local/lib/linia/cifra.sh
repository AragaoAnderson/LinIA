#!/bin/sh
# Na oficina Linux, reconhece e abre volumes com BitLocker ou LUKS. Só o LinIA chama: a IA
# não vê a chave. Entrada: uma linha de cabeçalho, o dispositivo e, sem quebra no fim, a chave.
#
# Uso: cifra.sh ver | abrir
# Saída: 2 = chave errada, 3 = falta memória, 4 = não é um volume que saiba abrir
read -r _
read -r dispositivo
[ -b "$dispositivo" ] || exit 4
case "$(blkid -p -o value -s TYPE "$dispositivo")" in
    BitLocker) tipo=bitlocker ;;
    crypto_LUKS) tipo=luks ;;
    *) exit 4 ;;
esac

# O LUKS2 pode exigir 1 GB de memória só para conferir a senha.
exige() {
    cryptsetup luksDump "$dispositivo" | awk '$1 == "Memory:" && $2 > m { m = $2 } END { print m + 0 }'
}

if [ "$1" = ver ]; then
    echo "tipo=$tipo"
    echo "bytes=$(blockdev --getsize64 "$dispositivo")"
    # Com mais de um disco, sda e sdb podem trocar de lugar quando a oficina religa.
    fixo=/dev/disk/by-uuid/$(blkid -p -o value -s UUID "$dispositivo")
    [ "$(readlink -f "$fixo")" != "$(readlink -f "$dispositivo")" ] || echo "fixo=$fixo"
    if [ "$tipo" = luks ]; then
        echo "exige=$(exige)"
        exit 0
    fi
    dados=$(cryptsetup bitlkDump "$dispositivo" 2> /dev/null) || exit 4
    # O começo deste código aparece ao lado da chave na conta da Microsoft.
    echo "$dados" | awk '/GUID:/ { guid = $2 } /recovery passphrase/ { print "codigo=" toupper(substr(guid, 1, 8)); exit }'
    exit 0
fi

# O sistema instalado procura o volume pelo nome que está no crypttab dele. Com outro nome, o
# initramfs recriado na oficina não pediria a senha, e o computador não ligaria.
nome_original() {
    uuid=$(blkid -p -o value -s UUID "$dispositivo")
    parte=$(blkid -p -o value -s PART_ENTRY_UUID "$dispositivo")
    ver=/run/linia-cifra
    mkdir -p "$ver"
    for item in $(lsblk -nrpo NAME,FSTYPE "/dev/mapper/$nome" | awk '$2 ~ /^(ext4|xfs|btrfs)$/ { print $1 "|" $2 }'); do
        case "$item" in
            *ext4) opcoes=ro,noload ;;
            *xfs) opcoes=ro,norecovery,nouuid ;;
            *) opcoes=ro ;;
        esac
        mount -t "${item#*|}" -o "$opcoes" "${item%|*}" "$ver" 2> /dev/null || continue
        achado=$(cat "$ver/etc/crypttab" "$ver/@/etc/crypttab" "$ver/root/etc/crypttab" "$ver/@rootfs/etc/crypttab" 2> /dev/null |
            awk -v uuid="$uuid" -v parte="$parte" -v disco="$dispositivo" '
                $1 !~ /^#/ && $1 ~ /^[A-Za-z0-9_.-]+$/ {
                    gsub(/"/, "", $2)
                    if ($2 == disco || (uuid != "" && index($2, uuid)) || (parte != "" && index($2, parte))) { print $1; exit }
                }')
        umount "$ver"
        [ -z "$achado" ] || break
    done
    echo "$achado"
}

nome=$(lsblk -nro NAME,TYPE "$dispositivo" | awk '$2 == "crypt" { print $1; exit }')
if [ -z "$nome" ]; then
    nome=linia-$(basename "$(readlink -f "$dispositivo")")
    if [ "$tipo" = luks ]; then
        livre=$(awk '$1 == "MemAvailable:" { print $2 }' /proc/meminfo)
        [ "$livre" -gt $(($(exige) + 131072)) ] || exit 3
        cryptsetup open --type luks --key-file - "$dispositivo" "$nome"
    else
        # Com chave errada, a saída varia conforme as outras proteções do volume.
        cryptsetup open --type bitlk --key-file - "$dispositivo" "$nome" || { [ $? = 3 ] && exit 3; exit 2; }
    fi || exit $?
fi
udevadm settle --timeout=20
/usr/local/lib/linia/ocultar.sh ligar
if [ "$tipo" = luks ]; then
    original=$(nome_original)
    if [ -n "$original" ] && [ "$original" != "$nome" ] && dmsetup rename "$nome" "$original"; then
        nome=$original
        udevadm settle --timeout=20
    fi
fi
printf '\n%s\n' "/dev/mapper/$nome"

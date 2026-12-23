#!/bin/sh
# Roda dentro das máquinas virtuais da oficina, no Linux e no FreeBSD. Recebe
# comandos por um canal interno e devolve o resultado.

case "$(uname -s)" in
    Linux)
        PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
        mount -t proc proc /proc 2>/dev/null
        mount -t sysfs sys /sys 2>/dev/null
        mount -t devtmpfs dev /dev 2>/dev/null
        mkdir -p /dev/pts /run /tmp
        mount -t devpts devpts /dev/pts 2>/dev/null
        mount -t tmpfs tmpfs /run
        mount -t tmpfs tmpfs /tmp
        # Aqui os discos são cópias: a proteção contra gravação não se aplica.
        mkdir -p /run/udev/rules.d
        ln -s /dev/null /run/udev/rules.d/61-linia-protecao.rules
        /usr/lib/systemd/systemd-udevd --daemon
        udevadm trigger
        udevadm settle --timeout=20
        for disco in $(lsblk -nrpo NAME -e 7,11); do
            blockdev --setrw "$disco" 2>/dev/null
        done
        ip link set lo up
        ip addr add 10.0.2.15/24 dev eth0 && ip link set eth0 up && ip route add default via 10.0.2.2
        modprobe virtio_console 2>/dev/null
        rm -f /etc/resolv.conf
        echo "nameserver 10.0.2.3" > /etc/resolv.conf
        ;;
    *)
        PATH=/sbin:/bin:/usr/sbin:/usr/bin
        ifconfig em0 inet 10.0.2.15/24 up && route add default 10.0.2.2
        # No CD do FreeBSD, /etc/resolv.conf aponta para esta pasta.
        mkdir -p /tmp/bsdinstall_etc
        echo "nameserver 10.0.2.3" > /tmp/bsdinstall_etc/resolv.conf
        ;;
esac
export PATH HOME=/tmp LC_ALL=C.UTF-8
mkdir -p /mnt /tmp/w
cd /tmp || exit 1

# Pastas pessoais: fechadas até a pessoa permitir. Se a proteção não puder ser
# ligada, os comandos da IA não rodam.
PROTEGIDO=
if [ "$(uname -s)" = Linux ]; then
    mount -t securityfs securityfs /sys/kernel/security 2>/dev/null
    apparmor_parser --replace --skip-cache /usr/local/lib/linia/oficina.apparmor && PROTEGIDO=sim
else
    # O FreeBSD não tem regras que valham para o administrador. Aqui, os comandos que
    # montam discos cobrem as pastas pessoais com uma pasta vazia logo depois de montar.
    mkdir -p /tmp/w/bin
    cat > /tmp/w/bin/mount << 'FIM'
#!/bin/sh
capas=/tmp/w/capas
cobrir() {
    mount=/sbin/mount
    $mount -p | while read -r origem ponto tipo _; do
        case "$tipo" in ufs | zfs | msdosfs) ;; *) continue ;; esac
        [ "$ponto" != / ] || continue
        alvos="$ponto/home $ponto/usr/home $ponto/root"
        case "$ponto/" in */home/*) alvos=$ponto ;; esac
        case "$origem/" in */home/*) alvos=$ponto ;; esac
        if [ "$tipo" != zfs ] && so_dados "$ponto"; then alvos=$ponto; fi
        for alvo in $alvos; do
            [ -d "$alvo" ] && [ ! -L "$alvo" ] || continue
            $mount -t tmpfs -o ro,size=4096 tmpfs "$alvo" && echo "$alvo" >> $capas
        done
    done
}
so_dados() {
    achou=1
    for caminho in "$1"/* "$1"/.[!.]*; do
        [ -e "$caminho" ] || continue
        case "${caminho##*/}" in
            .snap | .sujournal | lost+found) ;;
            bin | sbin | etc | usr | var | lib | libexec | boot | cf | conf | rescue | root | [Ee][Ff][Ii] | COPYRIGHT) return 1 ;;
            *) achou=0 ;;
        esac
    done
    return $achou
}
descobrir() {
    [ -s $capas ] || return 0
    tail -r $capas | while read -r alvo; do /sbin/umount -f "$alvo"; done
    : > $capas
}
nome=${0##*/}
case "$nome" in cobrir | descobrir) $nome; exit 0 ;; esac
# Sem argumentos, só lista: não mexe nas capas.
[ $# -gt 0 ] || exec "/sbin/$nome"
descobrir
"/sbin/$nome" "$@"
codigo=$?
cobrir
exit $codigo
FIM
    chmod 755 /tmp/w/bin/mount
    for nome in umount zfs zpool bectl cobrir descobrir; do ln -f /tmp/w/bin/mount /tmp/w/bin/$nome; done
    mkdir -p /tmp/w/prova
    if mount -t tmpfs -o ro,size=4096 tmpfs /tmp/w/prova; then
        umount /tmp/w/prova && PROTEGIDO=sim
    fi
fi

# Uma partição que só tem dados (/home separado, disco D:) sai da oficina.
VISTAS=" "
OCULTAS=
so_dados() {
    achou=1
    for caminho in "$1"/* "$1"/.[!.]*; do
        [ -e "$caminho" ] || continue
        nome=$(basename "$caminho" | tr '[:upper:]' '[:lower:]')
        case "$nome" in
            lost+found | "system volume information") ;;
            etc | usr | var | bin | lib | log | cache | boot | grub | grub2 | loader | efi | vmlinuz* | initr* | root | @ | @rootfs) return 1 ;;
            windows | recovery | bootmgr | bootnxt | "\$winreagent") return 1 ;;
            *) achou=0 ;;
        esac
    done
    return $achou
}
ocultar_dados() {
    for item in $(lsblk -nrpo NAME,FSTYPE,MAJ:MIN | awk '$2 ~ /^(ext[234]|xfs|btrfs|f2fs|ntfs|vfat|exfat)$/ { print $1 "|" $2 "|" $3 }' | sort -u); do
        case "$VISTAS" in *" $item "*) continue ;; esac
        disco=${item%%|*}
        tipo=${item#*|}
        tipo=${tipo%|*}
        ! findmnt -n "$disco" > /dev/null || continue
        case "$tipo" in
            ext*) opcoes=ro,noload ;;
            xfs) opcoes=ro,norecovery,nouuid ;;
            *) opcoes=ro ;;
        esac
        [ "$tipo" != ntfs ] || tipo=ntfs3
        mkdir -p /tmp/w/ver
        mount -t "$tipo" -o "$opcoes" "$disco" /tmp/w/ver 2>/dev/null || continue
        VISTAS="$VISTAS$item "
        if so_dados /tmp/w/ver; then
            OCULTAS="$OCULTAS $disco|${item##*|}"
            rm -f "$(readlink -f "$disco")" "$disco"
        fi
        umount /tmp/w/ver
    done
}
mostrar_dados() {
    for item in $OCULTAS; do
        numero=${item#*|}
        mkdir -p "$(dirname "${item%|*}")"
        mknod "${item%|*}" b "${numero%:*}" "${numero#*:}"
    done
    OCULTAS=
}

# Entrada no descritor 3 e saída no 4.
if [ "$(uname -s)" = Linux ]; then
    until PORTA=$(ls /dev/vport*p* 2>/dev/null); do sleep 1; done
    exec 3<> "$PORTA" 4>&3
else
    mkfifo /tmp/w/entrada /tmp/w/saida.canal
    exec 3<> /tmp/w/entrada 4<> /tmp/w/saida.canal
    while :; do
        nc 10.0.2.100 7777 < /tmp/w/saida.canal > /tmp/w/entrada 3>&- 4>&-
        sleep 1
    done &
fi

echo "PRONTO" >&4
arquivo=/tmp/w/pedido
: > "$arquivo"
# Protocolo: "D <número> <tamanho> <base64>" acrescenta um trecho, e
# "X <id> <limite> <id-limite>" executa. O canal pode perder caracteres
# em um computador ocupado. Por isso, só confirma o que chegou inteiro, e o
# outro lado reenvia. "E" avisa que um pedido chegou cortado. Pedidos repetidos não são executados de novo.
proximo=0
ultimo=
while read -r tipo a b c <&3; do
    case "$tipo" in
        D)
            if [ "${#c}" != "$b" ]; then
                echo "E" >&4
                continue
            fi
            if [ "$a" = 0 ]; then
                : > "$arquivo"
                proximo=0
            fi
            if [ "$a" = "$proximo" ]; then
                printf '%s\n' "$c" >> "$arquivo"
                proximo=$((proximo + 1))
            fi
            echo "R $a" >&4
            ;;
        X)
            if [ "$c" != "$a-$b" ]; then
                echo "E" >&4
                continue
            fi
            [ "$a" != "$ultimo" ] || continue
            ultimo=$a
            echo "C $a" >&4
            base64 -d < "$arquivo" > /tmp/w/comando
            : > "$arquivo"
            # A primeira linha vem do LinIA, nunca da IA, e diz se a pessoa permitiu.
            read -r acesso < /tmp/w/comando
            : > /tmp/w/saida
            if [ "$acesso" = "# pastas pessoais: abertas" ]; then
                if [ "$(uname -s)" = Linux ]; then mostrar_dados; else /tmp/w/bin/descobrir; fi
                timeout -k 5 "$b" sh /tmp/w/comando < /dev/null > /tmp/w/saida 2>&1 3>&- 4>&-
                codigo=$?
            elif [ -z "$PROTEGIDO" ]; then
                echo "A proteção das pastas pessoais não ligou. Nenhum comando foi executado." > /tmp/w/saida
                codigo=126
            elif [ "$(uname -s)" = Linux ]; then
                ocultar_dados
                timeout -k 5 "$b" aa-exec -p linia-oficina -- sh /tmp/w/comando < /dev/null > /tmp/w/saida 2>&1 3>&- 4>&-
                codigo=$?
                [ -z "$OCULTAS" ] || echo "[Partições só com dados pessoais, fechadas:$(for i in $OCULTAS; do printf ' %s' "${i%|*}"; done)]" >> /tmp/w/saida
            else
                /tmp/w/bin/cobrir
                PATH="/tmp/w/bin:$PATH" timeout -k 5 "$b" sh /tmp/w/comando < /dev/null > /tmp/w/saida 2>&1 3>&- 4>&-
                codigo=$?
            fi
            sync
            tamanho=$(wc -c < /tmp/w/saida | tr -d ' ')
            echo "I $a" >&4
            if [ "$tamanho" -gt 40000 ]; then
                { head -c 20000 /tmp/w/saida; echo; echo "[... saída cortada ...]"; tail -c 20000 /tmp/w/saida; } | base64 >&4
            else
                base64 < /tmp/w/saida >&4
            fi
            echo "F $a $codigo $tamanho" >&4
            ;;
        S)
            sync
            cd /
            umount -a 2>/dev/null
            command -v zpool >/dev/null && zpool export -a 2>/dev/null
            sync
            echo "S" >&4
            ;;
    esac
done

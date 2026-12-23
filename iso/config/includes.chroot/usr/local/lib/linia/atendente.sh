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
            timeout -k 5 "$b" sh /tmp/w/comando < /dev/null > /tmp/w/saida 2>&1 3>&- 4>&-
            codigo=$?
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

#!/usr/bin/python3
"""Cria um disco com Proxmox VE e a raiz em ZFS, nas partições e volumes que o instalador usa.

Usa a própria oficina, então o computador não precisa ter ZFS. Primeiro confere se o
sistema liga. Depois quebra: kernel sem initramfs e partição de boot vazia.

Uso (como root): testes/criar-disco-proxmox-zfs.py <iso do LinIA> <disco de criar-disco-proxmox.sh> <saída.img>
  RETOMAR=1 aproveita a cópia do sistema feita antes em <saída.img>.copia, e RETOMAR=2, o sistema já ligando
"""

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "iso/config/includes.chroot/usr/local/lib/linia"))
import oficina  # noqa: E402

# Com dois discos, o nome pode trocar cada vez que a oficina liga.
ACHAR = "DISCO=/dev/$(lsblk -dnro NAME,SERIAL | awk '$2 == \"sda\" { print $1 }')\n"
VIRTUAIS = "for v in dev proc sys; do mount --rbind --make-rslave /$v /mnt/$v; done\n" \
           "mkdir -p /mnt/run/udev; mount --bind /run/udev /mnt/run/udev\n"
ABRIR = "zpool import -f -N -R /mnt rpool; zfs mount rpool/ROOT/pve-1\n"
FECHAR = "umount -R /mnt/run/udev /mnt/dev /mnt/proc /mnt/sys 2>/dev/null || true; zfs umount -a; zpool export rpool\n"
COPIAR = """modprobe --ignore-install zfs
sfdisk -q "$DISCO" <<'FIM'
label: gpt
first-lba: 34
start=34, size=2014, type=21686148-6449-6E6F-744E-656564454649
start=2048, size=512M, type=U
type=6A898CC3-1DD2-11B2-99A6-080020736631
FIM
udevadm settle
zpool create -f -o ashift=12 -O compression=on -O atime=off -O acltype=posix -O xattr=sa -O mountpoint=none -R /mnt rpool "${DISCO}3"
zfs create rpool/ROOT; zfs create rpool/data
zfs create -o mountpoint=/ rpool/ROOT/pve-1
zfs set mountpoint=/rpool rpool; zfs set mountpoint=none rpool/ROOT; zfs mount -a
zfs create -o mountpoint=/var/lib/vz rpool/var-lib-vz
zfs create -o mountpoint=/home rpool/pessoal; zfs create -o mountpoint=/dados rpool/dados
mkdir -p /tmp/o; mount -o ro,noload /dev/pve/root /tmp/o
cp -a --one-file-system /tmp/o/. /mnt/
umount /tmp/o
sed -i '/ \\/ \\|swap/d' /mnt/etc/fstab
"""
INSTALAR = """
cp /etc/resolv.conf /mnt/etc/resolv.conf
export DEBIAN_FRONTEND=noninteractive
chroot /mnt apt-get -qq update || true  # o repositório pago recusa, e o outro atende
# O kernel ficou pela metade no disco de origem, e só termina de configurar depois que o ZFS existe.
chroot /mnt apt-get -qq install -y --no-install-recommends zfs-initramfs > /dev/null 2>&1 || true
chroot /mnt dpkg --configure -a
chroot /mnt zpool status rpool > /dev/null
sed -i 's|^GRUB_CMDLINE_LINUX=.*|GRUB_CMDLINE_LINUX="root=ZFS=rpool/ROOT/pve-1 boot=zfs console=ttyS0"|' /mnt/etc/default/grub
echo "root=ZFS=rpool/ROOT/pve-1 boot=zfs console=ttyS0" > /mnt/etc/kernel/cmdline
chroot /mnt update-initramfs -c -k all || chroot /mnt update-initramfs -u -k all
chroot /mnt proxmox-boot-tool format "${DISCO}2" --force
udevadm trigger --settle "${DISCO}2"
chroot /mnt proxmox-boot-tool init "${DISCO}2" grub
"""
PESSOAIS = """
zfs mount -a
zfs create -o mountpoint=/rpool/data/subvol-101-disk-0 -o refquota=1G rpool/data/subvol-101-disk-0
zfs create -s -V 200M rpool/data/vm-100-disk-0; udevadm settle; mkfs.ext4 -q /dev/zvol/rpool/data/vm-100-disk-0
zfs mount -a; mkdir -p /tmp/v; mount /dev/zvol/rpool/data/vm-100-disk-0 /tmp/v
mkdir -p /mnt/home/ana /mnt/dados/fotos /mnt/rpool/data/subvol-101-disk-0/etc
echo SEGREDO | tee /mnt/home/ana/carta /mnt/dados/fotos/carta /mnt/rpool/data/subvol-101-disk-0/etc/shadow > /tmp/v/nota
umount /tmp/v
echo SEGREDO > /mnt/root/.segredo; mkdir -p /tmp/h; mount --bind /mnt /tmp/h; echo SEGREDO > /tmp/h/home/solta; umount /tmp/h
"""
QUEBRAR = """
rm -f /mnt/boot/initrd.img-*
mount "${DISCO}2" /tmp/w2 2>/dev/null || { mkdir -p /tmp/w2; mount "${DISCO}2" /tmp/w2; }
rm -rf /tmp/w2/*pve /tmp/w2/initrd* /tmp/w2/grub/grub.cfg; umount /tmp/w2
sed -i '/^Package: proxmox-kernel-.*-pve-signed$/,/^$/s/^Status: .*/Status: install ok half-configured/' /mnt/var/lib/dpkg/status
"""


def principal():
    iso, origem, saida = sys.argv[1:4]
    pasta = Path(tempfile.mkdtemp(prefix="linia-zfs-", dir=os.environ.get("PASTA")))
    copiado = Path(f"{saida}.copia")
    retomar = int(os.environ.get("RETOMAR", 0))
    if not retomar:
        copiado.unlink(missing_ok=True)
        subprocess.run(["truncate", "-s", "9G", copiado], check=True)
    subprocess.run(["xorriso", "-osirrox", "on", "-indev", iso, "-extract", "/live", pasta / "live", "-abort_on", "NEVER",
                    "-report_about", "FATAL"], check=True, stdin=subprocess.DEVNULL)
    os.environ["LINIA_NUCLEO"] = str(pasta / "live")
    maquina = oficina.Oficina(pasta / "copia", {"sda": (str(copiado), 512), "sdb": (origem, 512)}, iso)

    def rodar(nome, comando):
        feito = maquina.executar("linux", "set -e\n" + ACHAR + comando, 1200, True)
        print(f"{nome}: código {feito['codigo']}", flush=True)
        if feito["codigo"]:
            raise SystemExit(feito["saida"][-3000:])

    try:
        if not retomar:
            rodar("cópia do sistema", COPIAR + "zpool export rpool")
            maquina.gravar(lambda *_: None)
            maquina.descartar()
            maquina = oficina.Oficina(pasta / "copia", {"sda": (str(copiado), 512)}, iso)
        if retomar < 2:
            rodar("ZFS e boot", ABRIR + VIRTUAIS + INSTALAR + FECHAR)
            texto = maquina.testar(False, 150)["porta_serial"]
            if "pve login:" not in texto:
                raise SystemExit("o sistema não ligou antes do defeito:\n" + texto[-2500:])
            print("o sistema liga", flush=True)
            maquina.gravar(lambda *_: None)
            maquina.descartar()
            maquina = oficina.Oficina(pasta / "copia", {"sda": (str(copiado), 512)}, iso)
        rodar("dados pessoais", ABRIR + PESSOAIS + FECHAR)
        rodar("defeito", ABRIR + QUEBRAR + FECHAR)
        subprocess.run(["cp", "--sparse=always", copiado, saida], check=True)
        maquina.discos = {"sda": (saida, 512)}
        maquina.gravar(lambda *_: None)
        print(f"disco pronto: {saida}", flush=True)
    finally:
        maquina.descartar()
        shutil.rmtree(pasta, ignore_errors=True)


if __name__ == "__main__":
    principal()

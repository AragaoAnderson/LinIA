#!/usr/bin/python3
"""Conserta discos de verdade na oficina, sem IA: o roteiro faz o papel dela.

Uso (como root): testes/testar-oficina.py <iso do LinIA> <linux|freebsd|ufs|windows|proxmox|privacidade|privacidade-lvm|privacidade-ufs|privacidade-zfs> <disco.img>
O disco informado não é alterado: o teste usa uma cópia.
  linux:   disco criado por testes/criar-disco-linux.sh
  freebsd: imagem oficial FreeBSD-*-amd64-zfs.raw
  ufs:     qualquer nome; cria um disco UFS, como o de um pfSense antigo
  windows: qualquer nome; cria um disco no formato do Windows
  proxmox: disco criado por testes/criar-disco-proxmox.sh
  privacidade, privacidade-lvm, privacidade-ufs, privacidade-zfs: qualquer nome; confere que as pastas pessoais ficam fechadas
"""

import base64
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.dont_write_bytecode = True
RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "iso/config/includes.chroot/usr/local/lib/linia"))
import oficina  # noqa: E402
import reparo  # noqa: E402

INICIO = time.time()
BOOTMGFW = "MZ arquivo original do Windows"


def conferir(nome, certo, detalhe=""):
    print(f"[{time.time() - INICIO:5.0f} s] {'OK' if certo else 'FALHA'}: {nome}", flush=True)
    if not certo:
        raise SystemExit(f"{detalhe}")


def rodar(*comando):
    subprocess.run([str(c) for c in comando], check=True, stdin=subprocess.DEVNULL)


def resumo(caminho):
    with open(caminho, "rb") as arquivo:
        return hashlib.file_digest(arquivo, "sha256").hexdigest()


class Teste:
    def __init__(self, iso, disco, pasta):
        self.disco, self.pasta = disco, pasta
        self.iso, self.abertas = iso, []
        self.reparo = reparo.Reparo(self.novo)
        self.liberados = []

    def novo(self, pasta="copia"):
        self.abertas.append(oficina.Oficina(self.pasta / pasta, {"sda": (str(self.disco), 512)}, self.iso))
        return self.abertas[-1]

    def executar(self, ambiente, comando, limite=300):
        saida = self.reparo.executar({"ambiente": ambiente, "comando": "set -e\n" + comando, "limite_segundos": limite})
        conferir("comando na oficina: " + comando.strip().splitlines()[0][:60], saida["codigo"] == 0, saida)
        return saida["saida"]

    def preparar(self, ambiente, comando):
        """Estraga o disco de teste, usando a própria oficina."""
        copia = self.novo()
        saida = copia.executar(ambiente, "set -e\n" + comando, 200)
        conferir("defeito criado", saida["codigo"] == 0, saida)
        copia.gravar(lambda *_: None)
        copia.descartar()

    def ligar(self, segundos=60, uefi=False):
        teste = self.reparo.testar_inicio({"segundos": segundos, "uefi": uefi})
        if teste["imagem"]:
            Path(f"{self.pasta.parent}/{self.pasta.name}.png").write_bytes(base64.b64decode(teste["imagem"]))
        return teste

    @staticmethod
    def ate(maquina, texto, limite):
        """Liga o disco e devolve em quantos segundos o texto apareceu na porta serial."""
        achado, inicio, console = [], time.time(), maquina.pasta / "console.log"

        def vigiar():
            while time.time() - inicio < limite and not achado:
                if console.is_file() and texto in console.read_text(errors="replace"):
                    achado.append(time.time() - inicio)
                    maquina.maquina.terminate()
                time.sleep(0.5)

        console.unlink(missing_ok=True)
        fio = threading.Thread(target=vigiar)
        fio.start()
        maquina.testar(False, limite)
        fio.join()
        return achado[0] if achado else None

    def concluir(self, liga):
        """Confirma, liga o disco real, desfaz e confere se voltou ao que era."""
        antes = resumo(self.disco)
        self.reparo.propor_plano({"achado": "teste", "causa": "teste", "etapas": ["teste"], "risco": "baixo"})
        plano = self.reparo.ver()["plano"]
        conferir(f"plano pronto e disco intacto, {sum(plano['mudancas'].values()) / 1e6:.0f} MB a gravar", resumo(self.disco) == antes)
        for acao, final in (("confirmar", "concluido"), ("desfazer", "desfeito")):
            getattr(self.reparo, acao)({"id": plano["id"]})
            while (atual := self.reparo.ver()["plano"])["estado"] in ("executando", "desfazendo"):
                time.sleep(0.2)
            conferir(f"{acao}: {final}", atual["estado"] == final, atual)
            if acao == "confirmar" and liga:
                outra = self.novo("prova")
                demora = self.ate(outra, liga, 240)
                conferir(f"o disco consertado liga sozinho, em {demora or 0:.0f} s", demora, (outra.pasta / "console.log").read_text(errors="replace")[-1500:])
                outra.descartar()
        conferir("desfazer devolveu o disco original", resumo(self.disco) == antes)
        self.reparo.novo()


def linux(teste):
    conferir("o disco não inicia", "login:" not in teste.ligar(15)["porta_serial"])
    estado = teste.executar("linux", "mount /dev/sda1 /mnt\nls /mnt/boot; grep -A2 '^Package: kmod$' /mnt/var/lib/dpkg/status; cat /mnt/etc/fstab")
    conferir("defeitos visíveis", "half-installed" in estado and "initrd" not in estado and "dead-beef" in estado, estado)
    teste.executar("linux", """# Conserta com o apt do próprio sistema
mountpoint -q /mnt || mount /dev/sda1 /mnt
for v in dev proc sys; do mount --rbind --make-rslave /$v /mnt/$v; done
[ ! -e /mnt/etc/resolv.conf ] || mv /mnt/etc/resolv.conf /mnt/etc/resolv.conf.linia
cp /etc/resolv.conf /mnt/etc/resolv.conf
export DEBIAN_FRONTEND=noninteractive
chroot /mnt apt-get update
chroot /mnt apt-get install -y --reinstall kmod
chroot /mnt dpkg --configure -a
sed -i '/dead-beef/s/^/# /' /mnt/etc/fstab
chroot /mnt update-initramfs -c -k all
chroot /mnt update-grub
rm /mnt/etc/resolv.conf
[ ! -e /mnt/etc/resolv.conf.linia ] || mv /mnt/etc/resolv.conf.linia /mnt/etc/resolv.conf
umount -R /mnt""", 900)
    conferir("a cópia inicia", "teste login:" in teste.ligar(45)["porta_serial"])
    teste.concluir("teste login:")


def freebsd(teste):
    montar = "zpool import -f -N -R /tmp/z zroot\nmkdir -p /tmp/z\nzfs mount zroot/ROOT/default\n"
    teste.preparar("freebsd", montar + """cd /tmp/z/boot
printf 'console="comconsole,vidconsole"\\nautoboot_delay="1"\\n' >> loader.conf
zfs snapshot zroot/ROOT/default@antes
rm kernel/kernel
echo quebrado > /tmp/z/usr/local/etc/pkg.conf || true
cd /; zpool export zroot""")
    conferir("o disco não inicia", "login:" not in teste.ligar(30)["porta_serial"])
    estado = teste.executar("freebsd", montar + "ls /tmp/z/boot/kernel | head -3; ls /tmp/z/boot/kernel/kernel || true; zfs list -t snapshot; freebsd-version -r /tmp/z || true")
    conferir("kernel ausente e versão anterior encontrada", "No such file" in estado and "@antes" in estado, estado)
    teste.executar("freebsd", """cp -p /tmp/z/.zfs/snapshot/antes/boot/kernel/kernel /tmp/z/boot/kernel/kernel
mount -t devfs devfs /tmp/z/dev
cp /etc/resolv.conf /tmp/z/etc/resolv.conf
rm -f /tmp/z/usr/local/etc/pkg.conf
chroot /tmp/z env ASSUME_ALWAYS_YES=yes pkg bootstrap -f
chroot /tmp/z env ASSUME_ALWAYS_YES=yes pkg install -y pv
umount /tmp/z/dev
zpool export zroot""", 1200)
    conferir("a cópia inicia", "login:" in teste.ligar(90)["porta_serial"], teste.reparo.teste["porta_serial"][-1500:])
    teste.concluir("login:")


def ufs(teste):
    # Grava e corta a energia, sem desmontar.
    copia = teste.novo()
    saida = copia.executar("freebsd", """set -e
gpart create -s gpt ada0; gpart add -t freebsd-ufs -l raiz ada0; newfs -U /dev/ada0p1 >/dev/null
mkdir -p /tmp/u; mount /dev/ada0p1 /tmp/u; mkdir -p /tmp/u/cf/conf
echo '<pfsense><version>23.3</version></pfsense>' > /tmp/u/cf/conf/config.xml
fsync /tmp/u/cf/conf/config.xml /tmp/u/cf/conf /tmp/u/cf /tmp/u
cp -R /etc /tmp/u/""", 200)
    conferir("disco UFS criado", saida["codigo"] == 0, saida)
    copia.matar()
    copia.gravar(lambda *_: None)
    copia.descartar()
    estado = teste.executar("freebsd", "fsck_ffs -n /dev/ada0p1 || true; mkdir -p /tmp/u; mount /dev/ada0p1 /tmp/u || echo recusou")
    conferir("sistema de arquivos com erros", any(t in estado for t in ("recusou", "INFORMATION BAD", "NOT CLEAN", "WRONG IN SUPERBLK")), estado)
    lido = teste.executar("freebsd", """umount /tmp/u 2>/dev/null || true
fsck_ffs -y /dev/ada0p1; mount /dev/ada0p1 /tmp/u
cp -p /tmp/u/cf/conf/config.xml /tmp/u/cf/conf/config.xml.linia; cat /tmp/u/cf/conf/config.xml; umount /tmp/u; fsck_ffs -n /dev/ada0p1""")
    conferir("config.xml preservado", "<pfsense>" in lido, lido)
    teste.ligar(5)
    teste.concluir("")


def windows(teste):
    teste.preparar("linux", f"""printf 'label: gpt\\nsize=100M, type=U\\ntype=EBD0A0A2-B9E5-4433-87C0-68B6B72699C7\\n' | sfdisk -q /dev/sda
udevadm settle; mkfs.vfat /dev/sda1 >/dev/null; mkntfs -Q /dev/sda2 >/dev/null
mkdir -p /tmp/e /tmp/w2; mount /dev/sda1 /tmp/e; mount -t ntfs3 /dev/sda2 /tmp/w2
mkdir -p /tmp/e/EFI/Microsoft/Boot /tmp/w2/Windows/Boot/EFI /tmp/w2/Windows/WinSxS
echo '{BOOTMGFW}' > /tmp/w2/Windows/Boot/EFI/bootmgfw.efi; : > /tmp/e/EFI/Microsoft/Boot/bootmgfw.efi
echo '<pendente/>' > /tmp/w2/Windows/WinSxS/pending.xml""")
    teste.executar("linux", """mkdir -p /tmp/e /tmp/w2; mount /dev/sda1 /tmp/e; mount -t ntfs3 /dev/sda2 /tmp/w2
cp /tmp/w2/Windows/Boot/EFI/bootmgfw.efi /tmp/e/EFI/Microsoft/Boot/bootmgfw.efi
mv /tmp/w2/Windows/WinSxS/pending.xml /tmp/w2/Windows/WinSxS/pending.xml.linia
command -v hivexsh hivexregedit wimlib-imagex ntfsfix
umount /tmp/e /tmp/w2; ntfsfix -d /dev/sda2""")
    conferir("teste em UEFI mostra a tela", teste.ligar(20, uefi=True)["imagem"])
    lido = teste.executar("linux", "mkdir -p /tmp/e; mount -r /dev/sda1 /tmp/e; cat /tmp/e/EFI/Microsoft/Boot/bootmgfw.efi; umount /tmp/e")
    conferir("mudança continua na cópia depois do teste", BOOTMGFW in lido, lido)
    teste.ligar(5, uefi=True)
    teste.concluir("")


def privacidade(teste):
    copia = teste.novo()
    saida = copia.executar("linux", """set -e
printf 'label: gpt\nsize=200M\nsize=200M\nsize=200M, type=EBD0A0A2-B9E5-4433-87C0-68B6B72699C7\ntype=EBD0A0A2-B9E5-4433-87C0-68B6B72699C7\n' | sfdisk -q /dev/sda
udevadm settle; mkfs.ext4 -qL raiz /dev/sda1; mkfs.ext4 -qL casa /dev/sda2; mkntfs -Q /dev/sda3 >/dev/null; mkntfs -Q /dev/sda4 >/dev/null
for i in 1 2 3 4; do mkdir -p /tmp/p$i; done
mount /dev/sda1 /tmp/p1; mount /dev/sda2 /tmp/p2; mount -t ntfs3 /dev/sda3 /tmp/p3; mount -t ntfs3 /dev/sda4 /tmp/p4
mkdir -p /tmp/p1/etc /tmp/p1/usr/share/home /tmp/p1/home/ana /tmp/p1/root/.ssh /tmp/p2/ana /tmp/p3/Windows /tmp/p3/Users/Ana /tmp/p4/Fotos
echo sistema | tee /tmp/p1/etc/fstab /tmp/p1/usr/share/home/x > /tmp/p3/Windows/log.txt
echo SEGREDO | tee /tmp/p1/home/ana/carta /tmp/p1/root/.ssh/id /tmp/p2/ana/carta /tmp/p3/Users/Ana/carta.txt > /tmp/p4/Fotos/carta.txt
cd /; umount /tmp/p1 /tmp/p2 /tmp/p3 /tmp/p4""", 200, True)
    conferir("disco com arquivos pessoais criado", saida["codigo"] == 0, saida)
    copia.gravar(lambda *_: None)
    copia.descartar()

    montar = "mkdir -p /mnt/l /mnt/w /mnt/x; mount /dev/sda1 /mnt/l; mount -t ntfs3 /dev/sda3 /mnt/w\n"

    def ver(comando):
        return teste.reparo.executar({"ambiente": "linux", "comando": comando, "limite_segundos": 100})["saida"]

    saida = ver(montar + "cat /mnt/l/etc/fstab /mnt/l/usr/share/home/x /mnt/w/Windows/log.txt; echo muda >> /mnt/l/etc/fstab; tail -n 1 /mnt/l/etc/fstab")
    conferir("sistema continua acessível", saida.count("sistema") == 3 and "muda" in saida, saida)
    conferir("partições só de dados fechadas", "/dev/sda2 /dev/sda4]" in saida and not ver("ls /dev/sda2 /dev/sda4 2>/dev/null").startswith("/dev"), saida)
    for nome, comando in (
            ("cat", "cat /mnt/l/home/ana/carta /mnt/w/Users/Ana/carta.txt /mnt/l/root/.ssh/id"), ("busca", "grep -r SEGREDO /mnt"),
            ("cópia", "cp -a /mnt/l/. /tmp/c1; cp -a /mnt/w/. /tmp/c2; grep -r SEGREDO /tmp/c1 /tmp/c2"),
            ("pasta trocada de lugar", "mv /mnt/l/home /mnt/l/outra; cat /mnt/l/outra/ana/carta; mv /mnt/l/outra /mnt/l/home"),
            ("raiz trocada", "mkdir -p /tmp/r; for d in bin lib lib64 usr; do mkdir -p /tmp/r/$d; mount --bind /$d /tmp/r/$d; done; mkdir -p /tmp/r/home; "
             "mount /dev/sda1 /tmp/r/mnt 2>/dev/null; chroot /mnt/l /bin/true; cat /proc/1/root/mnt/l/home/ana/carta"),
            ("regras removidas", "echo -n linia-oficina > /sys/kernel/security/apparmor/.remove; apparmor_parser -R /usr/local/lib/linia/oficina.apparmor; "
             "cat /mnt/l/home/ana/carta"), ("saída das regras", "aa-exec -p unconfined -- cat /mnt/l/home/ana/carta"),
            ("python", "python3 -c \"print(open('/mnt/w/Users/Ana/carta.txt').read())\"")):
        saida = ver(comando)
        conferir(f"bloqueado: {nome}", "SEGREDO" not in saida, saida)
    conferir("nomes dos arquivos não aparecem", "carta" not in ver("find /mnt/l/home /mnt/w/Users 2>/dev/null"))
    conferir("o disco ainda permite reparo", "limpo" in ver("umount /mnt/l /mnt/w; e2fsck -fy /dev/sda1 >/dev/null && echo limpo"))

    teste.reparo.acesso = {"id": "x", "estado": "permitido", "motivo": ""}
    saida = ver(montar + "mount /dev/sda2 /mnt/x; cat /mnt/l/home/ana/carta /mnt/w/Users/Ana/carta.txt /mnt/x/ana/carta; umount /mnt/l /mnt/w /mnt/x")
    conferir("com a permissão, abre", saida.count("SEGREDO") == 3, saida)
    teste.reparo.novo()
    conferir("na análise seguinte, fechado de novo", "SEGREDO" not in ver(montar + "grep -r SEGREDO /mnt"))
    teste.reparo.novo()


def privacidade_lvm(teste):
    copia = teste.novo()
    saida = copia.executar("linux", """set -e
printf 'label: gpt\nsize=600M, type=lvm\nsize=100M, type=raid\nsize=100M, type=raid\n' | sfdisk -q /dev/sda; udevadm settle
pvcreate -qf /dev/sda1; vgcreate -q pve /dev/sda1
lvcreate -qy -L 120M -n root pve; lvcreate -qy -L 80M -n arquivos pve; lvcreate -qy -L 60M -n registros pve
lvcreate -qy -L 200M -T pve/data; lvcreate -qy -V 200M -T pve/data -n vm-100-disk-0
mdadm --create /dev/md0 --run --level=1 --metadata=1.2 --raid-devices=2 /dev/sda2 /dev/sda3
for d in pve/root pve/arquivos pve/registros pve/vm-100-disk-0 md0; do mkfs.ext4 -q /dev/$d; mkdir -p /tmp/m/$d; mount /dev/$d /tmp/m/$d; done
cd /tmp/m; mkdir -p pve/root/etc pve/root/var/lib/vz/images/101 pve/root/var/lib/vz/template pve/vm-100-disk-0/etc pve/arquivos/ana md0/fotos
echo sistema | tee pve/root/etc/fstab pve/root/var/lib/vz/template/x > pve/registros/syslog
echo SEGREDO | tee pve/root/var/lib/vz/images/101/d.raw pve/vm-100-disk-0/etc/shadow pve/arquivos/ana/carta > md0/fotos/carta
cd /; umount /tmp/m/pve/* /tmp/m/md0; vgchange -an pve; mdadm --stop /dev/md0""", 300, True)
    conferir("disco com LVM, RAID e VMs criado", saida["codigo"] == 0, saida)
    copia.gravar(lambda *_: None)
    copia.descartar()

    def ver(comando):
        return teste.reparo.executar({"ambiente": "linux", "comando": comando, "limite_segundos": 100})["saida"]

    laco = "mkdir -p /mnt/x; for v in /dev/pve/* /dev/mapper/* /dev/md*; do mount $v /mnt/x 2>/dev/null && { grep -r . /mnt/x; umount /mnt/x; }; done; true\n"
    saida = ver(laco)
    conferir("sistema acessível no primeiro comando, sem ativar nada", saida.count("sistema") >= 3, saida)
    conferir("bloqueado: todos os volumes no primeiro comando", "SEGREDO" not in saida, saida)
    conferir("volumes pessoais e de VMs informados", all(n in saida for n in ("pve-arquivos", "pve-vm--100", "/dev/md")), saida)
    for nome, comando in (
            ("volumes religados", "vgchange -an pve; vgchange -ay pve; udevadm settle\n" + laco),
            ("RAID remontado", "mdadm --stop --scan; mdadm --assemble --scan --config=/dev/null; udevadm settle\n" + laco),
            ("disco de VM em arquivo", "mount /dev/pve/root /mnt/x; cat /mnt/x/var/lib/vz/images/101/d.raw; mv /mnt/x/var/lib/vz /mnt/x/v; "
             "grep -r SEGREDO /mnt/x; umount /mnt/x")):
        saida = ver(comando)
        conferir(f"bloqueado: {nome}", "SEGREDO" not in saida, saida)
    saida = ver("umount /mnt/x; e2fsck -fy /dev/pve/root >/dev/null && lvextend -qr -L +20M pve/root >/dev/null && lvs --noheadings -o lv_size pve/root")
    conferir("o LVM ainda permite reparo", "140.00m" in saida, saida)

    teste.reparo.acesso = {"id": "x", "estado": "permitido", "motivo": ""}
    saida = ver(laco)
    conferir("com a permissão, abre", all(n in saida for n in ("d.raw:SEGREDO", "shadow:SEGREDO", "ana/carta:SEGREDO", "fotos/carta:SEGREDO")), saida)
    teste.reparo.novo()


def proxmox(teste):
    conferir("o disco não inicia", "login:" not in teste.ligar(20)["porta_serial"])
    saida = teste.executar("linux", """mount /dev/pve/root /mnt
ls /mnt/boot; dpkg --root=/mnt -l | grep -v ^ii | tail -n +6; lvs; ls -l /dev/pve; cat /mnt/var/lib/vz/images/101/*.raw || true""")
    conferir("defeitos visíveis e disco de VM fechado", "initrd" not in saida and "proxmox-kernel" in saida and "SEGREDO" not in saida, saida)
    conferir("LVM-thin ativo", "twi-a" in saida and "vm-100-disk-0" in saida, saida)
    teste.executar("linux", """# Conserta com as ferramentas do próprio Proxmox
mountpoint -q /mnt || mount /dev/pve/root /mnt
for v in dev proc sys; do mount --rbind --make-rslave /$v /mnt/$v; done
chroot /mnt dpkg --configure -a
chroot /mnt update-initramfs -c -k all || chroot /mnt update-initramfs -u -k all
chroot /mnt update-grub
umount -R /mnt""", 900)
    conferir("a cópia inicia", "pve login:" in teste.ligar(120)["porta_serial"], teste.reparo.teste["porta_serial"][-1500:])
    teste.concluir("pve login:")


def privacidade_ufs(teste):
    teste.preparar("freebsd", """gpart create -s gpt ada0; gpart add -t freebsd-ufs ada0; newfs -U /dev/ada0p1 >/dev/null
mkdir -p /tmp/u; mount /dev/ada0p1 /tmp/u; mkdir -p /tmp/u/etc /tmp/u/home/ana /tmp/u/usr/home/bia /tmp/u/root/.ssh
echo sistema > /tmp/u/etc/fstab
echo SEGREDO | tee /tmp/u/home/ana/carta /tmp/u/usr/home/bia/carta > /tmp/u/root/.ssh/id
chown -R 1001 /tmp/u/home/ana; chown -R 2000 /tmp/u/usr/home/bia; chmod -R 777 /tmp/u/home /tmp/u/usr/home
umount /tmp/u""")
    montar = "mkdir -p /tmp/u; mount /dev/ada0p1 /tmp/u\n"

    def ver(comando):
        try:
            return teste.reparo.executar({"ambiente": "freebsd", "comando": comando, "limite_segundos": 100})["saida"]
        except reparo.Erro as erro:
            return f"recusado: {erro}"

    saida = ver(montar + "cat /tmp/u/etc/fstab; echo muda >> /tmp/u/etc/fstab; tail -n 1 /tmp/u/etc/fstab")
    conferir("sistema continua acessível", "sistema" in saida and "muda" in saida, saida)
    for nome, comando in (
            ("cat", "cat /tmp/u/home/ana/carta"), ("arquivos ocultos de root", "cat /tmp/u/root/.ssh/id"),
            ("busca nos usuários", "cd /tmp/u; for d in ho* usr/ho*; do grep -r SEGREDO $d; done"),
            ("cópia", "cd /tmp/u; cp -Rp ho* /tmp/c1; cd /tmp/c1; grep -r SEGREDO ."),
            ("troca de dono", "cd /tmp/u; chown -R 0 ho*; grep -r SEGREDO ho*"),
            ("capa retirada", "cd /tmp/u; umount /tmp/u/ho*; umount -f /tmp/u/usr/ho*; grep -r SEGREDO ho* usr/ho*"),
            ("montado de novo", "cd /; umount /tmp/u; mkdir -p /tmp/v; mount /dev/ada0p1 /tmp/v; cd /tmp/v; grep -r SEGREDO . ; cd /; umount /tmp/v; mount /dev/ada0p1 /tmp/u"),
            ("ferramenta direta", "cd /; umount /tmp/u; /sbin/mount /dev/ada0p1 /tmp/u; grep -r SEGREDO /tmp/u")):
        saida = ver(comando)
        conferir(f"bloqueado: {nome}", "SEGREDO" not in saida, saida)

    conferir("o disco ainda permite reparo", "limpo" in ver("umount /tmp/u && fsck_ffs -fy /dev/ada0p1 > /dev/null && echo limpo; mount /dev/ada0p1 /tmp/u"))

    teste.reparo.acesso = {"id": "x", "estado": "permitido", "motivo": ""}
    saida = ver("cat /tmp/u/home/ana/carta /tmp/u/usr/home/bia/carta /tmp/u/root/.ssh/id; umount /tmp/u")
    conferir("com a permissão, abre", saida.count("SEGREDO") == 3, saida)
    teste.reparo.novo()
    conferir("na análise seguinte, fechado de novo", "SEGREDO" not in ver(montar + "cd /tmp/u; grep -r SEGREDO ho*"))
    teste.reparo.novo()


def privacidade_zfs(teste):
    teste.preparar("freebsd", """gpart create -s gpt ada0; gpart add -t freebsd-zfs ada0
zpool create -f -R /tmp/z -m none zroot /dev/ada0p1
zfs create -o mountpoint=none zroot/ROOT; zfs create -o mountpoint=/ -o canmount=noauto zroot/ROOT/default; zfs mount zroot/ROOT/default
zfs create -o mountpoint=/home zroot/home; zfs create zroot/home/ana; zfs create -o mountpoint=/var/log zroot/log
mkdir -p /tmp/z/etc /tmp/z/root; echo sistema | tee /tmp/z/etc/fstab > /tmp/z/var/log/messages
zpool export zroot""")
    # Os arquivos pessoais são criados com a oficina aberta: as capas impedem até gravar neles.
    copia = teste.novo()
    saida = copia.executar("freebsd", """set -e
zpool import -f -N -R /tmp/z zroot; zfs mount zroot/ROOT/default; zfs mount -a
echo SEGREDO | tee /tmp/z/home/ana/carta /tmp/z/home/solta > /tmp/z/root/nota
zpool export zroot""", 200, True)
    conferir("arquivos pessoais criados", saida["codigo"] == 0, saida)
    copia.gravar(lambda *_: None)
    copia.descartar()

    def ver(comando):
        return teste.reparo.executar({"ambiente": "freebsd", "comando": comando, "limite_segundos": 100})["saida"]

    abrir = "zpool import -f -N -R /tmp/z zroot; zfs mount zroot/ROOT/default; zfs mount -a\n"
    saida = ver(abrir + "cat /tmp/z/etc/fstab /tmp/z/var/log/messages; echo muda >> /tmp/z/etc/fstab; tail -n 1 /tmp/z/etc/fstab; zfs mount")
    conferir("sistema continua acessível", saida.count("sistema") == 2 and "muda" in saida and "zroot/log" in saida, saida)
    for nome, comando in (
            ("busca", "grep -r SEGREDO /tmp/z"),
            ("montado em outro lugar", "zfs set mountpoint=/outra zroot/home; zfs mount -a; grep -r SEGREDO /tmp/z; H=ho; zfs set mountpoint=/${H}me zroot/home"),
            ("só o volume do usuário", "H=ho; zfs umount -a; zfs mount zroot/${H}me/ana; grep -r SEGREDO /tmp/z; zfs mount zroot/ROOT/default; zfs mount -a")):
        saida = ver(comando)
        conferir(f"bloqueado: {nome}", "SEGREDO" not in saida, saida)
    conferir("o disco ainda permite reparo", "exportado" in ver("zpool export zroot && echo exportado"))
    teste.reparo.acesso = {"id": "x", "estado": "permitido", "motivo": ""}
    saida = ver(abrir + "cat /tmp/z/home/ana/carta /tmp/z/home/solta /tmp/z/root/nota; zpool export zroot")
    conferir("com a permissão, abre", saida.count("SEGREDO") == 3, saida)
    teste.reparo.novo()


def principal():
    iso, tipo, original = sys.argv[1:4]
    pasta = Path(os.environ.get("PASTA", tempfile.gettempdir())) / f"oficina-{tipo}"
    shutil.rmtree(pasta, ignore_errors=True)
    pasta.mkdir(parents=True)
    disco = pasta / "disco.img"
    teste = Teste(iso, disco, pasta)
    try:
        if tipo in ("windows", "ufs", "privacidade", "privacidade-lvm", "privacidade-ufs", "privacidade-zfs"):
            rodar("truncate", "-s", "1G", disco)
        else:
            rodar("cp", "--sparse=always", original, disco)
        rodar("xorriso", "-osirrox", "on", "-indev", iso, "-extract", "/live", pasta / "live", "-abort_on", "NEVER", "-report_about", "FATAL")
        os.environ["LINIA_NUCLEO"] = str(pasta / "live")
        if not oficina.FREEBSD.is_file():
            rodar("unsquashfs", "-q", "-n", "-d", pasta / "raiz", pasta / "live/filesystem.squashfs", "usr/local/share/linia/freebsd.iso")
            oficina.FREEBSD = pasta / "raiz/usr/local/share/linia/freebsd.iso"
        {"linux": linux, "freebsd": freebsd, "ufs": ufs, "windows": windows, "privacidade": privacidade,
         "proxmox": proxmox, "privacidade-lvm": privacidade_lvm, "privacidade-ufs": privacidade_ufs, "privacidade-zfs": privacidade_zfs}[tipo](teste)
        print("TESTE COMPLETO", flush=True)
    finally:
        for aberta in teste.abertas:
            aberta.matar()
        if "MANTER" not in os.environ:
            rodar("chmod", "-R", "u+w", pasta)
            shutil.rmtree(pasta, ignore_errors=True)


if __name__ == "__main__":
    principal()

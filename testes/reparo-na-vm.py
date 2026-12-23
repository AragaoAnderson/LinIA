"""Roda como root dentro da ISO, em uma máquina virtual. Faz o papel da IA e o
da pessoa, cada um com o próprio usuário. Chamado por testes/testar-permissoes.sh."""

import json
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, "/usr/local/lib/linia")
IA, TELA = "/run/linia-reparo/ia.sock", "/run/linia-reparo/tela.sock"


def rodar(*comando, certo=True):
    saida = subprocess.run(comando, capture_output=True, text=True, check=False)
    if certo and saida.returncode:
        raise SystemExit(f"FALHA: {comando}: {saida.stderr}")
    return saida


def pedir(usuario, canal, metodo, **dados):
    codigo = ("import sys,json;sys.path.insert(0,'/usr/local/lib/linia');import canal;"
              "print(json.dumps(canal.pedir(sys.argv[1],sys.argv[2],json.loads(sys.argv[3]))))")
    saida = rodar("runuser", "-u", usuario, "--", "python3", "-c", codigo, canal, metodo, json.dumps(dados), certo=False)
    return json.loads(saida.stdout) if saida.returncode == 0 else {"erro": saida.stderr.strip().splitlines()[-1]}


def conferir(nome, certo, detalhe=""):
    print(f"{'OK' if certo else 'FALHA'}: {nome} {'' if certo else detalhe}", flush=True)
    if not certo:
        raise SystemExit(1)


def principal():
    # Cria o usuário "linia". No boot normal, isso acontece sozinho.
    rodar("systemctl", "start", "live-config")
    rodar("systemctl", "start", "linia-reparo", "linia-agente")
    for _ in range(50):
        if Path(TELA).exists() and Path("/run/linia-agente/tela.sock").exists():
            break
        time.sleep(0.2)
    conferir("serviços iniciados", Path("/run/linia-agente/tela.sock").exists())
    estado = pedir("linia", "/run/linia-agente/tela.sock", "ver")
    conferir("agente responde à tela", estado.get("fase") == "parado", estado)

    for nome, usuario, canal, metodo in (
            ("IA não acessa o canal da tela", "linia-ia", TELA, "ver"), ("tela não se passa pela IA", "linia", IA, "inventario"),
            ("IA não confirma pelo próprio canal", "linia-ia", IA, "confirmar")):
        conferir(nome, "erro" in pedir(usuario, canal, metodo))

    # O mesmo pedido, pela interface: vale para a pessoa e não para a IA.
    servico = subprocess.Popen(["runuser", "-u", "linia", "--", "env", "XDG_RUNTIME_DIR=/tmp", "/usr/local/lib/linia/servico.py"])
    time.sleep(3)
    for usuario, codigo in (("linia", "200"), ("linia-ia", "404")):
        saida = rodar("runuser", "-u", usuario, "--", "curl", "-s", "-o", "/dev/null", "-w", "%{http_code}",
                      "-H", "X-LinIA: 1", "http://127.0.0.1:8377/api/plano", certo=False).stdout
        conferir(f"interface responde {codigo} para {usuario}", saida == codigo, saida)

    disco = next(d["disco"] for d in pedir("linia-ia", IA, "inventario")["discos"] if d["gb"] > 1)
    real = f"/dev/{disco}"
    conferir("disco protegido pelo kernel", rodar("blockdev", "--getro", real).stdout.strip() == "1")
    for usuario in ("linia-ia", "linia", "linia-oficina"):
        conferir(f"{usuario} não lê o disco real", rodar("runuser", "-u", usuario, "--", "head", "-c1", real, certo=False).returncode)
    antes = rodar("sha256sum", real).stdout

    saida = pedir("linia-ia", IA, "executar", ambiente="linux", limite_segundos=200, comando=(
        f"mount /dev/disk/by-id/ata-QEMU_HARDDISK_{disco}-part1 /mnt && echo linia > /mnt/etc/prova && cat /mnt/etc/shadow | head -2;"
        "echo 'root:$6$abcd$efgh:1::'; curl -s -m 5 -o /dev/null -w 'interface=%{http_code}' http://10.0.2.2:8377/; umount /mnt"))
    conferir("oficina abre dentro da ISO", saida.get("codigo") == 0, saida)
    conferir("oficina não alcança a interface", servico.poll() is None and "interface=000" in saida["saida"], saida)
    servico.terminate()
    conferir("senhas escondidas", "$6$" not in saida["saida"] and "[senha removida]" in saida["saida"], saida)
    teste = pedir("linia-ia", IA, "testar_inicio", segundos=10, uefi=False)
    conferir("teste devolve a tela", teste.get("imagem"), teste)
    plano = pedir("linia-ia", IA, "propor_plano", achado="a", causa="b", etapas=["c"], risco="baixo")
    conferir("plano registrado", plano.get("registrado"), plano)
    conferir("disco real intacto antes da confirmação", rodar("sha256sum", real).stdout == antes)

    atual = pedir("linia", TELA, "ver")["plano"]
    for acao, final in (("confirmar", "concluido"), ("desfazer", "desfeito")):
        conferir(f"IA não consegue {acao}", "erro" in pedir("linia-ia", IA, acao, id=atual["id"]))
        pedir("linia", TELA, acao, id=atual["id"])
        fim = time.time() + 200
        while (atual := pedir("linia", TELA, "ver")["plano"])["estado"] in ("executando", "desfazendo") and time.time() < fim:
            time.sleep(1)
        conferir(f"pessoa consegue {acao}", atual["estado"] == final, atual)
        rodar("blockdev", "--flushbufs", real)
        conferir("disco real mudou" if final == "concluido" else "disco real voltou ao original",
                 (rodar("sha256sum", real).stdout == antes) == (final == "desfeito"))
    conferir("disco protegido de novo", rodar("blockdev", "--getro", real).stdout.strip() == "1")

    # RAID do computador: nem o boot nem um disco que aparece depois podem montá-lo.
    raid = next(d["disco"] for d in json.loads(rodar("lsblk", "--json", "-b", "-d", "-o", "NAME,SIZE").stdout.replace('"name"', '"disco"'))
                ["blockdevices"] if d["size"] == 64 * 1024 * 1024)
    rodar("blockdev", "--setrw", f"/dev/{raid}")
    rodar("mdadm", "--create", "/dev/md9", "--run", "--level=1", "--raid-devices=2", f"/dev/{raid}", "missing")
    rodar("mdadm", "--stop", "/dev/md9")
    rodar("udevadm", "trigger", "--action=add", "--settle", f"/dev/{raid}")
    conferir("RAID não é montado sozinho", "md" not in rodar("cat", "/proc/mdstat").stdout.split("\n", 1)[1], rodar("cat", "/proc/mdstat").stdout)
    conferir("disco volta a ficar protegido ao aparecer", rodar("blockdev", "--getro", f"/dev/{raid}").stdout.strip() == "1")
    rodar("sh", "-c", "unmkinitramfs /run/live/medium/live/initrd.img-* /tmp/inicial")
    inicial = {p.name for p in Path("/tmp/inicial").rglob("*")}
    conferir("proteção vale desde o início do boot", {"blockdev", "61-linia-protecao.rules", "vfat.ko.xz"} <= inicial, len(inicial))
    conferir("RAID e LVM desligados no início do boot", not inicial & {"64-md-raid-assembly.rules", "69-lvm.rules"}
             and not [p for nome in ("mdadm", "lvm") for p in Path("/tmp/inicial").rglob(f"sbin/{nome}")])
    print("TESTE COMPLETO", flush=True)


try:
    principal()
except BaseException as falha:
    print("FALHA:", repr(falha), rodar("journalctl", "-u", "linia-reparo", "-u", "linia-agente", "-n", "40", "--no-pager", certo=False).stdout, flush=True)
finally:
    subprocess.run(["systemctl", "poweroff", "--force"], check=False)

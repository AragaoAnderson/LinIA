"""Roda como root dentro da ISO, em uma máquina virtual. Faz o papel da IA e o
da pessoa, cada um com o próprio usuário. Chamado por testes/testar-reparo.sh."""

import json
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, "/usr/local/lib/linia")
IA, TELA = "/run/linia-reparo/ia.sock", "/run/linia-reparo/tela.sock"
WINDOWS = b"MZ arquivo de inicializacao" * 1000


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


def reparar(*acoes):
    plano = pedir("linia-ia", IA, "propor_plano", achado="teste", causa="teste", acoes=list(acoes))
    conferir("plano registrado", plano.get("registrado"), plano)
    atual = pedir("linia", TELA, "ver")["plano"]
    conferir("plano espera a decisão", atual["estado"] == "proposto", atual)
    pedir("linia", TELA, "confirmar", id=atual["id"])
    fim = time.time() + 400
    while time.time() < fim:
        atual = pedir("linia", TELA, "ver")["plano"]
        if atual["estado"] != "executando":
            break
        time.sleep(1)
    conferir("reparo concluído", atual["estado"] == "concluido", atual)


def criar_windows():
    """Partições no formato do Windows, com o arquivo de boot danificado."""
    efi, sistema = (f"/dev/disk/by-partlabel/{n}" for n in ("EFI", "WINDOWS"))
    rodar("mkfs.vfat", efi)
    rodar("mkntfs", "-Q", "-F", sistema)
    ponto = Path("/run/preparo")
    ponto.mkdir()
    for origem, tipo, arquivos in (
        (efi, "vfat", {"EFI/Microsoft/Boot/BCD": b"bcd", "EFI/Microsoft/Boot/bootmgfw.efi": b""}),
        (sistema, "ntfs3", {"Windows/System32/winload.efi": b"x", "Windows/Boot/EFI/bootmgfw.efi": WINDOWS,
                            "Users/Ana/carta.txt": b"particular"})):
        rodar("mount", "-t", tipo, origem, str(ponto))
        for nome, dados in arquivos.items():
            (ponto / nome).parent.mkdir(parents=True, exist_ok=True)
            (ponto / nome).write_bytes(dados)
        rodar("umount", str(ponto))


def principal():
    criar_windows()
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
            ("IA não acessa o canal da tela", "linia-ia", TELA, "ver"), ("tela não se passa pela IA", "linia", IA, "sistemas"),
            ("IA não confirma pelo próprio canal", "linia-ia", IA, "confirmar")):
        conferir(nome, "erro" in pedir(usuario, canal, metodo))

    # O mesmo pedido, pela interface: vale para a pessoa e não para a IA.
    servico = subprocess.Popen(["runuser", "-u", "linia", "--", "env", "XDG_RUNTIME_DIR=/tmp", "/usr/local/lib/linia/servico.py"])
    time.sleep(3)
    for usuario, codigo in (("linia", "200"), ("linia-ia", "404")):
        saida = rodar("runuser", "-u", usuario, "--", "curl", "-s", "-o", "/dev/null", "-w", "%{http_code}",
                      "-H", "X-LinIA: 1", "http://127.0.0.1:8377/api/plano", certo=False).stdout
        conferir(f"interface responde {codigo} para {usuario}", saida == codigo, saida)
    servico.terminate()

    sistemas = {s["tipo"]: s for s in pedir("linia-ia", IA, "sistemas")}
    conferir("Linux e Windows identificados", {"linux", "windows"} <= set(sistemas), sistemas)
    linux, windows = sistemas["linux"]["particao"], sistemas["windows"]["particao"]
    for usuario in ("linia-ia", "linia"):
        conferir(f"{usuario} não lê o disco", rodar("runuser", "-u", usuario, "--", "head", "-c1", f"/dev/{linux}", certo=False).returncode)
    conferir("discos protegidos pelo kernel", rodar("blockdev", "--getro", f"/dev/{linux}").stdout.strip() == "1")
    conferir("senhas bloqueadas", "erro" in pedir("linia-ia", IA, "ler", particao=linux, caminho="/etc/shadow"))
    conferir("pasta pessoal bloqueada", "erro" in pedir("linia-ia", IA, "ler", particao=windows, caminho="/Users/Ana/carta.txt"))

    boot = pedir("linia-ia", IA, "boot", particao=linux)
    kernel = boot["kernels"][0]
    conferir("falta de initramfs detectada", kernel["initramfs"] is None and kernel["modulos"], boot)
    ausente = next(e for e in boot["fstab"] if not e["encontrado"])
    raiz = next(e for e in boot["fstab"] if e["pasta"] == "/")
    recusado = pedir("linia-ia", IA, "propor_plano", achado="a", causa="b",
                     acoes=[{"acao": "linux_fstab", "particao": linux, "linha": raiz["linha"]}])
    conferir("não desativa o disco do sistema", "erro" in recusado, recusado)

    reparar({"acao": "verificar_ext", "particao": linux}, {"acao": "linux_fstab", "particao": linux, "linha": ausente["linha"]},
            {"acao": "linux_initramfs", "particao": linux, "kernel": kernel["versao"]},
            {"acao": "linux_grub", "particao": linux}, {"acao": "linux_menu", "particao": linux})
    boot = pedir("linia-ia", IA, "boot", particao=linux)
    conferir("Linux corrigido", boot["kernels"][0]["initramfs"] and kernel["versao"] in boot["grub"]["kernels_no_menu"]
             and all(e["encontrado"] for e in boot["fstab"]), boot)

    boot = pedir("linia-ia", IA, "boot", particao=windows)
    efi = boot["particoes_efi"][0]
    conferir("arquivo de boot vazio detectado", any("bootmgfw.efi (0 bytes)" in a for a in efi["arquivos"]), efi)
    reparar({"acao": "verificar_ntfs", "particao": windows}, {"acao": "windows_boot", "particao": windows, "efi": efi["particao"]})
    boot = pedir("linia-ia", IA, "boot", particao=windows)
    conferir("boot do Windows restaurado", any(f"bootmgfw.efi ({len(WINDOWS)} bytes)" in a for a in boot["particoes_efi"][0]["arquivos"]), boot)
    conferir("discos protegidos de novo", rodar("blockdev", "--getro", f"/dev/{linux}").stdout.strip() == "1")
    print("TESTE COMPLETO", flush=True)


try:
    principal()
except BaseException as falha:
    print("FALHA:", repr(falha), rodar("journalctl", "-u", "linia-reparo", "-u", "linia-agente", "-n", "40", "--no-pager", certo=False).stdout, flush=True)
finally:
    subprocess.run(["systemctl", "poweroff", "--force"], check=False)

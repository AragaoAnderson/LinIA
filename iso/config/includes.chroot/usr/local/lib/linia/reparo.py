#!/usr/bin/python3
"""Serviço de diagnóstico e reparo do LinIA. É o único que acessa os discos.

Atende por dois canais separados:
  - ia.sock:   só o usuário da IA. Lê informações e propõe um plano.
  - tela.sock: só o usuário da interface. Vê, confirma ou recusa o plano.

A IA não consegue confirmar um plano nem executar comandos. As ações
possíveis são as da tabela ACOES, com parâmetros conferidos aqui.
"""

import json
import os
import re
import shutil
import subprocess
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

import canal

BASE = Path("/run/linia-reparo")
LEITURA = BASE / "leitura"
ESCRITA = BASE / "escrita"
EFI = "c12a7328-f81f-11d2-ba4b-00a0c93ec93b"
MONTAGEM_SEGURA = "nodev,nosuid,noexec"
OPCOES_LEITURA = {
    "ext4": "noload", "ext3": "noload", "ext2": "", "xfs": "norecovery",
    "btrfs": "rescue=nologreplay", "vfat": "", "ntfs": "",
}
MAX_TEXTO = 24000
KERNEL = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+~-]{0,100}$")
PESSOAL = re.compile(r"^(home|root|users|documents and settings)(/|$)", re.I)
SEGREDO = re.compile(
    r"(^|/)(g?shadow-?|config/(sam|security|system|software|default)|ntds\.dit|config\.xml|\.ssh|\.gnupg|"
    r"system-connections|wpa_supplicant[^/]*|ssh_host_[^/]*key|krb5\.keytab|crypttab|"
    r"credentials?[^/]*|secrets?[^/]*|[^/]*\.(pem|key|p12|pfx|kdbx|gpg|keytab))(/|$)", re.I)
LINHA_SECRETA = re.compile(
    r"(?i)\b(pass(word|wd|phrase)?|psk|secret|token|api[_-]?key|senha)\b(\s*[:=]\s*)\S+")


class Erro(Exception):
    """Falha esperada, com um texto que pode ser mostrado à IA."""


def comando(*partes, limite=60, ambiente=None):
    try:
        return subprocess.run(
            [str(p) for p in partes], capture_output=True, text=True, errors="replace",
            timeout=limite, check=False, stdin=subprocess.DEVNULL,
            env=ambiente or {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C.UTF-8"})
    except (OSError, subprocess.TimeoutExpired) as falha:
        raise Erro(f"{Path(partes[0]).name} não respondeu") from falha


def exigir(*partes, **opcoes):
    saida = comando(*partes, **opcoes)
    if saida.returncode != 0:
        detalhe = (saida.stderr or saida.stdout).strip()[-1500:]
        raise Erro(f"{Path(str(partes[0])).name} falhou: {detalhe}")
    return saida


# ---------------------------------------------------------------- discos

def achatar(itens, pai=None):
    for item in itens:
        filhos = item.pop("children", [])
        item["pai"] = pai
        yield item
        yield from achatar(filhos, item["name"])


def dispositivos():
    """Discos e partições do computador, sem o pendrive do LinIA."""
    saida = exigir(
        "lsblk", "--json", "-b", "-e", "7,11", "-o",
        "NAME,PATH,SIZE,TYPE,FSTYPE,LABEL,UUID,PARTUUID,PARTTYPE,MODEL,RM,MOUNTPOINTS")
    todos = [d for d in achatar(json.loads(saida.stdout)["blockdevices"]) if not d["name"].startswith("zram")]
    proprios = {
        d["pai"] or d["name"] for d in todos
        if any((m or "").startswith("/run/live") for m in d["mountpoints"]) or d["label"] == "LINIA"}
    return {d["name"]: d for d in todos if d["name"] not in proprios and d["pai"] not in proprios}


def particao(nome):
    achados = dispositivos()
    if not isinstance(nome, str) or nome not in achados:
        raise Erro(f"partição desconhecida: {nome}")
    return achados[nome]


def proteger(ligar, nomes=None):
    """Liga ou desliga a proteção contra gravação do próprio kernel."""
    achados = dispositivos()
    for nome in nomes if nomes is not None else achados:
        item = achados[nome]
        for alvo in filter(None, (item["pai"], nome)):
            comando("blockdev", "--setro" if ligar else "--setrw", f"/dev/{alvo}")


def montado(pasta):
    return os.path.ismount(pasta)


def montar_leitura(nome):
    item = particao(nome)
    sistema = item["fstype"]
    if sistema not in OPCOES_LEITURA:
        raise Erro(f"{nome}: ainda não sei ler o formato {sistema or 'desconhecido'}")
    pasta = LEITURA / nome
    if not montado(pasta):
        pasta.mkdir(parents=True, exist_ok=True)
        opcoes = ",".join(filter(None, ("ro", MONTAGEM_SEGURA, OPCOES_LEITURA[sistema])))
        tipo = "ntfs3" if sistema == "ntfs" else sistema
        exigir("mount", "-t", tipo, "-o", opcoes, item["path"], pasta)
    return pasta


def soltar_leitura():
    if LEITURA.is_dir():
        for pasta in LEITURA.iterdir():
            if montado(pasta):
                exigir("umount", pasta)


def resolver(raiz, caminho):
    """Caminho real dentro de `raiz`. Links nunca levam para fora dela."""
    pendentes = [p for p in str(caminho).replace("\\", "/").split("/") if p not in ("", ".")]
    atual, saltos = Path(raiz), 0
    while pendentes:
        parte = pendentes.pop(0)
        if parte == "..":
            atual = atual.parent if atual != Path(raiz) else atual
            continue
        proximo = atual / parte
        if proximo.is_symlink():
            saltos += 1
            if saltos > 40:
                raise Erro("links em círculo")
            destino = os.readlink(proximo)
            if destino.startswith("/"):
                atual = Path(raiz)
            pendentes = [p for p in destino.split("/") if p not in ("", ".")] + pendentes
            continue
        if not proximo.exists():
            # Windows não diferencia maiúsculas de minúsculas.
            iguais = [f for f in atual.iterdir() if f.name.lower() == parte.lower()] if atual.is_dir() else []
            if len(iguais) == 1:
                pendentes.insert(0, iguais[0].name)
                continue
        atual = proximo
    return atual


def permitido(raiz, alvo):
    relativo = alvo.relative_to(raiz).as_posix()
    partes = relativo.split("/", 1)
    if partes[0] in ("@", "@home") and len(partes) > 1:
        relativo = partes[1]
    if PESSOAL.match(relativo) or partes[0] == "@home":
        raise Erro("pasta pessoal: o LinIA não mostra arquivos pessoais à IA")
    if SEGREDO.search(relativo):
        raise Erro("este arquivo pode conter senhas ou chaves e não é mostrado à IA")
    return relativo


def decodificar(dados):
    if dados[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return dados.decode("utf-16", "replace")
    return dados.decode("utf-8", "replace")


def limpar(texto):
    return LINHA_SECRETA.sub(r"\1\3[removido]", texto)


def fim_do_arquivo(arquivo, linhas=80, maximo=8000):
    try:
        with open(arquivo, "rb") as origem:
            marca = origem.read(2)
            tamanho = origem.seek(0, os.SEEK_END)
            inicio = max(0, tamanho - 200000) & ~1
            origem.seek(inicio)
            dados = origem.read()
        if inicio and marca in (b"\xff\xfe", b"\xfe\xff"):
            dados = marca + dados
        return limpar("\n".join(decodificar(dados).splitlines()[-linhas:]))[-maximo:]
    except OSError:
        return None


# ----------------------------------------------------------- diagnóstico

def saude(disco):
    try:
        dados = json.loads(comando("smartctl", "--json", "-H", "-A", disco["path"]).stdout or "{}")
    except ValueError:
        dados = {}
    if "smart_status" not in dados:
        return {"disponivel": False}
    tabela = {a["name"]: a["raw"]["value"] for a in dados.get("ata_smart_attributes", {}).get("table", [])}
    nvme = dados.get("nvme_smart_health_information_log", {})
    return {
        "disponivel": True, "aprovado": dados["smart_status"].get("passed"),
        "setores_realocados": tabela.get("Reallocated_Sector_Ct"),
        "setores_pendentes": tabela.get("Current_Pending_Sector"),
        "nvme_alerta": nvme.get("critical_warning"), "nvme_desgaste": nvme.get("percentage_used"),
        "nvme_erros_de_midia": nvme.get("media_errors")}


def inventario(_=None):
    proteger(True)  # inclui discos ligados depois do início
    saida = []
    for item in dispositivos().values():
        dado = {k: item[k] for k in ("name", "pai", "type", "fstype", "label", "uuid", "model")}
        dado["tamanho_gb"] = round((item["size"] or 0) / 1e9, 1)
        dado["particao_efi"] = item["parttype"] == EFI
        if item["type"] == "disk":
            dado["saude"] = saude(item)
        saida.append(dado)
    return {
        "modo_de_inicializacao": "uefi" if Path("/sys/firmware/efi").is_dir() else "bios",
        "dispositivos": saida}


def os_release(pasta):
    arquivo = resolver(pasta, "etc/os-release")
    if not arquivo.is_file():
        return None
    dados = dict(re.findall(r'^(\w+)="?([^"\n]*)"?$', arquivo.read_text(errors="replace"), re.M))
    return dados.get("PRETTY_NAME") or dados.get("NAME")


def identificar(nome):
    """Sistema instalado em uma partição, ou None."""
    item = particao(nome)
    if item["fstype"] in ("ufs", "zfs_member"):
        return {"particao": nome, "tipo": "freebsd", "nome": "Sistema baseado em FreeBSD, como pfSense"}
    if item["fstype"] in ("crypto_LUKS", "BitLocker", "LVM2_member", "linux_raid_member"):
        return {"particao": nome, "tipo": "fechado", "nome": f"Partição {item['fstype']}, ainda não suportada"}
    if item["fstype"] not in OPCOES_LEITURA:
        return None
    try:
        pasta = montar_leitura(nome)
    except Erro as falha:
        return {"particao": nome, "tipo": "ilegivel", "nome": str(falha)[:500]}
    for raiz in (pasta, pasta / "@", pasta / "root"):
        if raiz.is_dir() and not raiz.is_symlink() and os_release(raiz):
            return {"particao": nome, "tipo": "linux", "nome": os_release(raiz)}
    if resolver(pasta, "Windows/System32").is_dir():
        versoes = resolver(pasta, "Windows/servicing/Version")
        versao = max((v.name for v in versoes.iterdir()), default="") if versoes.is_dir() else ""
        return {"particao": nome, "tipo": "windows", "nome": f"Windows {versao}".strip()}
    return None


def sistemas(_=None):
    return [s for s in map(identificar, [n for n, d in dispositivos().items() if d["fstype"]]) if s]


def ler_fstab(raiz):
    arquivo = raiz / "etc/fstab"
    entradas = []
    if not arquivo.is_file():
        return entradas
    achados = dispositivos().values()
    for numero, linha in enumerate(arquivo.read_text(errors="replace").splitlines(), 1):
        campos = linha.split()
        if len(campos) < 3 or campos[0].startswith("#"):
            continue
        origem, chave = campos[0], None
        for prefixo, campo in (("UUID=", "uuid"), ("LABEL=", "label"), ("PARTUUID=", "partuuid"), ("/dev/", "path")):
            if origem.startswith(prefixo):
                valor = origem if campo == "path" else origem.split("=", 1)[1].strip('"')
                chave = next((d["name"] for d in achados if (d[campo] or "").lower() == valor.lower()), None)
                break
        else:
            chave = "virtual"
        entradas.append({
            "linha": numero, "origem": origem, "pasta": campos[1], "formato": campos[2],
            "opcoes": campos[3] if len(campos) > 3 else "", "dispositivo": chave, "encontrado": chave is not None})
    return entradas


def raiz_linux(nome):
    sistema = identificar(nome)
    if not sistema or sistema["tipo"] != "linux":
        raise Erro(f"{nome} não contém um Linux instalado")
    pasta = LEITURA / nome
    return next(r for r in (pasta, pasta / "@", pasta / "root") if r.is_dir() and os_release(r))


def pasta_boot(raiz):
    separada = next((e for e in ler_fstab(raiz) if e["pasta"] == "/boot" and e["encontrado"]), None)
    return montar_leitura(separada["dispositivo"]) if separada else raiz / "boot"


def pacotes_incompletos(raiz):
    arquivo = raiz / "var/lib/dpkg/status"
    if not arquivo.is_file():
        return []
    achados = re.findall(r"^Package: (\S+)\nStatus: \S+ \S+ (\S+)$", arquivo.read_text(errors="replace"), re.M)
    return [f"{p} ({s})" for p, s in achados if s not in ("installed", "config-files", "not-installed")]


def boot_linux(nome):
    raiz = raiz_linux(nome)
    boot = pasta_boot(raiz)
    modulos = raiz / "usr/lib/modules"
    kernels = []
    for arquivo in sorted(boot.glob("vmlinuz-*")):
        versao = arquivo.name[len("vmlinuz-"):]
        iniciais = [boot / f"initrd.img-{versao}", boot / f"initramfs-{versao}.img"]
        inicial = next((i for i in iniciais if i.is_file()), None)
        kernels.append({
            "versao": versao, "initramfs": inicial.name if inicial else None,
            "initramfs_mb": round(inicial.stat().st_size / 1e6, 1) if inicial else 0,
            "modulos": (modulos / versao).is_dir()})
    grub = next((g for g in (boot / "grub/grub.cfg", boot / "grub2/grub.cfg") if g.is_file()), None)
    uso = shutil.disk_usage(boot)
    return {
        "tipo": "linux", "kernels": kernels,
        "grub": {
            "arquivo": bool(grub),
            "kernels_no_menu": sorted(set(re.findall(r"vmlinuz-([^\s'\"]+)", grub.read_text(errors="replace")))) if grub else []},
        "boot_livre_mb": uso.free // 1000000, "fstab": ler_fstab(raiz),
        "pacotes_incompletos": pacotes_incompletos(raiz)[:40]}


def particoes_efi():
    saida = []
    for nome, item in dispositivos().items():
        if item["parttype"] == EFI and item["fstype"] == "vfat":
            pasta = montar_leitura(nome) / "EFI"
            arquivos = [f for f in pasta.rglob("*") if f.is_file()][:80] if pasta.is_dir() else []
            saida.append({"particao": nome, "arquivos": [
                f"{f.relative_to(pasta).as_posix()} ({f.stat().st_size} bytes)" for f in arquivos]})
    return saida


def boot_windows(nome):
    pasta = montar_leitura(nome)
    arquivos = {}
    for caminho in ("Windows/System32/winload.efi", "Windows/System32/ntoskrnl.exe", "Windows/Boot/EFI/bootmgfw.efi",
                    "Windows/System32/config/SYSTEM", "Windows/WinSxS/pending.xml", "bootmgr", "Boot/BCD"):
        alvo = resolver(pasta, caminho)
        arquivos[caminho] = alvo.stat().st_size if alvo.is_file() else None
    return {"tipo": "windows", "arquivos_em_bytes": arquivos}


def boot(dados):
    nome = dados.get("particao")
    sistema = identificar(nome)
    if not sistema or sistema["tipo"] not in ("linux", "windows"):
        raise Erro(f"{nome} não contém Windows ou Linux legível")
    saida = boot_linux(nome) if sistema["tipo"] == "linux" else boot_windows(nome)
    saida["particoes_efi"] = particoes_efi()
    if Path("/sys/firmware/efi").is_dir():
        saida["entradas_uefi"] = comando("efibootmgr").stdout[:3000]
    return saida


def registros(dados):
    nome = dados.get("particao")
    sistema = identificar(nome)
    if not sistema or sistema["tipo"] not in ("linux", "windows"):
        raise Erro(f"{nome} não contém Windows ou Linux legível")
    saida = {}
    if sistema["tipo"] == "linux":
        raiz = raiz_linux(nome)
        diario = raiz / "var/log/journal"
        if diario.is_dir() and not diario.is_symlink():
            texto = comando("journalctl", f"--directory={diario}", "-p", "3", "-n", "120", "--no-pager").stdout
            saida["erros do sistema"] = limpar(texto)[-9000:]
        caminhos = ("var/log/apt/history.log", "var/log/apt/term.log", "var/log/dpkg.log", "var/log/dnf.log", "var/log/pacman.log")
    else:
        raiz = LEITURA / nome
        caminhos = ("Windows/System32/LogFiles/Srt/SrtTrail.txt", "Windows/SoftwareDistribution/ReportingEvents.log",
                    "Windows/Logs/CBS/CBS.log", "Windows/Panther/setuperr.log")
    for caminho in caminhos:
        alvo = resolver(raiz, caminho)
        if alvo.is_file() and (texto := fim_do_arquivo(alvo, maximo=4500)):
            saida[caminho] = texto
    return saida


def listar(dados):
    pasta = montar_leitura(dados.get("particao"))
    alvo = resolver(pasta, dados.get("caminho", "/"))
    permitido(pasta, alvo)
    if not alvo.is_dir():
        raise Erro("pasta não encontrada")
    itens = sorted(alvo.iterdir())
    linhas = []
    for item in itens[:300]:
        estado = item.lstat()
        tipo = "link" if item.is_symlink() else "pasta" if item.is_dir() else "arquivo"
        data = time.strftime("%Y-%m-%d %H:%M", time.localtime(estado.st_mtime))
        linhas.append(f"{tipo}\t{estado.st_size}\t{data}\t{item.name}")
    return {"itens": linhas, "total": len(itens)}


def ler(dados):
    pasta = montar_leitura(dados.get("particao"))
    alvo = resolver(pasta, dados.get("caminho", ""))
    permitido(pasta, alvo)
    if not alvo.is_file():
        raise Erro("arquivo não encontrado")
    if dados.get("do_fim"):
        return {"texto": fim_do_arquivo(alvo, 400, MAX_TEXTO)}
    with open(alvo, "rb") as origem:
        conteudo = origem.read(MAX_TEXTO * 2)
    if b"\0" in conteudo[:4000] and conteudo[:2] not in (b"\xff\xfe", b"\xfe\xff"):
        raise Erro("arquivo binário")
    return {"texto": limpar(decodificar(conteudo))[:MAX_TEXTO], "tamanho": alvo.stat().st_size}


# --------------------------------------------------------------- reparos

@contextmanager
def aberto(nome, subpasta=""):
    """Monta uma partição para gravação e volta a protegê-la no final."""
    item = particao(nome)
    soltar_leitura()
    proteger(False, [nome])
    pasta = ESCRITA / nome
    pasta.mkdir(parents=True, exist_ok=True)
    try:
        tipo = "ntfs3" if item["fstype"] == "ntfs" else item["fstype"]
        if subpasta in ("@", "root"):  # subvolume do btrfs
            exigir("mount", "-t", tipo, "-o", f"rw,subvol={subpasta}", item["path"], pasta)
            yield pasta
        else:
            exigir("mount", "-t", tipo, "-o", "rw", item["path"], pasta)
            yield pasta
    finally:
        comando("sync")
        comando("umount", "-R", pasta)
        # Só no final: proteger o disco bloqueia todas as partições dele.
        proteger(True)


@contextmanager
def linux_aberto(nome):
    """Linux instalado, com /boot e /boot/efi, pronto para usar as próprias ferramentas."""
    subpasta = raiz_linux(nome).relative_to(LEITURA / nome).as_posix()
    extras = [(e["pasta"], e["dispositivo"]) for e in ler_fstab(LEITURA / nome / subpasta)
              if e["pasta"] in ("/boot", "/boot/efi", "/efi") and e["encontrado"]]
    with aberto(nome, subpasta) as raiz:
        try:
            for ponto, dispositivo in sorted(extras):
                proteger(False, [dispositivo])
                exigir("mount", particao(dispositivo)["path"], raiz / ponto.lstrip("/"))
            for virtual in ("dev", "proc", "sys"):
                exigir("mount", "--rbind", "--make-rslave", f"/{virtual}", raiz / virtual)
            exigir("mount", "-t", "tmpfs", "tmpfs", raiz / "run")
            yield raiz
        finally:
            comando("sync")
            for ponto in ("run", "sys", "proc", "dev", *(p.lstrip("/") for p, _ in sorted(extras, reverse=True))):
                comando("umount", "-R", raiz / ponto)


def dentro(raiz, *partes, limite=900):
    ambiente = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C", "HOME": "/root", "DEBIAN_FRONTEND": "noninteractive"}
    return exigir("chroot", raiz, *partes, limite=limite, ambiente=ambiente)


def tem(raiz, programa):
    return any((raiz / p / programa).exists() for p in ("usr/sbin", "usr/bin", "sbin", "bin"))


def guardar(raiz, arquivos):
    """Copia arquivos antes de mudá-los, no próprio disco."""
    pasta = raiz / "var/lib/linia" / time.strftime("copia-%Y%m%d-%H%M%S")
    for arquivo in arquivos:
        if arquivo.is_file():
            destino = pasta / arquivo.relative_to(raiz)
            destino.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(arquivo, destino)


def conferir_linux(dados):
    raiz_linux(dados["particao"])


def conferir_kernel(dados):
    if not isinstance(dados["kernel"], str) or not KERNEL.match(dados["kernel"]):
        raise Erro("versão de kernel inválida")
    atual = next((k for k in boot_linux(dados["particao"])["kernels"] if k["versao"] == dados["kernel"]), None)
    if not atual or not atual["modulos"]:
        raise Erro("este kernel não está completo no disco: falta o vmlinuz ou a pasta de módulos")


def linux_initramfs(dados):
    versao = dados["kernel"]
    with linux_aberto(dados["particao"]) as raiz:
        debian, outros = raiz / f"boot/initrd.img-{versao}", raiz / f"boot/initramfs-{versao}.img"
        if tem(raiz, "update-initramfs"):
            alvo = debian
            guardar(raiz, [alvo])
            dentro(raiz, "update-initramfs", "-u" if alvo.exists() else "-c", "-k", versao)
        elif tem(raiz, "dracut"):
            alvo = outros
            guardar(raiz, [alvo])
            dentro(raiz, "dracut", "--force", f"/boot/{alvo.name}", versao)
        else:
            raise Erro("este Linux usa uma ferramenta de inicialização ainda não suportada")
        if not alvo.is_file() or alvo.stat().st_size < 1000000:
            raise Erro("o arquivo de inicialização não foi criado corretamente")


def linux_menu(dados):
    with linux_aberto(dados["particao"]) as raiz:
        ferramenta = next((f for f in ("grub-mkconfig", "grub2-mkconfig") if tem(raiz, f)), None)
        pasta = "grub2" if ferramenta == "grub2-mkconfig" else "grub"
        if not ferramenta or not (raiz / "boot" / pasta).is_dir():
            raise Erro("o GRUB não está instalado neste Linux")
        alvo = raiz / "boot" / pasta / "grub.cfg"
        guardar(raiz, [alvo])
        dentro(raiz, ferramenta, "-o", f"/boot/{pasta}/grub.cfg")
        if "vmlinuz" not in alvo.read_text(errors="replace"):
            raise Erro("o menu foi criado sem nenhum Linux")


def linux_grub(dados):
    disco = particao(dados["particao"])["pai"]
    if not disco:
        raise Erro("o disco deste Linux não foi identificado")
    uefi = Path("/sys/firmware/efi").is_dir()
    with linux_aberto(dados["particao"]) as raiz:
        if not tem(raiz, "grub-install"):
            raise Erro("reinstalar o GRUB ainda não é suportado neste Linux")
        if uefi:
            if not montado(raiz / "boot/efi"):
                raise Erro("a partição EFI deste Linux não foi encontrada")
            dentro(raiz, "grub-install", "--target=x86_64-efi", "--efi-directory=/boot/efi")
        else:
            dentro(raiz, "grub-install", "--target=i386-pc", f"/dev/{disco}")


def linux_pacotes(dados):
    with linux_aberto(dados["particao"]) as raiz:
        if not tem(raiz, "dpkg"):
            raise Erro("disponível apenas para Debian, Ubuntu e derivados")
        guardar(raiz, [raiz / "var/lib/dpkg/status"])
        dentro(raiz, "dpkg", "--force-confdef", "--force-confold", "--configure", "-a")


def conferir_fstab(dados):
    entrada = next((e for e in ler_fstab(raiz_linux(dados["particao"])) if e["linha"] == dados["linha"]), None)
    if not entrada or entrada["encontrado"] or entrada["pasta"] == "/":
        raise Erro("só é possível desativar uma linha do fstab cujo disco não existe mais, e nunca a do sistema")


def linux_fstab(dados):
    with linux_aberto(dados["particao"]) as raiz:
        arquivo = raiz / "etc/fstab"
        guardar(raiz, [arquivo])
        linhas = arquivo.read_text(errors="surrogateescape").splitlines(keepends=True)
        linhas[dados["linha"] - 1] = "# desativada pelo LinIA: " + linhas[dados["linha"] - 1]
        arquivo.write_text("".join(linhas), errors="surrogateescape")


def conferir_formato(*formatos):
    def conferir(dados):
        if particao(dados["particao"])["fstype"] not in formatos:
            raise Erro(f"esta ação serve apenas para {', '.join(formatos)}")
    return conferir


def verificar_ext(dados):
    item = particao(dados["particao"])
    soltar_leitura()
    proteger(False, [item["name"]])
    try:
        saida = comando("e2fsck", "-p", "-f", item["path"], limite=3600)
        if saida.returncode > 2:
            raise Erro("o disco tem erros que não podem ser corrigidos automaticamente: " + saida.stdout[-800:])
    finally:
        proteger(True, [item["name"]])


def verificar_ntfs(dados):
    item = particao(dados["particao"])
    soltar_leitura()
    proteger(False, [item["name"]])
    try:
        exigir("ntfsfix", item["path"], limite=900)
    finally:
        proteger(True, [item["name"]])


def conferir_windows(dados):
    if (identificar(dados["particao"]) or {}).get("tipo") != "windows":
        raise Erro("a partição não contém um Windows")
    efi = particao(dados["efi"])
    if efi["parttype"] != EFI or efi["fstype"] != "vfat":
        raise Erro("a partição indicada em 'efi' não é de inicialização UEFI")
    if not resolver(LEITURA / dados["particao"], "Windows/Boot/EFI/bootmgfw.efi").is_file():
        raise Erro("o Windows não tem a cópia dos arquivos de inicialização")
    if not resolver(montar_leitura(dados["efi"]), "EFI/Microsoft/Boot/BCD").is_file():
        raise Erro("falta o BCD, e o LinIA ainda não sabe recriá-lo. Oriente o uso da recuperação do Windows")


def windows_boot(dados):
    origem = resolver(LEITURA / dados["particao"], "Windows/Boot/EFI")
    arquivos = {f.name: f.read_bytes() for f in origem.iterdir() if f.is_file() and f.suffix.lower() == ".efi"}
    with aberto(dados["efi"]) as raiz:
        pasta = resolver(raiz, "EFI/Microsoft/Boot")
        reserva = raiz / "EFI/linia-copia"
        reserva.mkdir(exist_ok=True)
        for nome, conteudo in arquivos.items():
            alvo = resolver(pasta, nome)
            if alvo.is_file():
                shutil.copyfile(alvo, reserva / nome)
            alvo.write_bytes(conteudo)
            if alvo.read_bytes() != conteudo:
                raise Erro(f"{nome} não foi gravado corretamente")


# Ação: (parâmetros, conferência, execução, risco). O texto mostrado à pessoa
# fica na interface, e não vem da IA.
ACOES = {
    "linux_initramfs": (("particao", "kernel"), conferir_kernel, linux_initramfs, 1),
    "linux_menu": (("particao",), conferir_linux, linux_menu, 1),
    "linux_grub": (("particao",), conferir_linux, linux_grub, 2),
    "linux_pacotes": (("particao",), conferir_linux, linux_pacotes, 2),
    "linux_fstab": (("particao", "linha"), conferir_fstab, linux_fstab, 1),
    "verificar_ext": (("particao",), conferir_formato("ext2", "ext3", "ext4"), verificar_ext, 2),
    "verificar_ntfs": (("particao",), conferir_formato("ntfs"), verificar_ntfs, 2),
    "windows_boot": (("particao", "efi"), conferir_windows, windows_boot, 2),
}


# ----------------------------------------------------------------- plano

class Plano:
    """Plano atual e seu andamento. Só existe um por vez."""

    def __init__(self):
        self.trava = threading.Lock()
        self.discos = threading.Lock()
        self.atual = None
        self.passos = []

    def anotar(self, metodo):
        with self.trava:
            if not self.passos or self.passos[-1] != metodo:
                self.passos.append(metodo)

    def propor(self, dados):
        textos = {}
        for campo in ("achado", "causa", "sistema", "orientacao"):
            valor = dados.get(campo, "")
            if not isinstance(valor, str) or (campo in ("achado", "causa") and not valor.strip()):
                raise Erro(f"preencha '{campo}' com um texto")
            textos[campo] = valor.strip()[:900]
        acoes, propostas = [], dados.get("acoes", [])
        if not isinstance(propostas, list) or len(propostas) > 8:
            raise Erro("'acoes' deve ser uma lista com no máximo 8 itens")
        for proposta in propostas:
            nome = proposta.get("acao") if isinstance(proposta, dict) else None
            if nome not in ACOES:
                raise Erro(f"ação desconhecida: {nome}. Disponíveis: {', '.join(ACOES)}")
            campos, conferir, _, risco = ACOES[nome]
            if any(c not in proposta for c in campos):
                raise Erro(f"{nome} precisa de: {', '.join(campos)}")
            parametros = {c: proposta[c] for c in campos}
            conferir(parametros)
            acoes.append({"acao": nome, "parametros": parametros, "risco": risco, "estado": "aguardando"})
        with self.trava:
            if self.atual and self.atual["estado"] == "executando":
                raise Erro("um reparo está em andamento")
            self.atual = {"id": uuid.uuid4().hex, "estado": "proposto", "erro": "", "acoes": acoes, **textos}
        return {"registrado": True, "aviso": "A pessoa vai decidir na tela. Encerre agora com uma frase curta."}

    def ver(self, _=None):
        with self.trava:
            return {"passos": list(self.passos), "plano": json.loads(json.dumps(self.atual))}

    def novo(self, _=None):
        with self.trava:
            if self.atual and self.atual["estado"] == "executando":
                raise Erro("um reparo está em andamento")
            self.atual, self.passos = None, []
        return {}

    def decidir(self, dados, estado):
        with self.trava:
            if not self.atual or self.atual["id"] != dados.get("id") or self.atual["estado"] != "proposto":
                raise Erro("este plano não está mais disponível")
            if estado == "executando" and not self.atual["acoes"]:
                raise Erro("este plano não tem reparos")
            self.atual["estado"] = estado
            return self.atual

    def recusar(self, dados):
        self.decidir(dados, "recusado")
        return {}

    def confirmar(self, dados):
        plano = self.decidir(dados, "executando")
        threading.Thread(target=self.executar, args=(plano,), daemon=True).start()
        return {}

    def executar(self, plano):
        final, erro = "concluido", ""
        with self.discos:
            for acao in plano["acoes"]:
                acao["estado"] = "executando"
                _, conferir, executar, _ = ACOES[acao["acao"]]
                try:
                    conferir(acao["parametros"])
                    executar(acao["parametros"])
                    acao["estado"] = "feito"
                except Exception as falha:  # qualquer falha interrompe o plano
                    acao["estado"], final, erro = "falhou", "falhou", str(falha)[:1500]
                    break
                finally:
                    print(json.dumps(acao, ensure_ascii=False), erro, flush=True)
        with self.trava:
            plano["estado"], plano["erro"] = final, erro


PLANO = Plano()
CONSULTAS = {
    "inventario": inventario, "sistemas": sistemas, "boot": boot,
    "registros": registros, "listar": listar, "ler": ler, "propor_plano": PLANO.propor}


def atender_ia(metodo, dados):
    if metodo not in CONSULTAS:
        raise Erro("método desconhecido")
    PLANO.anotar(metodo)
    print("IA:", metodo, json.dumps(dados, ensure_ascii=False)[:600], flush=True)
    with PLANO.discos:
        return CONSULTAS[metodo](dados)


def atender_tela(metodo, dados):
    acoes = {"ver": PLANO.ver, "novo": PLANO.novo, "confirmar": PLANO.confirmar, "recusar": PLANO.recusar}
    if metodo not in acoes:
        raise Erro("método desconhecido")
    return acoes[metodo](dados)


if __name__ == "__main__":
    BASE.mkdir(mode=0o755, exist_ok=True)
    proteger(True)
    canal.atender(BASE / "ia.sock", "linia-ia", atender_ia, Erro)
    canal.atender(BASE / "tela.sock", "linia", atender_tela, Erro)
    threading.Event().wait()

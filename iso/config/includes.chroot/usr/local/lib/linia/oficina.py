"""Oficina: a IA trabalha em uma cópia dos discos, dentro de uma máquina virtual.

Cada disco ganha uma camada na memória, que guarda só o que mudar. O disco real
serve de base e continua protegido. As mudanças só chegam a ele em `gravar`,
que antes guarda o conteúdo original para poder desfazer.
"""

import base64
import glob
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import time
import uuid
from pathlib import Path

BLOCO = 1024 * 1024
MAX_DISCOS = 5
OVMF_CODIGO = "/usr/share/OVMF/OVMF_CODE_4M.fd"
OVMF_VARIAVEIS = "/usr/share/OVMF/OVMF_VARS_4M.fd"
FREEBSD = Path("/usr/local/share/linia/freebsd.iso")
MEMORIA_LUKS = 2560  # MB da oficina quando o volume exige muita memória para abrir
RESERVA = 64 << 20  # espaço livre mínimo na memória da cópia
ATENDENTE = Path(__file__).resolve().parent / "atendente.sh"
INICIO = "/usr/local/lib/linia/atendente.sh"
AMBIENTES = ("linux", "freebsd")


class Erro(Exception):
    """Falha esperada, com um texto que pode ser mostrado à IA."""


def exigir(*partes, limite=120):
    saida = subprocess.run([str(p) for p in partes], capture_output=True, text=True, errors="replace",
                           timeout=limite, check=False, stdin=subprocess.DEVNULL)
    if saida.returncode:
        raise Erro(f"{partes[0]} falhou: {(saida.stderr or saida.stdout).strip()[-800:]}")
    return saida.stdout


def memoria_livre():
    texto = Path("/proc/meminfo").read_text(encoding="ascii")
    return int(re.search(r"MemAvailable:\s+(\d+)", texto).group(1)) // 1024


def acelerada():
    """Se o processador ajuda na virtualização. Sem isso, tudo é bem mais lento."""
    return os.access("/dev/kvm", os.R_OK | os.W_OK)


class Oficina:
    """Uma máquina virtual por vez, sempre sobre as mesmas camadas."""

    def __init__(self, pasta, discos, midia, usuario=None):
        # discos: {nome: (caminho, tamanho do setor)}; midia: ISO ou pendrive do LinIA.
        self.pasta = Path(pasta)
        self.discos = dict(list(discos.items())[:MAX_DISCOS])
        self.midia = midia
        self.usuario = usuario
        self.maquina = self.canal = None
        self.sobra = b""  # o que chegou da oficina e ainda não foi lido
        self.ambiente = ""
        self.restos = {}
        self.intacto = True  # se os discos reais estão como antes
        self.fator = 1 if acelerada() else 8
        self.cheia = False   # a memória acabou, e a cópia pode ter ficado incompleta
        self.fixos = {}      # nome de cada volume criptografado que não muda quando a oficina religa
        self.chaves = {}     # volumes criptografados que a pessoa abriu, reabertos a cada vez que a oficina liga
        self.memoria = 1280
        self.limpa = False   # se nada da IA rodou desde que a oficina ligou
        self.lentidao = 1  # medida ao abrir a oficina; aumenta a espera dos testes
        self.pasta.mkdir(parents=True, exist_ok=True)
        self.telas = self.pasta / "telas"
        self.telas.mkdir(exist_ok=True)
        if usuario:
            shutil.chown(self.telas, usuario)
        for nome, (caminho, _) in self.discos.items():
            exigir("qemu-img", "create", "-q", "-f", "qcow2", "-F", "raw", "-b", caminho, self.camada(nome))

    def camada(self, nome):
        return self.pasta / f"{nome}.qcow2"

    # ------------------------------------------------------ máquina virtual

    def ligar(self, extras, memoria, copia=False):
        self.matar()
        memoria = max(512, min(memoria, memoria_livre() * 6 // 10))
        comando = ["qemu-system-x86_64", "-machine", "q35", "-accel", "kvm", "-accel", "tcg", "-cpu", "max",
                   "-smp", str(min(2, os.cpu_count() or 1)), "-m", str(memoria), "-nodefaults", "-no-reboot",
                   "-vga", "std", "-display", "none", "-sandbox", "on,spawn=deny,resourcecontrol=deny",
                   "-monitor", f"unix:{self.pasta}/monitor,server=on,wait=off",
                   "-serial", f"file:{self.pasta}/console.log"]
        if self.usuario:
            comando += ["-run-with", f"user={self.usuario}"]
        for posicao, (nome, (_, setor)) in enumerate(self.discos.items()):
            comando += ["-drive", f"if=none,id=disco{posicao},format=qcow2,cache=unsafe,werror=report,file={self.camada(nome)}"
                        + (",snapshot=on" if copia else "")]
            if setor == 512:
                comando += ["-device", f"ide-hd,drive=disco{posicao},bus=ide.{posicao},serial={nome},bootindex={posicao + 1}"]
            else:
                comando += ["-device", f"virtio-blk-pci,drive=disco{posicao},serial={nome},bootindex={posicao + 1},"
                            f"logical_block_size={setor},physical_block_size={setor}"]
        ambiente = {"PATH": "/usr/bin:/bin", "TMPDIR": str(self.pasta)}
        with open(self.pasta / "qemu.log", "wb") as registro:
            self.maquina = subprocess.Popen(comando + extras, stdin=subprocess.DEVNULL, stdout=registro,
                                            stderr=registro, env=ambiente, start_new_session=True)

    def matar(self):
        maquina, self.maquina = self.maquina, None
        if maquina and maquina.poll() is None:
            os.killpg(maquina.pid, signal.SIGKILL)
        if maquina:
            maquina.wait()
        if self.canal:
            self.canal.close()
        self.canal, self.sobra = None, b""
        self.ambiente = ""

    def conectar(self, nome, limite):
        fim = time.monotonic() + limite
        while time.monotonic() < fim:
            if self.maquina is None or self.maquina.poll() is not None:
                registro = (self.pasta / "qemu.log").read_text(encoding="utf-8", errors="replace")
                raise Erro("a máquina virtual não abriu: " + registro.strip()[-600:])
            conexao = socket.socket(socket.AF_UNIX)
            try:
                conexao.connect(str(self.pasta / nome))
                return conexao
            except OSError:
                conexao.close()
                time.sleep(0.2)
        raise Erro("a máquina virtual não respondeu")

    def linha(self, limite):
        """Próxima linha da oficina, ou None se nada completo chegar no tempo dado."""
        fim = time.monotonic() + limite
        while b"\n" not in self.sobra:
            self.canal.settimeout(max(0.01, fim - time.monotonic()))
            try:
                dados = self.canal.recv(65536)
            except TimeoutError:
                return None
            except (OSError, AttributeError) as falha:
                raise Erro("a oficina foi fechada") from falha
            if not dados:
                raise Erro("a oficina foi fechada")
            self.sobra += dados
        linha, _, self.sobra = self.sobra.partition(b"\n")
        return linha.decode("ascii", "replace").strip()

    def esperar(self, limite):
        linha = self.linha(limite)
        if linha is None:
            raise Erro("a oficina parou de responder")
        return linha

    def enviar(self, pedido, resposta, limite):
        """Envia um pedido e reenvia até chegar a resposta: o canal pode perder caracteres."""
        fim = time.monotonic() + limite * self.fator
        while time.monotonic() < fim:
            # A linha vazia encerra um pedido anterior que tenha chegado cortado.
            self.canal.sendall(f"\n{pedido}\n".encode())
            vez = min(fim, time.monotonic() + 10 * self.fator)
            while (linha := self.linha(vez - time.monotonic())) is not None:
                if linha == resposta:
                    return
                if linha == "E":
                    break
        raise Erro("a oficina parou de responder")

    def abrir(self, ambiente):
        """Liga o ambiente pedido e devolve os discos vistos por dentro."""
        if ambiente not in AMBIENTES:
            raise Erro("ambiente deve ser 'linux' ou 'freebsd'")
        if self.ambiente == ambiente and self.maquina and self.maquina.poll() is None:
            return ""
        self.desligar()
        extras = ["-chardev", f"socket,id=canal,path={self.pasta}/atendente,server=on,wait=off"]
        rede = "user,model=e1000"  # internet para baixar pacotes; o teste de inicialização fica sem rede
        if ambiente == "linux":
            nucleo, inicial = self.nucleo()
            extras += ["-device", "virtio-serial-pci,addr=5", "-device", "virtserialport,chardev=canal,name=linia"]
            extras += ["-kernel", nucleo, "-initrd", inicial, "-append",
                       f"boot=live init={INICIO} console=ttyS0 quiet net.ifnames=0",
                       "-drive", f"if=none,id=midia,format=raw,readonly=on,file={self.midia}",
                       "-device", "virtio-blk-pci,drive=midia,serial=LINIA"]
        else:
            if not FREEBSD.is_file():
                raise Erro("o ambiente FreeBSD não está nesta ISO")
            # No FreeBSD, as portas seriais virtuais perdem dados. O canal passa pela rede interna.
            rede += ",guestfwd=tcp:10.0.2.100:7777-chardev:canal"
            extras += ["-drive", f"if=none,id=atendente,format=raw,readonly=on,file={ATENDENTE}",
                       "-device", "virtio-blk-pci,drive=atendente,addr=4",
                       "-drive", f"if=none,id=midia,format=raw,media=cdrom,readonly=on,file={FREEBSD}",
                       "-device", "ide-cd,drive=midia,bus=ide.5,bootindex=0"]
        extras += ["-nic", rede]
        inicio = time.monotonic()
        self.ligar(extras, self.memoria)
        self.canal = self.conectar("atendente", 20)
        # Um computador lento, ou virtual, pode levar vários minutos. Desistir cedo impede o reparo.
        fim = time.monotonic() + 1200
        # Nada é enviado antes do PRONTO: a porta ainda pode não estar aberta do outro lado.
        while (linha := self.linha(fim - time.monotonic())) != "PRONTO":
            if linha is None:
                self.matar()
                raise Erro("a oficina demorou demais para abrir")
        self.ambiente, self.limpa = ambiente, True
        if ambiente == "linux":
            self.lentidao = min(6, max(1, (time.monotonic() - inicio) / 15))
            for volume, chave in self.chaves.items():
                self.comandar(f"# linia: abrir\n{volume}\n{chave}", 180)
        ver = ("lsblk -o NAME,SIZE,TYPE,FSTYPE,LABEL,UUID,SERIAL -e 7,11,2" if ambiente == "linux"
               else "gpart show -p; geom disk list | grep -E 'Geom name|ident'; zpool import")
        return self.comandar(ver, 60)["saida"]

    def nucleo(self):
        """Kernel e initramfs do próprio LinIA."""
        base = os.environ.get("LINIA_NUCLEO", "/run/live/medium/live")
        nucleos, iniciais = sorted(glob.glob(f"{base}/vmlinuz-*")), sorted(glob.glob(f"{base}/initrd.img-*"))
        if not nucleos or not iniciais:
            raise Erro("não encontrei o kernel do LinIA")
        return nucleos[0], iniciais[0]

    def comandar(self, comando, limite):
        dados = base64.b64encode(comando.encode()).decode()
        for numero, inicio in enumerate(range(0, len(dados), 500)):
            trecho = dados[inicio:inicio + 500]
            self.enviar(f"D {numero} {len(trecho)} {trecho}", f"R {numero}", 120)
        marca = uuid.uuid4().hex[:12]
        self.enviar(f"X {marca} {limite} {marca}-{limite}", f"C {marca}", 120)
        fim, partes, dentro = time.monotonic() + limite + 60 * self.fator, [], False
        while True:
            linha = self.esperar(fim - time.monotonic())
            if linha == f"I {marca}":
                dentro = True
            elif dentro and linha.startswith(f"F {marca} "):
                codigo = int(linha.split()[2])
                break
            elif dentro:
                partes.append(linha)
        saida = base64.b64decode("".join(partes)).decode("utf-8", "replace")
        return {"codigo": codigo, "saida": saida, **({"aviso": "tempo esgotado"} if codigo == 124 else {})}

    def executar(self, ambiente, comando, limite, pessoais=False):
        discos = self.abrir(ambiente)
        self.limpa = False
        # O atendente da oficina lê esta linha antes de rodar o comando.
        comando = f"# pastas pessoais: {'abertas' if pessoais else 'fechadas'}\n{comando}"
        try:
            saida = self.comandar(comando, limite * (2 if self.fator > 1 else 1))
        except Erro as falha:
            self.matar()
            raise Erro(f"{falha}. Ela será reaberta no próximo comando, e o último pode não ter terminado") from falha
        self.conferir_espaco()
        if discos:
            saida["discos_na_oficina"] = discos
        return saida

    def cifrado(self, volume):
        """Tipo, tamanho e código da chave de um volume com BitLocker ou LUKS."""
        self.abrir("linux")
        visto = self.comandar(f"# linia: ver\n{volume}\n", 60)
        if visto["codigo"]:
            raise Erro(f"{volume} não é um volume com BitLocker ou LUKS nesta oficina")
        dados = dict(linha.split("=", 1) for linha in visto["saida"].splitlines() if "=" in linha)
        self.fixos[volume] = dados.get("fixo", volume)
        if int(dados.get("exige", 0)) > 600000 and self.memoria < MEMORIA_LUKS:
            self.memoria, self.limpa = MEMORIA_LUKS, False
        return dados

    def limpar(self):
        """A chave só entra em uma oficina recém-ligada: um comando da IA pode ter ficado rodando."""
        if not self.limpa or self.ambiente != "linux":
            self.desligar()
        self.abrir("linux")

    def destrancar(self, volume, chave):
        """Abre o volume e devolve o caminho dele aberto, ou "" se a chave estiver errada."""
        self.limpar()
        volume = self.fixos.get(volume, volume)
        pedido = f"# linia: abrir\n{volume}\n{chave}"
        feito = self.comandar(pedido, 180)
        if feito["codigo"] == 3 and self.memoria < MEMORIA_LUKS:
            self.memoria, self.limpa = MEMORIA_LUKS, False
            self.limpar()
            feito = self.comandar(pedido, 180)
        if feito["codigo"] == 2:
            return ""
        if feito["codigo"]:
            raise Erro("falta memória neste computador para abrir o volume" if feito["codigo"] == 3
                       else f"o volume não abriu: {feito['saida'][-300:]}")
        self.chaves[volume] = chave
        return feito["saida"].split()[-1]

    def conferir_espaco(self):
        """A memória guarda só o que muda. Se ela acabar, as mudanças não servem mais."""
        area = os.statvfs(self.pasta)
        self.cheia = self.cheia or area.f_bavail * area.f_frsize < RESERVA
        if self.cheia:
            raise Erro("a memória acabou: as mudanças não couberam, e esta cópia não pode ser usada. Nada foi alterado no "
                       "computador. Encerre com 'etapas' vazia e explique que o reparo precisa de um computador com mais memória")

    def desligar(self):
        """Fecha os sistemas de arquivos da cópia antes de soltar as camadas."""
        if self.canal and self.maquina and self.maquina.poll() is None:
            try:
                self.enviar("S", "S", 90)
                # O QEMU guarda na memória onde está cada mudança e só anota na camada ao fechar.
                # Encerrar à força aqui perderia as últimas, em sistemas que não mandam guardar, como o NTFS.
                self.maquina.terminate()
                self.maquina.wait(30)
            except (Erro, OSError, subprocess.TimeoutExpired):
                pass
        self.matar()

    def testar(self, uefi, segundos):
        """Liga o sistema da cópia, sem guardar nada, e devolve a tela e o texto."""
        self.desligar()
        extras = ["-nic", "none", "-device", "qemu-xhci", "-device", "usb-tablet"]
        if uefi:
            variaveis = self.telas / "variaveis.fd"
            shutil.copyfile(OVMF_VARIAVEIS, variaveis)
            if self.usuario:
                shutil.chown(variaveis, self.usuario)
            extras += ["-drive", f"if=pflash,format=raw,unit=0,readonly=on,file={OVMF_CODIGO}",
                       "-drive", f"if=pflash,format=raw,unit=1,file={variaveis}"]
        self.ligar(extras, 2048, copia=True)
        tela = self.telas / "tela.png"
        tela.unlink(missing_ok=True)
        with self.conectar("monitor", 20) as monitor:
            fim = time.monotonic() + segundos * max(min(self.fator, 4), self.lentidao)
            while time.monotonic() < fim and self.maquina and self.maquina.poll() is None:
                time.sleep(0.5)
            desligou = not self.maquina or self.maquina.poll() is not None
            if not desligou:
                monitor.sendall(f"screendump {tela} -f png\n".encode())
                for _ in range(50):
                    time.sleep(0.1)
                    if tela.is_file() and tela.read_bytes()[-8:-4] == b"IEND":
                        break
        self.matar()
        texto = (self.pasta / "console.log").read_text(encoding="utf-8", errors="replace")[-4000:]
        imagem = base64.b64encode(tela.read_bytes()).decode() if tela.is_file() else ""
        return {"desligou_sozinho": desligou, "porta_serial": texto, "imagem": imagem}

    # ---------------------------------------------------------- mudanças

    def trechos(self, nome):
        """Partes do disco escritas na cópia: (início, tamanho, posição na camada ou None)."""
        mapa = json.loads(exigir("qemu-img", "map", "--output=json", "-f", "qcow2", self.camada(nome)))
        for parte in mapa:
            if parte["depth"] == 0 and parte.get("present", True):
                if not parte["zero"] and "offset" not in parte:
                    raise Erro("camada em formato inesperado")
                yield parte["start"], parte["length"], None if parte["zero"] else parte["offset"]

    def diferencas(self, nome):
        """Blocos que mudaram de verdade: (início, conteúdo atual, conteúdo novo)."""
        with open(self.discos[nome][0], "rb") as disco, open(self.camada(nome), "rb") as camada:
            for inicio, tamanho, posicao in self.trechos(nome):
                for passo in range(0, tamanho, BLOCO):
                    quanto = min(BLOCO, tamanho - passo)
                    disco.seek(inicio + passo)
                    atual = disco.read(quanto)
                    if posicao is None:
                        novo = bytes(len(atual))
                    else:
                        camada.seek(posicao + passo)
                        novo = camada.read(quanto)[:len(atual)]
                    if atual != novo:
                        yield inicio + passo, atual, novo

    def mudancas(self):
        self.desligar()
        self.conferir_espaco()
        return {nome: total for nome in self.discos
                if (total := sum(len(novo) for _, _, novo in self.diferencas(nome)))}

    def gravar(self, liberar):
        """Leva as mudanças aos discos. Se algo falhar, devolve o conteúdo original."""
        self.desligar()
        self.restos = {}
        for nome in self.discos:
            indice = []
            with open(self.pasta / f"{nome}.original", "wb") as original:
                try:
                    for inicio, atual, _ in self.diferencas(nome):
                        indice.append((inicio, len(atual)))
                        original.write(atual)
                    original.flush()
                except OSError as falha:
                    raise Erro("faltou memória para guardar o conteúdo original. Nada foi alterado") from falha
            if indice:
                self.restos[nome] = indice
        self.intacto = False
        try:
            for nome in self.restos:
                self.escrever(nome, ((i, novo) for i, _, novo in self.diferencas(nome)), liberar)
        except (OSError, Erro) as falha:
            try:
                self.desfazer(liberar)
            except (OSError, Erro) as outra:
                raise Erro(f"falha ao gravar ({falha}) e ao voltar ({outra})") from falha
            raise Erro(f"falha ao gravar: {falha}") from falha

    def escrever(self, nome, blocos, liberar):
        caminho = self.discos[nome][0]
        liberar(nome, True)
        try:
            descritor = os.open(caminho, os.O_RDWR)
            try:
                feitos = []
                for inicio, dados in blocos:
                    if os.pwrite(descritor, dados, inicio) != len(dados):
                        raise OSError("gravação incompleta")
                    feitos.append((inicio, len(dados), hash(dados)))
                os.fsync(descritor)
                os.posix_fadvise(descritor, 0, 0, os.POSIX_FADV_DONTNEED)
                for inicio, tamanho, marca in feitos:
                    if hash(os.pread(descritor, tamanho, inicio)) != marca:
                        raise OSError("o disco não guardou o que foi gravado")
            finally:
                os.close(descritor)
        finally:
            liberar(nome, False)

    def desfazer(self, liberar):
        for nome, indice in self.restos.items():
            with open(self.pasta / f"{nome}.original", "rb") as original:
                self.escrever(nome, ((inicio, original.read(tamanho)) for inicio, tamanho in indice), liberar)
        self.restos = {}
        self.intacto = True

    def descartar(self):
        self.matar()
        self.restos = {}
        shutil.rmtree(self.pasta, ignore_errors=True)

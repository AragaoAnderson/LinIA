#!/usr/bin/python3
"""Serviço local da interface do LinIA: rede, idioma, energia e a ligação com a IA e o reparo.

Roda como usuário comum e atende somente este computador. Não acessa discos:
leva a decisão da pessoa ao serviço de reparo, que confere e executa.
"""

import contextlib
import json
import os
import re
import shutil
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

import canal

PORTA = 8377
ENDERECOS = {f"127.0.0.1:{PORTA}"}
PAGINA = Path("/usr/local/share/linia/index.html")
VERSAO = Path("/etc/linia-versao")
SECURE_BOOT = Path(
    "/sys/firmware/efi/efivars/SecureBoot-8be4df61-93ca-11d2-aa0d-00e098032b8c"
)
# Cada idioma da interface e o teclado correspondente.
TECLADOS = {"pt-BR": "br", "en": "us", "es": "es"}
AGENTE = "/run/linia-agente/tela.sock"
REPARO = "/run/linia-reparo/tela.sock"
PROGRAMAS = [Path("/opt/linia-ia") / p for p in ("claude", "codex", "agy", "opencode")]
ADIANTADO = threading.Lock()
# Únicas páginas que o LinIA abre para o login.
LOGINS = {"claude.ai", "claude.com", "platform.claude.com", "auth.openai.com", "accounts.google.com"}
BSSID = re.compile(r"^([0-9A-F]{2}:){5}[0-9A-F]{2}$")
POLITICA = (
    "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
    "connect-src 'self'; img-src data:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
)


class Erro(Exception):
    """Falha esperada. O código é traduzido pela interface."""


def executar(*comando, limite=20):
    ambiente = {**os.environ, "LC_ALL": "C.UTF-8"}
    try:
        return subprocess.run(
            comando, capture_output=True, text=True, timeout=limite, env=ambiente, check=False
        )
    except (OSError, subprocess.TimeoutExpired) as falha:
        raise Erro("indisponivel") from falha


def separar(linha):
    """Divide uma linha do `nmcli -t`, que protege ':' e '\\' com barra invertida."""
    campos, atual, protegido = [], "", False
    for letra in linha:
        if protegido:
            atual += letra
            protegido = False
        elif letra == "\\":
            protegido = True
        elif letra == ":":
            campos.append(atual)
            atual = ""
        else:
            atual += letra
    return campos + [atual]


def ler_redes(saida):
    """Uma entrada por nome de rede, com o ponto de acesso de sinal mais forte."""
    redes = {}
    for linha in saida.splitlines():
        campos = separar(linha)
        if len(campos) != 5 or not campos[2]:
            continue
        em_uso, bssid, nome, sinal, seguranca = campos
        rede = {
            "id": bssid,
            "nome": nome,
            "sinal": int(sinal or 0),
            "senha": seguranca not in ("", "--"),
            "empresa": "802.1X" in seguranca,
            "ativa": em_uso == "*",
        }
        outra = redes.get(nome)
        if not outra or (rede["ativa"], rede["sinal"]) > (outra["ativa"], outra["sinal"]):
            redes[nome] = rede
    return sorted(redes.values(), key=lambda r: (not r["ativa"], -r["sinal"]))


def redes():
    saida = executar(
        "nmcli", "-t", "-f", "IN-USE,BSSID,SSID,SIGNAL,SECURITY", "device", "wifi", "list"
    )
    return ler_redes(saida.stdout)


def conectar(pedido):
    ponto, senha = pedido.get("id"), pedido.get("senha", "")
    if not isinstance(ponto, str) or not BSSID.match(ponto) or not isinstance(senha, str):
        raise Erro("pedido_invalido")
    comando = ["nmcli", "--wait", "30", "device", "wifi", "connect", ponto]
    if senha:
        comando += ["password", senha]
    if executar(*comando, limite=40).returncode != 0:
        raise Erro("conexao_falhou")
    return {}


def internet():
    saida = executar("nmcli", "-t", "networking", "connectivity", "check").stdout.strip()
    return saida if saida in ("full", "portal", "limited") else "none"


def secure_boot():
    try:
        return "ligado" if SECURE_BOOT.read_bytes()[4] == 1 else "desligado"
    except (OSError, IndexError):
        return "indisponivel"


def pasta():
    caminho = Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp")) / "linia"
    caminho.mkdir(mode=0o700, exist_ok=True)
    return caminho


def ler(nome):
    try:
        return (pasta() / nome).read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def memoria_livre():
    for linha in Path("/proc/meminfo").read_text(encoding="ascii").splitlines():
        if linha.startswith("MemAvailable:"):
            return int(linha.split()[1]) * 1024
    return 0


def adiantar():
    """Lê as ferramentas de IA para a memória, que é bem mais rápida que o pendrive.

    Começa quando a tela inicial aparece, uma vez só, e usa até metade da memória livre.
    """
    if not ADIANTADO.acquire(blocking=False):
        return
    resta = memoria_livre() // 2
    for programa in PROGRAMAS:
        try:
            resta -= programa.stat().st_size
            if resta < 0:
                return
            with programa.open("rb", buffering=0) as arquivo:
                while arquivo.read(1 << 20):
                    pass
        except OSError:
            continue


def estado():
    threading.Thread(target=adiantar, daemon=True).start()
    try:
        versao = VERSAO.read_text(encoding="utf-8").strip()
    except OSError:
        versao = ""
    return {
        "versao": versao,
        "idioma": ler("idioma"),
        "internet": internet(),
        "secure_boot": secure_boot(),
    }


def idioma(pedido):
    codigo = pedido.get("codigo")
    if not isinstance(codigo, str) or codigo not in TECLADOS:
        raise Erro("pedido_invalido")
    teclado = TECLADOS[codigo]
    mudou = teclado != (ler("teclado") or "br")
    (pasta() / "idioma").write_text(codigo, encoding="utf-8")
    (pasta() / "teclado").write_text(teclado, encoding="utf-8")
    if mudou:
        # O teclado é definido quando a tela abre. A sessão reabre sozinha.
        (pasta() / "reabrir").touch()
        executar("pkill", "-u", str(os.getuid()), "-f", "firefox-esr")
    return {"reabrir": mudou}


def energia(pedido):
    acoes = {"desligar": "poweroff", "reiniciar": "reboot"}
    acao = pedido.get("acao")
    if not isinstance(acao, str) or acao not in acoes:
        raise Erro("pedido_invalido")
    if executar("systemctl", acoes[acao]).returncode != 0:
        raise Erro("indisponivel")
    return {}


def pedir(caminho, metodo, dados=None):
    try:
        return canal.pedir(caminho, metodo, dados, limite=70)
    except RuntimeError as falha:
        # Os códigos do agente são traduzidos na tela. Outros textos viram um erro comum.
        raise Erro(str(falha) if re.fullmatch(r"[a-z_]{3,30}", str(falha)) else "indisponivel") from falha
    except (OSError, ValueError) as falha:
        raise Erro("indisponivel") from falha


JANELA = {"processo": None}


def fechar_login():
    if JANELA["processo"]:
        JANELA["processo"].terminate()
        try:
            JANELA["processo"].wait(10)
        except subprocess.TimeoutExpired:
            JANELA["processo"].kill()
        JANELA["processo"] = None
        shutil.rmtree(pasta() / "login", ignore_errors=True)


def ia():
    dados = pedir(AGENTE, "ver")
    dados["pagina"] = bool(dados.pop("endereco"))
    if dados["fase"] != "entrar":
        fechar_login()
    return dados


def escolher(pedido):
    with contextlib.suppress(Erro, OSError):
        pedir(REPARO, "preparar", {})
    return pedir(AGENTE, "escolher", {"ia": pedido.get("ia")})


def entrar(_):
    """Abre a página oficial em outra janela, com a barra de endereço visível."""
    endereco = pedir(AGENTE, "ver")["endereco"]
    try:
        partes = urlsplit(endereco)
        valido = partes.scheme == "https" and partes.hostname in LOGINS and partes.port in (None, 443)
    except ValueError:
        valido = False
    if not valido or partes.username or re.search(r"[\s\x00-\x1f]", endereco):
        raise Erro("login")
    fechar_login()
    perfil = pasta() / "login"
    perfil.mkdir(mode=0o700, exist_ok=True)
    telas = [t for t in pasta().parent.glob("wayland-*") if t.suffix != ".lock"]
    ambiente = {**os.environ, "MOZ_ENABLE_WAYLAND": "1"}
    if telas:
        ambiente["WAYLAND_DISPLAY"] = max(telas, key=lambda t: t.stat().st_mtime).name
    JANELA["processo"] = subprocess.Popen(
        ["firefox-esr", "--no-remote", "--profile", str(perfil), endereco], env=ambiente,
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return {}


def diagnosticar(pedido):
    pedir(REPARO, "novo")
    return pedir(AGENTE, "diagnosticar", {"relato": pedido.get("relato", ""), "idioma": pedido.get("idioma")})


def parar(_):
    pedir(AGENTE, "parar")
    return pedir(REPARO, "novo")


def plano():
    return pedir(REPARO, "ver")


def decidir(pedido):
    if not isinstance(pedido.get("corrigir"), bool):
        raise Erro("pedido_invalido")
    return pedir(REPARO, "confirmar", {"id": pedido.get("id")}) if pedido["corrigir"] else pedir(REPARO, "novo")


def acesso(pedido):
    """Resposta da pessoa ao pedido para abrir as pastas pessoais."""
    if not isinstance(pedido.get("permitir"), bool):
        raise Erro("pedido_invalido")
    return pedir(REPARO, "responder_acesso", {"id": pedido.get("id"), "permitir": pedido["permitir"]})


def chave(pedido):
    """Leva a chave do disco criptografado ao serviço de reparo. Ela não é guardada nem registrada."""
    valor = pedido.get("chave")
    if valor is not None and not isinstance(valor, str):
        raise Erro("pedido_invalido")
    return pedir(REPARO, "responder_chave", {"id": pedido.get("id"), "chave": valor})


def imagem():
    return pedir(REPARO, "imagem")


def desfazer(pedido):
    return pedir(REPARO, "desfazer", {"id": pedido.get("id")})


LEITURAS = {"/api/imagem": imagem, "/api/estado": estado, "/api/redes": redes, "/api/ia": ia, "/api/plano": plano}
ACOES = {
    "/api/conectar": conectar, "/api/idioma": idioma, "/api/energia": energia, "/api/escolher": escolher,
    "/api/entrar": entrar, "/api/diagnosticar": diagnosticar, "/api/parar": parar, "/api/decidir": decidir, "/api/desfazer": desfazer,
    "/api/acesso": acesso, "/api/chave": chave}


def dono(cliente, porta):
    """Usuário que abriu a conexão, segundo o kernel. None se não encontrar."""
    origem, destino = (f"0100007F:{p:04X}" for p in (cliente[1], porta))
    try:
        linhas = Path("/proc/net/tcp").read_text(encoding="ascii").splitlines()[1:]
    except OSError:
        return None
    for campos in map(str.split, linhas):
        if campos[1:3] == [origem, destino]:
            return int(campos[7])
    return None


class Atendimento(BaseHTTPRequestHandler):
    server_version = "LinIA"
    sys_version = ""

    def log_message(self, *_):
        """Não registra pedidos: eles podem conter senhas de rede."""

    def responder(self, codigo, corpo, tipo="application/json; charset=utf-8"):
        self.send_response(codigo)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(corpo)))
        self.send_header("Content-Security-Policy", POLITICA)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(corpo)

    def json(self, codigo, dados):
        self.responder(codigo, json.dumps(dados).encode())

    def autorizado(self):
        """Só a própria interface usa a API: nem a IA, nem sites abertos no navegador.

        A IA roda com outro usuário, e sem esta conferência poderia confirmar um
        plano por aqui.

        O cabeçalho próprio obriga o navegador a pedir permissão para outros
        sites, e este serviço nunca a concede.
        """
        return (
            self.headers.get("Host") in ENDERECOS
            and self.headers.get("X-LinIA") == "1"
            and dono(self.client_address, self.server.server_port) == os.getuid()
        )

    def atender(self, funcao, *dados):
        try:
            self.json(200, funcao(*dados))
        except Erro as falha:
            self.json(400, {"erro": str(falha)})

    def do_GET(self):
        if self.path == "/" and self.headers.get("Host") in ENDERECOS:
            self.responder(200, PAGINA.read_bytes(), "text/html; charset=utf-8")
        elif self.path in LEITURAS and self.autorizado():
            self.atender(LEITURAS[self.path])
        else:
            self.json(404, {"erro": "nao_encontrado"})

    def do_POST(self):
        if self.path not in ACOES or not self.autorizado():
            self.json(404, {"erro": "nao_encontrado"})
            return
        try:
            tamanho = int(self.headers.get("Content-Length", 0))
            pedido = json.loads(self.rfile.read(tamanho)) if 0 < tamanho <= 16384 else None
        except ValueError:
            pedido = None
        if not isinstance(pedido, dict):
            self.json(400, {"erro": "pedido_invalido"})
            return
        self.atender(ACOES[self.path], pedido)


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", PORTA), Atendimento).serve_forever()

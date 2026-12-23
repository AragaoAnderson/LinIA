"""Conversa entre os serviços do LinIA: um pedido e uma resposta JSON por conexão."""

import json
import os
import pwd
import socket
import socketserver
import struct
import threading

MAXIMO = 4 * 1024 * 1024


def ler_linha(arquivo):
    linha = arquivo.readline(MAXIMO)
    if not linha.endswith(b"\n"):
        raise ValueError("mensagem incompleta")
    return json.loads(linha)


def atender(caminho, usuario, funcao, erro):
    """Abre um canal que só o usuário indicado consegue usar."""

    class Atendimento(socketserver.StreamRequestHandler):
        def handle(self):
            dados = self.request.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i"))
            if struct.unpack("3i", dados)[1] != pwd.getpwnam(usuario).pw_uid:
                return
            try:
                pedido = ler_linha(self.rfile)
                resposta = {"ok": funcao(str(pedido["metodo"]), dict(pedido.get("dados") or {}))}
            except erro as falha:
                resposta = {"erro": str(falha)}
            except Exception as falha:  # uma falha não pode derrubar o serviço
                print("falha:", repr(falha), flush=True)
                resposta = {"erro": f"falha interna: {type(falha).__name__}"}
            self.wfile.write(json.dumps(resposta, ensure_ascii=False).encode() + b"\n")

    class Servidor(socketserver.ThreadingUnixStreamServer):
        daemon_threads = True

    caminho = str(caminho)
    if os.path.exists(caminho):
        os.unlink(caminho)
    servidor = Servidor(caminho, Atendimento)
    os.chmod(caminho, 0o666)  # o acesso é decidido pelo usuário de quem conecta
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    return servidor


def pedir(caminho, metodo, dados=None, limite=2400):
    """Resposta do serviço. Levanta RuntimeError com o texto do erro."""
    with socket.socket(socket.AF_UNIX) as conexao:
        conexao.settimeout(limite)
        conexao.connect(str(caminho))
        with conexao.makefile("rwb") as arquivo:
            arquivo.write(json.dumps({"metodo": metodo, "dados": dados or {}}).encode() + b"\n")
            arquivo.flush()
            resposta = ler_linha(arquivo)
    if "erro" in resposta:
        raise RuntimeError(resposta["erro"])
    return resposta["ok"]

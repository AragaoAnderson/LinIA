"""Testes do serviço local. Uso: python3 -m unittest discover testes"""

import http.client
import importlib.util
import io
import json
import os
import sys
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from subprocess import CompletedProcess
from unittest import mock

RAIZ = Path(__file__).resolve().parent.parent
CAMINHO = RAIZ / "iso/config/includes.chroot/usr/local/lib/linia/servico.py"
sys.path.insert(0, str(CAMINHO.parent))
especificacao = importlib.util.spec_from_file_location("servico", CAMINHO)
servico = importlib.util.module_from_spec(especificacao)
especificacao.loader.exec_module(servico)

REDES = r"""
 :AA\:BB\:CC\:DD\:EE\:01:Casa:40:WPA2
*:AA\:BB\:CC\:DD\:EE\:02:Casa:80:WPA2
 :AA\:BB\:CC\:DD\:EE\:03:Cafe\: \\o/ <b>:90:
 :AA\:BB\:CC\:DD\:EE\:04:Firma:70:WPA2 802.1X
 :AA\:BB\:CC\:DD\:EE\:05::99:WPA2
""".strip("\n")


class Servico(unittest.TestCase):
    def setUp(self):
        temporaria = tempfile.TemporaryDirectory()
        self.addCleanup(temporaria.cleanup)
        self.comandos = []
        self.retorno = CompletedProcess([], 0, stdout="", stderr="")

        def falso(*comando, **_):
            self.comandos.append(comando)
            return self.retorno

        for alvo in (
            mock.patch.object(servico, "executar", falso),
            mock.patch.object(servico, "PAGINA", RAIZ / "interface/index.html"),
            mock.patch.dict(os.environ, XDG_RUNTIME_DIR=temporaria.name),
        ):
            alvo.start()
            self.addCleanup(alvo.stop)

        self.servidor = ThreadingHTTPServer(("127.0.0.1", 0), servico.Atendimento)
        self.host = f"127.0.0.1:{self.servidor.server_port}"
        alvo = mock.patch.object(servico, "ENDERECOS", {self.host})
        alvo.start()
        self.addCleanup(alvo.stop)
        threading.Thread(target=self.servidor.serve_forever, args=(0.02,), daemon=True).start()
        self.addCleanup(self.servidor.server_close)
        self.addCleanup(self.servidor.shutdown)

    def pedir(self, metodo, caminho, corpo=None, **cabecalhos):
        conexao = http.client.HTTPConnection(self.host, timeout=5)
        self.addCleanup(conexao.close)
        envio = {"X-LinIA": "1", **{k.replace("_", "-"): v for k, v in cabecalhos.items()}}
        conexao.request(metodo, caminho, None if corpo is None else json.dumps(corpo), envio)
        resposta = conexao.getresponse()
        return resposta.status, resposta.read()

    def test_redes_agrupa_e_preserva_nomes(self):
        lista = servico.ler_redes(REDES)
        self.assertEqual([r["nome"] for r in lista], ["Casa", r"Cafe: \o/ <b>", "Firma"])
        self.assertEqual(lista[0]["id"], "AA:BB:CC:DD:EE:02")
        self.assertTrue(lista[0]["ativa"])
        self.assertFalse(lista[1]["senha"])
        self.assertTrue(lista[2]["empresa"])

    def test_conectar(self):
        corpo = {"id": "AA:BB:CC:DD:EE:02", "senha": "segredo com espaço"}
        self.assertEqual(self.pedir("POST", "/api/conectar", corpo)[0], 200)
        self.assertEqual(self.comandos[-1][-3:], (corpo["id"], "password", corpo["senha"]))

    def test_conectar_recusa_opcao_disfarcada(self):
        for ponto in ("--help", "Casa", "", None, 5):
            self.assertEqual(self.pedir("POST", "/api/conectar", {"id": ponto})[0], 400)
        self.assertEqual(self.comandos, [])

    def test_senha_errada(self):
        self.retorno = CompletedProcess([], 4, stdout="", stderr="")
        codigo, corpo = self.pedir("POST", "/api/conectar", {"id": "AA:BB:CC:DD:EE:02"})
        self.assertEqual((codigo, json.loads(corpo)), (400, {"erro": "conexao_falhou"}))

    def test_outros_sites_nao_usam_a_api(self):
        acao = {"acao": "desligar"}
        self.assertEqual(self.pedir("POST", "/api/energia", acao, X_LinIA="")[0], 404)
        self.assertEqual(self.pedir("POST", "/api/energia", acao, Host="malicioso.test")[0], 404)
        self.assertEqual(self.pedir("GET", "/", Host="malicioso.test")[0], 404)
        self.assertEqual(self.comandos, [])

    def test_energia(self):
        self.assertEqual(self.pedir("POST", "/api/energia", {"acao": "reiniciar"})[0], 200)
        self.assertEqual(self.comandos, [("systemctl", "reboot")])
        self.assertEqual(self.pedir("POST", "/api/energia", {"acao": "halt"})[0], 400)
        self.assertEqual(self.pedir("POST", "/api/energia", {"acao": ["desligar"]})[0], 400)

    def test_idioma_reabre_so_quando_o_teclado_muda(self):
        codigo, corpo = self.pedir("POST", "/api/idioma", {"codigo": "pt-BR"})
        self.assertEqual((codigo, json.loads(corpo)), (200, {"reabrir": False}))
        self.assertEqual(self.comandos, [])
        corpo = self.pedir("POST", "/api/idioma", {"codigo": "en"})[1]
        self.assertEqual(json.loads(corpo), {"reabrir": True})
        self.assertEqual(self.comandos[0][0], "pkill")
        self.assertEqual(json.loads(self.pedir("GET", "/api/estado")[1])["idioma"], "en")
        self.assertEqual(self.pedir("POST", "/api/idioma", {"codigo": "../x"})[0], 400)

    def test_corpo_invalido(self):
        for corpo in ([], "texto", {"x": "a" * 5000}):
            self.assertEqual(self.pedir("POST", "/api/energia", corpo)[0], 400)

    def test_pagina(self):
        codigo, corpo = self.pedir("GET", "/")
        self.assertEqual(codigo, 200)
        self.assertIn(b"LinIA", corpo)

    def test_outro_usuario_nao_usa_a_api(self):
        with mock.patch.object(servico.os, "getuid", lambda: os.geteuid() + 1):
            self.assertEqual(self.pedir("GET", "/api/estado", **{"X-LinIA": "1"})[0], 404)
        self.assertEqual(self.pedir("GET", "/api/estado", **{"X-LinIA": "1"})[0], 200)


class Ligacao(unittest.TestCase):
    """Conversa com a IA e com o reparo, sem abrir janelas."""

    def usar(self, resposta):
        self.pedidos = []

        def falso(caminho, metodo, dados=None):
            self.pedidos.append((caminho, metodo, dados))
            return dict(resposta)

        temporaria = tempfile.TemporaryDirectory()
        self.addCleanup(temporaria.cleanup)
        self.janela = mock.Mock()
        for alvo in (
            mock.patch.object(servico, "pedir", falso),
            mock.patch.object(servico.subprocess, "Popen", self.janela),
            mock.patch.dict(os.environ, XDG_RUNTIME_DIR=temporaria.name),
            mock.patch.dict(servico.JANELA, processo=None),
        ):
            alvo.start()
            self.addCleanup(alvo.stop)

    def test_abre_so_paginas_oficiais(self):
        for endereco, aceito in (
            ("https://claude.ai/oauth/authorize?x=1", True),
            ("https://accounts.google.com/o/oauth2/auth", True),
            ("http://claude.ai/", False), ("https://claude.ai.exemplo.test/", False),
            ("https://claude.ai@exemplo.test/", False), ("https://x:y@claude.ai/", False),
            ("https://claude.ai:8443/", False), ("https://claude.ai:x/", False), ("file:///etc/passwd", False),
            ("--new-tab", False), ("https://claude.ai/\nhttps://exemplo.test", False), ("", False),
        ):
            with self.subTest(endereco):
                self.usar({"endereco": endereco})
                if aceito:
                    servico.entrar({})
                    self.assertEqual(self.janela.call_args[0][0][-1], endereco)
                else:
                    with self.assertRaises(servico.Erro):
                        servico.entrar({})
                    self.janela.assert_not_called()

    def test_endereco_de_login_nao_vai_para_a_tela(self):
        self.usar({"fase": "entrar", "endereco": "https://claude.ai/?state=segredo"})
        self.assertEqual(servico.ia(), {"fase": "entrar", "pagina": True})

    def test_decisao(self):
        self.usar({})
        servico.decidir({"id": "a", "corrigir": True})
        servico.decidir({"id": "a", "corrigir": False})
        self.assertEqual([p[1] for p in self.pedidos], ["confirmar", "novo"])
        for valor in (None, "sim", 1):
            with self.subTest(valor), self.assertRaises(servico.Erro):
                servico.decidir({"id": "a", "corrigir": valor})


class Adiantar(unittest.TestCase):
    def test_le_uma_vez_e_respeita_a_memoria(self):
        for livre, esperado in ((10**9, ["a", "b"]), (3000, ["a"])):
            lidos = []

            def abrir(caminho, *_, lidos=lidos, **__):
                lidos.append(caminho.name)
                return io.BytesIO(b"x")

            with (
                self.subTest(livre=livre),
                tempfile.TemporaryDirectory() as pasta,
                mock.patch.object(servico, "ADIANTADO", threading.Lock()),
                mock.patch.object(servico, "memoria_livre", lambda livre=livre: livre),
                mock.patch.object(servico, "PROGRAMAS", [Path(pasta) / n for n in ("falta", "a", "b")]),
            ):
                for nome in ("a", "b"):
                    (Path(pasta) / nome).write_bytes(b"x" * 1000)
                with mock.patch.object(Path, "open", abrir):
                    servico.adiantar()
                    servico.adiantar()
            self.assertEqual(lidos, esperado)


if __name__ == "__main__":
    unittest.main()

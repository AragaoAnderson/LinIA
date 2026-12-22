"""Testes do reparo, do canal e do agente, sem discos reais nem internet."""

import importlib
import json
import os
import pwd
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

LIB = Path(__file__).resolve().parent.parent / "iso/config/includes.chroot/usr/local/lib/linia"
sys.path.insert(0, str(LIB))
canal = importlib.import_module("canal")
mcp = importlib.import_module("mcp")
reparo = importlib.import_module("reparo")
agente = importlib.import_module("agente")

SHADOW = "root:$y$segredo:20000::::::"


class Temporario(unittest.TestCase):
    def setUp(self):
        temporaria = tempfile.TemporaryDirectory()
        self.addCleanup(temporaria.cleanup)
        self.pasta = Path(temporaria.name)

    def trocar(self, alvo, nome, valor):
        troca = mock.patch.object(alvo, nome, valor)
        troca.start()
        self.addCleanup(troca.stop)


class Leitura(Temporario):
    def setUp(self):
        super().setUp()
        self.raiz = self.pasta / "sda1"
        for caminho, texto in {
            "etc/shadow": SHADOW, "etc/fstab": "UUID=x / ext4 defaults 0 1\n", "home/ana/carta.txt": "oi",
            "etc/app.conf": "usuario=ana\npassword = abc123\n", "Windows/System32/config/SAM": "x",
            "usr/lib/ok": "certo", "cf/conf/config.xml": "<senha/>",
        }.items():
            (self.raiz / caminho).parent.mkdir(parents=True, exist_ok=True)
            (self.raiz / caminho).write_text(texto)
        self.trocar(reparo, "montar_leitura", lambda nome: self.raiz)

    def ler(self, caminho):
        return reparo.ler({"particao": "sda1", "caminho": caminho})["texto"]

    def test_bloqueia_senhas_e_arquivos_pessoais(self):
        (self.raiz / "etc/atalho").symlink_to("/etc/shadow")
        (self.raiz / "etc/casa").symlink_to("../home/ana")
        for caminho in ("/etc/shadow", "etc/atalho", "etc/../etc/shadow", "home/ana/carta.txt", "etc/casa/carta.txt",
                        "windows/system32/CONFIG/sam", "cf/conf/config.xml"):
            with self.subTest(caminho), self.assertRaises(reparo.Erro):
                self.ler(caminho)

    def test_links_nao_saem_do_disco(self):
        (self.raiz / "fora").symlink_to("/../../../../usr/lib/ok")
        self.assertEqual(self.ler("fora"), "certo")
        (self.raiz / "circulo").symlink_to("circulo")
        with self.assertRaises(reparo.Erro):
            self.ler("circulo")

    def test_remove_senhas_do_texto(self):
        texto = self.ler("etc/app.conf")
        self.assertIn("usuario=ana", texto)
        self.assertNotIn("abc123", texto)


class Planos(Temporario):
    def setUp(self):
        super().setUp()
        self.feitos = []
        self.trocar(reparo, "ACOES", {
            "boa": (("particao",), lambda d: None, lambda d: self.feitos.append(d["particao"]), 1),
            "ruim": (("particao",), lambda d: None, self.quebrar, 2),
            "negada": (("particao",), self.quebrar, lambda d: self.feitos.append("nunca"), 1)})
        self.plano = reparo.Plano()

    @staticmethod
    def quebrar(_):
        raise reparo.Erro("não deu")

    def propor(self, *acoes):
        self.plano.propor({"achado": "a", "causa": "b", "acoes": [{"acao": a, "particao": "sda1"} for a in acoes]})
        return self.plano.ver()["plano"]

    def esperar(self):
        fim = time.time() + 5
        while self.plano.ver()["plano"]["estado"] == "executando" and time.time() < fim:
            time.sleep(0.01)
        return self.plano.ver()["plano"]

    def test_so_executa_depois_de_confirmar(self):
        plano = self.propor("boa")
        self.assertEqual((plano["estado"], self.feitos), ("proposto", []))
        self.plano.confirmar({"id": plano["id"]})
        self.assertEqual(self.esperar()["estado"], "concluido")
        self.assertEqual(self.feitos, ["sda1"])
        with self.assertRaises(reparo.Erro):
            self.plano.confirmar({"id": plano["id"]})

    def test_recusado_ou_trocado_nao_executa(self):
        antigo = self.propor("boa")
        novo = self.propor("boa", "boa")
        with self.assertRaises(reparo.Erro):
            self.plano.confirmar({"id": antigo["id"]})
        self.plano.recusar({"id": novo["id"]})
        with self.assertRaises(reparo.Erro):
            self.plano.confirmar({"id": novo["id"]})
        self.assertEqual(self.feitos, [])

    def test_para_no_primeiro_erro(self):
        plano = self.propor("boa", "ruim", "boa")
        self.plano.confirmar({"id": plano["id"]})
        fim = self.esperar()
        self.assertEqual([a["estado"] for a in fim["acoes"]], ["feito", "falhou", "aguardando"])
        self.assertEqual((fim["estado"], fim["erro"]), ("falhou", "não deu"))

    def test_recusa_acoes_fora_da_lista(self):
        for acoes in (["rm -rf /"], ["negada"], [None]):
            with self.subTest(acoes), self.assertRaises(reparo.Erro):
                self.propor(*acoes)

    def test_ia_nao_confirma(self):
        for metodo in ("confirmar", "recusar", "novo", "ver"):
            with self.subTest(metodo), self.assertRaises(reparo.Erro):
                reparo.atender_ia(metodo, {})


class Canal(Temporario):
    def test_so_o_usuario_certo_conecta(self):
        eu = pwd.getpwuid(os.getuid()).pw_name
        outro = "nobody" if eu != "nobody" else "root"
        for usuario, aceita in ((eu, True), (outro, False)):
            caminho = self.pasta / usuario
            servidor = canal.atender(caminho, usuario, lambda m, d: {"eco": d}, reparo.Erro)
            self.addCleanup(servidor.server_close)
            self.addCleanup(servidor.shutdown)
            with self.subTest(usuario):
                if aceita:
                    self.assertEqual(canal.pedir(caminho, "x", {"a": 1}), {"eco": {"a": 1}})
                else:
                    with self.assertRaises((ValueError, OSError)):
                        canal.pedir(caminho, "x")

    def test_mcp_oferece_so_o_que_existe(self):
        self.assertEqual({f["name"] for f in mcp.FERRAMENTAS}, set(reparo.CONSULTAS))
        plano = next(f for f in mcp.FERRAMENTAS if f["name"] == "propor_plano")
        acoes = plano["inputSchema"]["properties"]["acoes"]["items"]["properties"]["acao"]["enum"]
        self.assertEqual(set(acoes), set(reparo.ACOES))


class Agente(Temporario):
    def setUp(self):
        super().setUp()
        self.trocar(agente, "CASA", self.pasta)
        self.trocar(agente, "TRABALHO", self.pasta)
        self.trocar(agente, "ENDERECO", self.pasta / "endereco")
        (self.pasta / ".local/bin").mkdir(parents=True)
        self.agente = agente.Agente()
        self.addCleanup(self.agente.parar)

    def programa(self, texto):
        caminho = self.pasta / ".local/bin/claude"
        caminho.write_text("#!/bin/sh\n" + texto)
        caminho.chmod(0o755)

    def esperar(self, *fases):
        fim = time.time() + 10
        while self.agente.ver()["fase"] not in fases and time.time() < fim:
            time.sleep(0.02)
        self.assertIn(self.agente.ver()["fase"], fases)
        return self.agente.ver()

    def test_login_e_diagnostico(self):
        self.programa('case "$1$2" in\nauthstatus) test -e "$HOME/entrou" ;;\n'
                      'authlogin) echo https://claude.ai/x > "$LINIA_ENDERECO"; sleep 0.5; touch "$HOME/entrou" ;;\n'
                      '*) printf "%s" "$2" > "$HOME/pedido" ;;\nesac\n')
        self.agente.escolher({"ia": "claude"})
        self.esperar("entrar")
        time.sleep(0.3)
        self.assertEqual(self.agente.ver()["endereco"], "https://claude.ai/x")
        self.assertEqual(self.esperar("pronta", "erro")["fase"], "pronta")
        self.agente.diagnosticar({"relato": "não liga", "idioma": "es"})
        self.assertEqual(self.esperar("pronta", "erro")["fase"], "pronta")
        pedido = (self.pasta / "pedido").read_text()
        self.assertIn("não liga", pedido)
        self.assertIn("español", pedido)

    def test_limite_de_uso(self):
        self.programa('[ "$1" = auth ] && exit 0\necho \'{"error":{"message":"Usage limit reached"}}\'; exit 1\n')
        self.agente.escolher({"ia": "claude"})
        self.esperar("pronta")
        self.agente.diagnosticar({"relato": "", "idioma": "en"})
        dados = self.esperar("erro")
        self.assertEqual((dados["erro"], dados["detalhe"]), ("limite", "Usage limit reached"))


if __name__ == "__main__":
    unittest.main()

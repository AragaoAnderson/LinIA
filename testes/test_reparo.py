"""Testes do reparo, do canal e do agente, sem discos reais nem internet."""

import importlib
import os
import pwd
import shutil
import subprocess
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
oficina = importlib.import_module("oficina")
reparo = importlib.import_module("reparo")
agente = importlib.import_module("agente")


class Temporario(unittest.TestCase):
    def setUp(self):
        temporaria = tempfile.TemporaryDirectory()
        self.addCleanup(temporaria.cleanup)
        self.pasta = Path(temporaria.name)

    def trocar(self, alvo, nome, valor):
        troca = mock.patch.object(alvo, nome, valor)
        troca.start()
        self.addCleanup(troca.stop)


class Segredos(unittest.TestCase):
    def test_remove_senhas_e_chaves(self):
        for texto, segredo in (
            ("root:$y$j9T$abc$DEF:20000::", "$y$j9T"), ("password = abc123", "abc123"), ("wpa_psk=xyz9", "xyz9"),
            ("<bcrypt-hash>$2y$10$abc</bcrypt-hash>", "$2y$10"), ("<prv>LS0tLS1CRUdJTi</prv>", "LS0tLS1"),
            ("<shared-secret>abc</shared-secret>", ">abc<"),
            ("a\n-----BEGIN OPENSSH PRIVATE KEY-----\nb3Blb\n-----END OPENSSH PRIVATE KEY-----\nz", "b3Blb"),
            ("-----BEGIN RSA PRIVATE KEY-----\ncortada", "cortada"),
        ):
            with self.subTest(texto):
                self.assertNotIn(segredo, reparo.limpar(texto))

    def test_mantem_o_que_ajuda_no_diagnostico(self):
        for texto in ("E: Unmet dependencies", "UUID=1b7c / ext4", "<version>23.3</version>", "$HOME $1", "Failed password for ana"):
            self.assertEqual(reparo.limpar(texto), texto)


@unittest.skipUnless(shutil.which("qemu-img"), "precisa do qemu-img")
class Copia(Temporario):
    """Gravação e volta, com um arquivo no lugar do disco."""

    def setUp(self):
        super().setUp()
        self.disco = self.pasta / "disco"
        self.original = os.urandom(3 * 1024 * 1024) + bytes(5 * 1024 * 1024)
        self.disco.write_bytes(self.original)
        self.oficina = oficina.Oficina(self.pasta / "copia", {"sda": (str(self.disco), 512)}, "")
        self.liberado = []

    def liberar(self, nome, gravar):
        self.liberado.append((nome, gravar))

    def mudar(self, *comandos):
        partes = [x for c in comandos for x in ("-c", c)]
        subprocess.run(["qemu-io", "-f", "qcow2", *partes, self.oficina.camada("sda")], check=True, capture_output=True)

    def test_grava_so_o_que_mudou_e_desfaz(self):
        self.assertEqual(self.oficina.mudancas(), {})
        self.mudar("write -P 7 1M 64k", "write -z 2M 128k", "write -P 9 7M 4k")
        self.assertEqual(self.disco.read_bytes(), self.original)
        self.assertEqual(set(self.oficina.mudancas()), {"sda"})
        self.oficina.gravar(self.liberar)
        esperado = bytearray(self.original)
        esperado[1 << 20:(1 << 20) + 65536] = b"\x07" * 65536
        esperado[2 << 20:(2 << 20) + 131072] = bytes(131072)
        esperado[7 << 20:(7 << 20) + 4096] = b"\x09" * 4096
        self.assertTrue(self.disco.read_bytes() == bytes(esperado))
        self.assertEqual(self.liberado, [("sda", True), ("sda", False)])
        self.oficina.desfazer(self.liberar)
        self.assertTrue(self.disco.read_bytes() == self.original)

    def test_falha_no_meio_devolve_o_original(self):
        self.mudar("write -P 7 0 64k", "write -P 8 6M 64k")
        gravar, vezes = os.pwrite, []

        def falhar(*dados):
            vezes.append(1)
            if len(vezes) == 2:
                raise OSError("disco com erro")
            return gravar(*dados)

        with mock.patch.object(oficina.os, "pwrite", falhar), self.assertRaises(oficina.Erro):
            self.oficina.gravar(self.liberar)
        self.assertTrue(self.disco.read_bytes() == self.original)
        self.assertTrue(self.oficina.intacto)
        self.assertEqual(self.liberado[-1], ("sda", False))


class OficinaFalsa:
    def __init__(self):
        self.feitos, self.muda, self.falha, self.intacto = [], {}, "", True

    def executar(self, ambiente, comando, limite):
        self.muda = {"sda": 10} if comando == "conserta" else self.muda
        return {"codigo": 0, "saida": "senha: abc"}

    def testar(self, uefi, segundos):
        return {"desligou_sozinho": False, "porta_serial": "login:", "imagem": "UE5H"}

    def mudancas(self):
        return self.muda

    def gravar(self, liberar):
        self.feitos.append("gravar")
        if self.falha:
            raise oficina.Erro(self.falha)

    def desfazer(self, liberar):
        self.feitos.append("desfazer")

    def matar(self):
        pass

    def descartar(self):
        self.feitos.append("descartar")


class Planos(unittest.TestCase):
    def setUp(self):
        self.oficina = OficinaFalsa()
        self.reparo = reparo.Reparo(lambda: self.oficina)

    def propor(self, *etapas):
        self.reparo.propor_plano({"achado": "a", "causa": "b", "etapas": list(etapas), "risco": "baixo"})
        return self.reparo.ver()["plano"]

    def consertar(self):
        self.reparo.executar({"comando": "conserta"})
        self.reparo.testar_inicio({})
        return self.propor("consertei")

    def esperar(self):
        fim = time.time() + 5
        while self.reparo.ver()["plano"]["estado"] in ("executando", "desfazendo") and time.time() < fim:
            time.sleep(0.01)
        return self.reparo.ver()["plano"]

    def test_so_grava_depois_de_confirmar_e_desfaz(self):
        plano = self.consertar()
        self.assertEqual((plano["estado"], plano["imagem"], self.oficina.feitos), ("proposto", True, []))
        self.reparo.confirmar({"id": plano["id"]})
        self.assertEqual(self.esperar()["estado"], "concluido")
        with self.assertRaises(reparo.Erro):
            self.reparo.confirmar({"id": plano["id"]})
        self.reparo.desfazer({"id": plano["id"]})
        self.assertEqual(self.esperar()["estado"], "desfeito")
        self.assertEqual(self.oficina.feitos, ["gravar", "desfazer"])

    def test_exige_mudanca_e_teste(self):
        with self.assertRaisesRegex(reparo.Erro, "testar_inicio"):
            self.propor("consertei")
        self.reparo.testar_inicio({})
        with self.assertRaisesRegex(reparo.Erro, "nada mudou"):
            self.propor("consertei")
        self.reparo.executar({"comando": "conserta"})
        with self.assertRaisesRegex(reparo.Erro, "testar_inicio"):
            self.propor("consertei")

    def test_nada_muda_depois_do_plano(self):
        self.consertar()
        for funcao, dados in ((self.reparo.executar, {"comando": "outra"}), (self.reparo.testar_inicio, {})):
            with self.assertRaises(reparo.Erro):
                funcao(dados)

    def test_recusado_nao_grava(self):
        plano = self.consertar()
        self.reparo.novo()
        with self.assertRaises(reparo.Erro):
            self.reparo.confirmar({"id": plano["id"]})
        self.assertEqual(self.oficina.feitos, ["descartar"])

    def test_sem_reparo_nao_pode_ser_confirmado(self):
        plano = self.propor()
        with self.assertRaises(reparo.Erro):
            self.reparo.confirmar({"id": plano["id"]})

    def test_mostra_a_falha(self):
        plano = self.consertar()
        self.oficina.falha = "sem memória"
        self.reparo.confirmar({"id": plano["id"]})
        fim = self.esperar()
        self.assertEqual((fim["estado"], fim["erro"], fim["intacto"]), ("falhou", "sem memória", True))

    def test_disco_incompleto_so_aceita_desfazer(self):
        plano = self.consertar()
        self.oficina.falha, self.oficina.intacto = "disco com erro", False
        self.reparo.confirmar({"id": plano["id"]})
        self.assertFalse(self.esperar()["intacto"])
        with self.assertRaises(reparo.Erro):
            self.reparo.novo()
        self.assertNotIn("descartar", self.oficina.feitos)
        self.oficina.intacto = True
        self.reparo.desfazer({"id": plano["id"]})
        self.assertEqual(self.esperar()["estado"], "desfeito")

    def test_ia_nao_confirma(self):
        for metodo in ("confirmar", "desfazer", "novo", "ver", "imagem", "rodar"):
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
        self.assertEqual({f["name"] for f in mcp.FERRAMENTAS}, set(reparo.DA_IA))

    def test_mcp_separa_a_imagem(self):
        with mock.patch.object(mcp.canal, "pedir", lambda *a: {"porta_serial": "ok", "imagem": "UE5H"}):
            texto, imagem = mcp.chamar({"name": "testar_inicio"})["content"]
        self.assertEqual((texto["text"], imagem["data"]), ("porta_serial: ok", "UE5H"))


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

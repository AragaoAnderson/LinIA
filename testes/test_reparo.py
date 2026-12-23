"""Testes do reparo, do canal e do agente, sem discos reais nem internet."""

import importlib
import json
import os
import pwd
import shutil
import subprocess
import sys
import tempfile
import threading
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
        self.chaves = {}

    def executar(self, ambiente, comando, limite, pessoais=False):
        self.pessoais = pessoais
        self.muda = {"sda": 10} if comando == "conserta" else self.muda
        return {"codigo": 0, "saida": "senha: abc"}

    def abrir(self, ambiente):
        self.feitos.append("abrir")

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


class MemoriaCheia(Temporario):
    def test_copia_incompleta_nao_vira_plano(self):
        copia = oficina.Oficina(self.pasta / "copia", {}, "/dev/null", None)
        copia.conferir_espaco()
        with mock.patch.object(oficina, "RESERVA", 1 << 62), self.assertRaisesRegex(oficina.Erro, "memória acabou"):
            copia.conferir_espaco()
        with self.assertRaisesRegex(oficina.Erro, "memória acabou"):  # continua valendo se o espaço voltar
            copia.mudancas()


class OficinaAdiantada(unittest.TestCase):
    def test_a_analise_aproveita_a_oficina_aberta(self):
        criadas = []

        def criar():
            criadas.append(OficinaFalsa())
            return criadas[-1]

        servico = reparo.Reparo(criar)
        servico.adiantar()
        self.assertEqual(criadas[0].feitos, ["abrir"])
        servico.novo()
        servico.executar({"comando": "ls"})
        self.assertEqual(len(criadas), 1)
        servico.novo()  # depois de usada, uma nova análise começa do zero
        self.assertIn("descartar", criadas[0].feitos)
        servico.executar({"comando": "ls"})
        self.assertEqual(len(criadas), 2)

    def test_falha_ao_adiantar_nao_impede_a_analise(self):
        servico = reparo.Reparo(OficinaFalsa)
        with mock.patch.object(OficinaFalsa, "abrir", side_effect=oficina.Erro("lenta")):
            servico.adiantar()
        self.assertEqual(servico.executar({"comando": "ls"})["codigo"], 0)


class PastasPessoais(unittest.TestCase):
    def setUp(self):
        self.oficina = OficinaFalsa()
        self.reparo = reparo.Reparo(lambda: self.oficina)
        troca = mock.patch.object(reparo, "REPARO", self.reparo)
        troca.start()
        self.addCleanup(troca.stop)

    def pedir(self, resposta):
        """A IA pede acesso e a pessoa responde na tela. Devolve o que a IA recebe."""
        recebido = []
        ia = threading.Thread(target=lambda: recebido.append(reparo.atender_ia("pedir_acesso_pessoal", {"motivo": "perfil"})))
        ia.start()
        for _ in range(200):
            acesso = reparo.atender_tela("ver", {})["acesso"]
            if acesso:
                break
            time.sleep(0.01)
        self.assertEqual((acesso["estado"], acesso["motivo"]), ("pedido", "perfil"))
        self.assertFalse(self.reparo.permitido(), "sem resposta, continua fechado")
        resposta(acesso["id"])
        ia.join(5)
        return recebido[0]["permitido"]

    def test_recusa_caminhos_que_o_kernel_nao_ve(self):
        for ambiente, texto in (
            ("linux", "mount /dev/mapper/ubuntu-home /mnt/x"), ("linux", "mount -o subvol=@home /dev/sda2 /mnt/x"),
            ("linux", "mount --bind /mnt/c/Users /tmp/x"), ("linux", "ntfscat /dev/sda3 Users/a/b"),
            ("linux", "debugfs -R 'cat /home/a/b' /dev/sda2"), ("linux", "mount -t ntfs3 -o nocase /dev/sda3 /mnt"),
            ("freebsd", "ls /tmp/z/home"), ("freebsd", "cat /mnt/root/.history"),
        ):
            with self.subTest(texto), self.assertRaisesRegex(reparo.Erro, "fechadas"):
                self.reparo.executar({"ambiente": ambiente, "comando": texto})
        for texto in ("mount /dev/sda2 /mnt; grep home /mnt/etc/fstab", "chroot /mnt apt-get -y -f install", "ls /mnt/Windows"):
            self.reparo.executar({"ambiente": "linux", "comando": texto})
            self.assertFalse(self.oficina.pessoais)

    def test_so_pede_depois_de_testar_o_sistema(self):
        with self.assertRaisesRegex(reparo.Erro, "testar_inicio"):
            reparo.atender_ia("pedir_acesso_pessoal", {"motivo": "curiosidade"})
        self.assertIsNone(reparo.atender_tela("ver", {})["acesso"])

    def test_a_ia_nao_responde_por_si(self):
        with self.assertRaises(reparo.Erro):
            reparo.atender_ia("responder_acesso", {"id": "x", "permitir": True})

    def test_pessoa_permite_e_vale_so_nesta_analise(self):
        reparo.atender_ia("testar_inicio", {})
        self.assertTrue(self.pedir(lambda i: reparo.atender_tela("responder_acesso", {"id": i, "permitir": True})))
        self.reparo.executar({"comando": "ls /mnt/home/ana"})
        self.assertTrue(self.oficina.pessoais)
        reparo.atender_tela("novo", {})
        self.assertFalse(self.reparo.permitido())

    def test_recusa_vale_ate_o_fim(self):
        reparo.atender_ia("testar_inicio", {})
        self.assertFalse(self.pedir(lambda i: reparo.atender_tela("responder_acesso", {"id": i, "permitir": False})))
        self.assertFalse(reparo.atender_ia("pedir_acesso_pessoal", {"motivo": "de novo"})["permitido"])

    def test_sem_resposta_ou_cancelado_e_nao(self):
        reparo.atender_ia("testar_inicio", {})
        with mock.patch.object(reparo, "ESPERA_DA_PESSOA", 0.05):
            self.assertFalse(reparo.atender_ia("pedir_acesso_pessoal", {"motivo": "perfil"})["permitido"])
        reparo.atender_tela("novo", {})
        reparo.atender_ia("testar_inicio", {})
        self.assertFalse(self.pedir(lambda i: reparo.atender_tela("novo", {})))


class ChaveDoDisco(unittest.TestCase):
    BOA = "-".join(["123456"] * 8)

    def setUp(self):
        self.oficina = OficinaFalsa()
        self.oficina.cifrado = lambda volume: {"tipo": "bitlocker", "bytes": "500000000000", "codigo": "8BC4A1F0"}
        self.oficina.limpar = lambda: None
        self.oficina.destrancar = self.destrancar
        self.tentadas = []
        self.reparo = reparo.Reparo(lambda: self.oficina)
        troca = mock.patch.object(reparo, "REPARO", self.reparo)
        troca.start()
        self.addCleanup(troca.stop)

    def destrancar(self, volume, chave):
        self.tentadas.append(chave)
        if chave != self.BOA:
            return ""
        self.oficina.chaves[volume] = chave
        return "/dev/mapper/linia-sda3"

    def pedir(self, *respostas):
        recebido = []
        ia = threading.Thread(target=lambda: recebido.append(reparo.atender_ia("pedir_chave", {"volume": "/dev/sda3"})))
        ia.start()
        for numero, resposta in enumerate(respostas):
            for _ in range(300):
                chave = reparo.atender_tela("ver", {})["chave"]
                if chave and chave["estado"] == "pedido" and chave["errada"] == bool(numero):
                    break
                time.sleep(0.01)
            self.assertEqual(chave["estado"], "pedido")
            resposta(chave["id"])
        ia.join(5)
        return recebido[0]

    @staticmethod
    def digitar(texto):
        return lambda i: reparo.atender_tela("responder_chave", {"id": i, "chave": texto})

    def test_abre_e_a_ia_nao_ve_a_chave(self):
        recebido = self.pedir(self.digitar("errada"), self.digitar(self.BOA.replace("-", " ")))
        self.assertEqual((recebido["aberto"], recebido["dispositivo"]), (True, "/dev/mapper/linia-sda3"))
        self.assertEqual(self.tentadas, ["errada", self.BOA])
        self.oficina.executar = lambda *_: {"codigo": 0, "saida": f"x {self.BOA} y"}
        visto = json.dumps([recebido, reparo.atender_tela("ver", {}), reparo.atender_ia("executar", {"comando": "dmsetup table"})])
        self.assertNotIn(self.BOA, visto)
        self.assertEqual(self.reparo.digitada, "")

    def test_sem_a_chave_nao_insiste(self):
        self.assertFalse(self.pedir(self.digitar(None))["aberto"])
        self.assertFalse(reparo.atender_ia("pedir_chave", {"volume": "/dev/sda3"})["aberto"])
        self.assertEqual(self.tentadas, [])

    def test_cancelar_encerra_o_pedido(self):
        self.assertFalse(self.pedir(lambda i: reparo.atender_tela("novo", {}))["aberto"])
        self.assertIsNone(reparo.atender_tela("ver", {})["chave"])

    def test_a_ia_nao_responde_nem_mexe_nas_chaves(self):
        with self.assertRaises(reparo.Erro):
            reparo.atender_ia("responder_chave", {"id": "x", "chave": "y"})
        for volume in ("sda3", "/dev/../etc/shadow", "/dev/sda3; id", None):
            with self.subTest(volume), self.assertRaises(reparo.Erro):
                reparo.atender_ia("pedir_chave", {"volume": volume})
        for texto in ("dmsetup table --showkeys", "cryptsetup luksDump --dump-volume-key /dev/sda3", "cryptsetup luksErase /dev/sda3",
                      "cryptsetup -q reencrypt /dev/sda3", "systemd-cryptenroll --wipe-slot=all /dev/sda3"):
            with self.subTest(texto), self.assertRaisesRegex(reparo.Erro, "criptografados"):
                self.reparo.executar({"comando": texto})
        self.reparo.executar({"comando": "cryptsetup luksDump /dev/sda3; cat /mnt/etc/crypttab"})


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
        self.trocar(agente, "INCLUIDAS", self.pasta / "incluidas")
        (self.pasta / "incluidas").mkdir()
        self.agente = agente.Agente()
        self.addCleanup(self.agente.parar)

    def programa(self, texto):
        caminho = self.pasta / "incluidas/claude"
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
        self.instalador("touch ../../baixou; exit 1")
        self.agente.escolher({"ia": "claude"})
        self.esperar("entrar")
        self.assertFalse((self.pasta / "baixou").exists(), "não pode baixar o que já veio na ISO")
        time.sleep(0.3)
        self.assertEqual(self.agente.ver()["endereco"], "https://claude.ai/x")
        self.assertEqual(self.esperar("pronta", "erro")["fase"], "pronta")
        self.agente.diagnosticar({"relato": "não liga", "idioma": "es"})
        self.assertEqual(self.esperar("pronta", "erro")["fase"], "pronta")
        pedido = (self.pasta / "pedido").read_text()
        self.assertIn("não liga", pedido)
        self.assertIn("español", pedido)

    def instalador(self, texto):
        alterado = {**agente.FERRAMENTAS["claude"], "instalar": texto}
        troca = mock.patch.dict(agente.FERRAMENTAS, claude=alterado)
        troca.start()
        self.addCleanup(troca.stop)

    NOVA = ("mkdir -p .local/bin; printf '#!/bin/sh\\necho nova >> %s/usos\\n' {} > .local/bin/claude; chmod +x .local/bin/claude")

    def test_baixa_so_quando_nao_veio_na_iso(self):
        self.instalador(self.NOVA.format(self.pasta))
        self.agente.escolher({"ia": "claude"})
        self.esperar("pronta")
        self.assertIn("nova", (self.pasta / "usos").read_text())

    def test_falha_do_download_aparece(self):
        self.instalador("echo sem espaço; exit 1")
        self.agente.escolher({"ia": "claude"})
        dados = self.esperar("erro")
        self.assertEqual((dados["erro"], dados["detalhe"]), ("instalacao", "sem espaço\n"))

    def test_atualiza_se_o_provedor_recusar_a_versao(self):
        self.programa('[ "$1" = auth ] && exit 0\necho "Error: this model requires a newer version"; exit 1\n')
        self.instalador(self.NOVA.format(self.pasta))
        self.agente.escolher({"ia": "claude"})
        self.esperar("pronta")
        self.assertFalse((self.pasta / "usos").exists())
        self.agente.diagnosticar({"relato": "", "idioma": "en"})
        self.assertEqual(self.esperar("pronta", "erro")["fase"], "pronta")
        self.assertTrue((self.pasta / "usos").exists())

    def test_pendrive_antigo_atualiza_sem_fazer_esperar(self):
        self.programa("exit 0\n")
        self.instalador("sleep 1; " + self.NOVA.format(self.pasta))
        for idade, atualiza in ((5, False), (40, True)):
            (self.pasta / "incluidas/data").write_text(str(int(time.time()) - idade * 86400))
            self.agente.escolher({"ia": "claude"})
            self.esperar("pronta")
            self.assertFalse((self.pasta / "novas/bin/claude").exists())
            time.sleep(2)
            self.assertEqual((self.pasta / "novas/bin/claude").exists(), atualiza)

    def test_limite_de_uso(self):
        self.programa('[ "$1" = auth ] && exit 0\necho \'{"error":{"message":"Usage limit reached"}}\'; exit 1\n')
        self.agente.escolher({"ia": "claude"})
        self.esperar("pronta")
        self.agente.diagnosticar({"relato": "", "idioma": "en"})
        dados = self.esperar("erro")
        self.assertEqual((dados["erro"], dados["detalhe"]), ("limite", "Usage limit reached"))


if __name__ == "__main__":
    unittest.main()

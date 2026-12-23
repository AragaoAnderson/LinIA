#!/usr/bin/python3
"""Serviço de diagnóstico e reparo do LinIA. É o único que acessa os discos.

Atende por dois canais separados:
  - ia.sock:   só o usuário da IA. Trabalha na oficina e propõe um plano.
  - tela.sock: só o usuário da interface. Vê, confirma, recusa ou desfaz.

A IA pode executar qualquer comando, mas só em uma cópia dos discos, dentro de
uma máquina virtual. Ela não tem como levar as mudanças aos discos reais.
"""

import json
import os
import re
import subprocess
import threading
import uuid
from pathlib import Path

import canal
from oficina import Erro, Oficina

BASE = Path("/run/linia-reparo")
MIDIA = "/run/live/medium"
USUARIO = "linia-oficina"
MAX_COMANDO = 1200
MEMORIA_DA_COPIA = "70%"
ESPERA_DA_PESSOA = 1800
# A oficina bloqueia as pastas pessoais. Isto recusa antes os caminhos que ela não reconhece:
# montar a pasta com outro nome, ler arquivos direto do disco e, no FreeBSD, montar sem passar pela proteção.
PESSOAIS = re.compile(
    r"\bmount\b[^\n;|&]*(?:home|users)\b|\b(?:ntfscat|ntfsls|ntfsundelete|debugfs|xfs_db|photorec|btrfs\s+restore)\b"
    r"|(?:nocase|ignore_case)\b|\bzdb\b|\bzfs\s+send\b", re.I)
PESSOAIS_FREEBSD = re.compile(
    r"(?<![\w.-])(?:/[\w.-]+)*/(?:home|root/\.)|\b(?:zdb|fsdb|mount_\w+)\b|/s?bin/(?:u?mount|zfs|zpool|bectl)\b|/rescue/|/tmp/w\b", re.I)
FECHADAS = ("as pastas pessoais estão fechadas. Investigue o sistema sem elas. Se o sistema estiver bom e a causa só puder "
            "estar nelas, use pedir_acesso_pessoal")
# Vale sempre, mesmo com as pastas abertas: a IA não lê nem troca as chaves dos discos.
CHAVES = re.compile(
    r"--showkeys|--dump-(?:volume|master)-key|\bluks(?:AddKey|RemoveKey|ChangeKey|ConvertKey|KillSlot|Erase|Format)\b"
    r"|\bcryptsetup\b[^\n;|&]*\b(?:erase|reencrypt|token|convert)\b|\bsystemd-cryptenroll\b|\bkeyctl\b|/proc/keys\b", re.I)
SEGREDOS = (
    (re.compile(r"\b(?:\d{6}-){7}\d{6}\b"), "[chave removida]"),
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.S), "[chave removida]"),
    (re.compile(r"\$(?:y|6|5|1|2[abxy]?|gy|7)\$[^\s:<\"']+"), "[senha removida]"),
    (re.compile(r"(?i)<([\w-]*(?:password|passwd|secret|hash|psk|pre-shared-key|privatekey|prv|token|apikey)[\w-]*)>[^<]+<"),
     r"<\1>[removido]<"),
    (re.compile(r"(?i)\b((?:[\w-]*(?:password|passwd|passphrase|secret|token|api[_-]?key|psk))|pwd|senha)(\s*[:=]\s*)[^\s,;]+"),
     r"\1\2[removido]"),
)


def limpar(texto):
    """Remove senhas e chaves conhecidas do que vai para a IA."""
    for padrao, troca in SEGREDOS:
        texto = padrao.sub(troca, texto)
    return texto


def comando(*partes, limite=60):
    try:
        return subprocess.run([str(p) for p in partes], capture_output=True, text=True, errors="replace",
                              timeout=limite, check=False, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as falha:
        raise Erro(f"{partes[0]} não respondeu") from falha


# ---------------------------------------------------------------- discos

def discos():
    """Discos do computador com suas partições, sem o pendrive do LinIA."""
    saida = comando("lsblk", "--json", "-b", "-e", "2,7,11", "-o",
                    "NAME,PATH,SIZE,TYPE,FSTYPE,LABEL,UUID,PARTTYPENAME,MODEL,LOG-SEC,MOUNTPOINTS")
    achados = {}
    for item in json.loads(saida.stdout or "{}").get("blockdevices", []):
        partes = [item]
        for parte in partes:
            partes += parte.get("children", [])
        proprio = any((m or "").startswith("/run/live") for p in partes for m in p["mountpoints"])
        if item["type"] == "disk" and item["size"] and not proprio and not item["name"].startswith("zram"):
            achados[item["name"]] = item
    return achados


def liberar(nome, gravar):
    """O kernel recusa qualquer gravação nos discos, exceto durante um reparo confirmado."""
    comando("blockdev", "--setrw" if gravar else "--setro", f"/dev/{nome}")


def saude(caminho):
    try:
        dados = json.loads(comando("smartctl", "--json", "-H", "-A", caminho).stdout or "{}")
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
        "nvme_desgaste": nvme.get("percentage_used"), "nvme_erros_de_midia": nvme.get("media_errors")}


def midia():
    """Dispositivo de onde o LinIA iniciou."""
    origem = comando("findmnt", "-no", "SOURCE", MIDIA).stdout.strip()
    if not origem:
        raise Erro("não encontrei o pendrive do LinIA")
    return origem


# ----------------------------------------------------------------- plano

class Reparo:
    """Um atendimento por vez: a oficina, o plano e o andamento."""

    def __init__(self, criar=None):
        self.criar = criar or self.criar_oficina
        self.trava = threading.Lock()   # dados mostrados na tela
        self.uso = threading.Lock()     # oficina e discos
        self.oficina = None
        self.atual = None
        self.passos = []
        self.adiantada = False          # aberta antes da análise e ainda sem uso
        self.acesso = None              # pedido para abrir as pastas pessoais
        self.chave = None               # pedido da chave de um volume criptografado
        self.digitada = ""              # chave que a pessoa acabou de digitar
        self.resposta = threading.Condition(self.trava)
        self.teste = None               # último teste, se nada mudou depois dele

    @staticmethod
    def criar_oficina():
        achados = discos()
        for nome in achados:
            liberar(nome, False)
        return Oficina(BASE / "copia" / uuid.uuid4().hex[:8], {n: (d["path"], d["log-sec"]) for n, d in achados.items()},
                       midia(), USUARIO)

    def aberta(self):
        with self.trava:
            if self.atual:
                raise Erro("o plano já foi registrado. Encerre agora com uma frase curta")
        if not self.oficina:
            self.oficina = self.criar()
        self.adiantada = False
        return self.oficina

    def preparar(self, _=None):
        """Abre a oficina enquanto a pessoa entra na conta, para a análise não esperar por ela."""
        threading.Thread(target=self.adiantar, daemon=True).start()
        return {}

    def adiantar(self):
        with self.uso:
            if self.oficina or self.atual:
                return
            try:
                self.oficina = self.criar()
                self.adiantada = True
                self.oficina.abrir("linux")
                print("oficina: pronta", flush=True)
            except Exception as falha:  # sem problema: ela abre quando a IA precisar
                print("oficina: não abriu antes da análise:", falha, flush=True)

    # -------------------------------------------------- pedidos da IA

    def inventario(self, _):
        lista = []
        for item in discos().values():
            particoes = [
                {"nome": p["name"], "gb": round((p["size"] or 0) / 1e9, 2), "formato": p["fstype"],
                 "rotulo": p["label"], "tipo": p["parttypename"]} for p in item.get("children", [])]
            lista.append({"disco": item["name"], "modelo": item["model"], "gb": round(item["size"] / 1e9, 1),
                          "formato": item["fstype"], "saude": saude(item["path"]), "particoes": particoes})
        return {"inicializacao": "uefi" if Path("/sys/firmware/efi").is_dir() else "bios", "discos": lista}

    def executar(self, dados):
        texto, limite = dados.get("comando"), dados.get("limite_segundos", 120)
        if not isinstance(texto, str) or not texto.strip() or len(texto) > 60000:
            raise Erro("'comando' deve ser um texto com até 60 mil caracteres")
        if not isinstance(limite, int) or not 1 <= limite <= MAX_COMANDO:
            raise Erro(f"'limite_segundos' deve ficar entre 1 e {MAX_COMANDO}")
        if CHAVES.search(texto):
            raise Erro("as senhas e chaves de discos criptografados não podem ser lidas nem trocadas. Para abrir um volume, use pedir_chave")
        ambiente, abertas = dados.get("ambiente", "linux"), self.permitido()
        if not abertas and (PESSOAIS.search(texto) or ambiente == "freebsd" and PESSOAIS_FREEBSD.search(texto)):
            raise Erro(FECHADAS + (". No FreeBSD, chame mount, umount, zfs, zpool e bectl sem o caminho, e use mount -t em vez de "
                                   "mount_msdosfs e parecidos" if ambiente == "freebsd" else ""))
        oficina = self.aberta()
        self.teste = None
        saida = oficina.executar(ambiente, texto, limite, abertas)
        for chave in oficina.chaves.values():
            if len(chave) >= 6:  # uma senha curta apagaria trechos comuns da saída
                saida["saida"] = saida["saida"].replace(chave, "[chave removida]")
        saida["saida"] = limpar(saida["saida"])
        return saida

    def permitido(self):
        with self.trava:
            return bool(self.acesso) and self.acesso["estado"] == "permitido"

    def pedir_acesso_pessoal(self, dados):
        """Pergunta à pessoa, na tela, e espera. Sem resposta, vale como não."""
        motivo = dados.get("motivo")
        if not isinstance(motivo, str) or not motivo.strip():
            raise Erro("explique o 'motivo' em uma frase simples")
        with self.resposta:
            if self.atual:
                raise Erro("o plano já foi registrado")
            if "testar_inicio" not in self.passos:
                raise Erro("primeiro investigue o sistema e use testar_inicio. O acesso só é pedido se o sistema estiver bom")
            if not self.acesso:
                self.acesso = {"id": uuid.uuid4().hex, "estado": "pedido", "motivo": motivo.strip()[:600]}
            pedido = self.acesso
            self.resposta.wait_for(lambda: pedido["estado"] != "pedido", ESPERA_DA_PESSOA)
            if pedido["estado"] == "pedido":
                pedido["estado"] = "recusado"
            if pedido["estado"] == "permitido":
                return {"permitido": True, "aviso": "Abra só o que for necessário para este defeito."}
        return {"permitido": False, "aviso": "A pessoa não permitiu. Não insista. Conclua com o que já sabe."}

    def pedir_chave(self, dados):
        """Pede à pessoa, na tela, a chave de um volume criptografado e o abre. A IA não recebe a chave."""
        volume = dados.get("volume")
        if not isinstance(volume, str) or not re.fullmatch(r"/dev/[\w./+-]{1,120}", volume) or ".." in volume:
            raise Erro("'volume' deve ser um dispositivo, como /dev/sda3")
        negado = {"aberto": False, "aviso": "A pessoa não tem a chave ou preferiu não abrir. Não insista. Conclua com o que já sabe "
                  "e explique em orientacao que o volume precisa da chave."}
        with self.trava:
            if self.chave and self.chave["estado"] in ("pedido", "abrindo"):
                raise Erro("já há um pedido de chave na tela")
            if self.chave and self.chave["volume"] == volume and self.chave["estado"] == "recusado":
                return negado
        with self.uso:
            visto = self.aberta().cifrado(volume)
        pedido = {"id": uuid.uuid4().hex, "estado": "pedido", "volume": volume, "tipo": visto["tipo"],
                  "gb": round(int(visto["bytes"]) / 1e9, 1), "codigo": visto.get("codigo", ""), "errada": False}
        with self.trava:
            self.chave = pedido
        try:
            with self.uso:  # religa enquanto a pessoa digita, para o volume abrir logo
                if pedido["estado"] != "recusado":
                    self.aberta().limpar()
        except Erro as falha:
            print("oficina: não religou para receber a chave:", falha, flush=True)
        while True:
            with self.resposta:
                self.resposta.wait_for(lambda: pedido["estado"] != "pedido", ESPERA_DA_PESSOA)
                if pedido["estado"] != "abrindo":
                    pedido["estado"] = "recusado"
                    return negado
                digitada, self.digitada = self.digitada, ""
            try:
                with self.uso:
                    if pedido["estado"] != "abrindo":  # a pessoa cancelou enquanto a oficina estava ocupada
                        return negado
                    self.teste = None
                    aberto = self.aberta().destrancar(volume, digitada)
            except Erro:
                with self.trava:
                    pedido["estado"] = "falhou"
                raise
            with self.trava:
                if pedido["estado"] != "abrindo":  # a pessoa cancelou enquanto abria
                    return negado
                pedido.update(estado="aberto" if aberto else "pedido", errada=not aberto)
            if aberto:
                return {"aberto": True, "dispositivo": aberto,
                        "aviso": "Ele é reaberto sozinho sempre que a oficina liga. O LVM dentro dele já está ativo. "
                                 "A oficina foi religada: monte de novo o que precisar."}

    def testar_inicio(self, dados):
        segundos = dados.get("segundos", 60)
        if not isinstance(segundos, int) or not 5 <= segundos <= 600:
            raise Erro("'segundos' deve ficar entre 5 e 600")
        uefi = dados.get("uefi", Path("/sys/firmware/efi").is_dir())
        self.teste = self.aberta().testar(bool(uefi), segundos)
        return {**self.teste, "porta_serial": limpar(self.teste["porta_serial"])}

    def propor_plano(self, dados):
        textos = {}
        for campo in ("achado", "causa", "sistema", "orientacao"):
            valor = dados.get(campo, "")
            if not isinstance(valor, str) or (campo in ("achado", "causa") and not valor.strip()):
                raise Erro(f"preencha '{campo}' com um texto")
            textos[campo] = valor.strip()[:900]
        etapas, risco = dados.get("etapas", []), dados.get("risco", "medio")
        if not isinstance(etapas, list) or len(etapas) > 10 or not all(isinstance(e, str) and e.strip() for e in etapas):
            raise Erro("'etapas' deve ser uma lista com até 10 textos")
        if risco not in ("baixo", "medio", "alto"):
            raise Erro("'risco' deve ser baixo, medio ou alto")
        mudancas, imagem = {}, ""
        if etapas:
            oficina = self.aberta()
            if not self.teste:
                raise Erro("use testar_inicio depois da última mudança e antes de propor o plano")
            mudancas = oficina.mudancas()
            if not mudancas:
                raise Erro("nada mudou na cópia dos discos. Faça o reparo com executar ou envie 'etapas' vazia")
            imagem = self.teste["imagem"]
        with self.trava:
            if self.atual:
                raise Erro("o plano já foi registrado")
            self.atual = {
                "id": uuid.uuid4().hex, "estado": "proposto", "erro": "", "intacto": True, "risco": risco, "imagem": imagem,
                "etapas": [e.strip()[:300] for e in etapas], "mudancas": mudancas, **textos}
        return {"registrado": True, "aviso": "A pessoa vai decidir na tela. Encerre agora com uma frase curta."}

    # ------------------------------------------------ pedidos da tela

    def ver(self, _=None):
        with self.trava:
            plano = dict(self.atual) if self.atual else None
            if plano:
                plano["imagem"] = bool(plano["imagem"])
            return {"passos": list(self.passos), "plano": plano, "acesso": dict(self.acesso) if self.acesso else None,
                    "chave": dict(self.chave) if self.chave else None}

    def responder_acesso(self, dados):
        with self.resposta:
            if not self.acesso or self.acesso["id"] != dados.get("id") or self.acesso["estado"] != "pedido":
                raise Erro("este pedido não está mais disponível")
            self.acesso["estado"] = "permitido" if dados.get("permitir") is True else "recusado"
            self.resposta.notify_all()
        return {}

    def responder_chave(self, dados):
        """Recebe a chave digitada na tela. Sem chave, a pessoa preferiu não abrir."""
        chave = dados.get("chave")
        if chave is not None and (not isinstance(chave, str) or not 0 < len(chave) <= 512 or re.search(r"[\r\n\0]", chave)):
            raise Erro("chave_invalida")
        with self.resposta:
            if not self.chave or self.chave["id"] != dados.get("id") or self.chave["estado"] != "pedido":
                raise Erro("este pedido não está mais disponível")
            if chave and self.chave["tipo"] == "bitlocker":
                numeros = re.sub(r"[\s-]", "", chave)
                if re.fullmatch(r"\d{48}", numeros):
                    chave = "-".join(numeros[i:i + 6] for i in range(0, 48, 6))
            self.digitada = chave or ""
            self.chave["estado"] = "abrindo" if chave else "recusado"
            self.resposta.notify_all()
        return {}

    def imagem(self, _=None):
        with self.trava:
            return {"imagem": self.atual["imagem"] if self.atual else ""}

    def novo(self, _=None):
        with self.trava:
            if self.atual and self.atual["estado"] in ("executando", "desfazendo"):
                raise Erro("um reparo está em andamento")
            if self.atual and self.atual["estado"] == "falhou" and not self.atual["intacto"]:
                raise Erro("o disco ficou incompleto. Use Desfazer antes de começar outra análise")
            if self.acesso and self.acesso["estado"] == "pedido":
                self.acesso["estado"] = "recusado"
            if self.chave and self.chave["estado"] in ("pedido", "abrindo"):
                self.chave["estado"] = "recusado"
            self.digitada = ""
            self.resposta.notify_all()
        if self.adiantada:
            with self.trava:
                self.acesso, self.chave, self.passos = None, None, []
            return {}
        if self.oficina:
            self.oficina.matar()  # interrompe um comando que ainda esteja rodando
        with self.uso:
            if self.oficina:
                self.oficina.descartar()
            self.oficina = self.teste = None
            with self.trava:
                self.atual, self.acesso, self.chave, self.passos = None, None, None, []
        return {}

    def mudar(self, dados, antes, depois):
        with self.trava:
            if not self.atual or self.atual["id"] != dados.get("id") or self.atual["estado"] not in antes:
                raise Erro("este plano não está mais disponível")
            if not self.atual["etapas"]:
                raise Erro("este plano não tem reparos")
            self.atual["estado"] = depois

    def confirmar(self, dados):
        self.mudar(dados, ("proposto",), "executando")
        threading.Thread(target=self.rodar, args=("gravar", "concluido"), daemon=True).start()
        return {}

    def desfazer(self, dados):
        with self.trava:
            if self.atual and self.atual["estado"] == "falhou" and self.atual["intacto"]:
                raise Erro("nada foi alterado, então não há o que desfazer")
        self.mudar(dados, ("concluido", "falhou"), "desfazendo")
        threading.Thread(target=self.rodar, args=("desfazer", "desfeito"), daemon=True).start()
        return {}

    def rodar(self, acao, final):
        erro = ""
        with self.uso:
            try:
                getattr(self.oficina, acao)(liberar)
            except Exception as falha:  # toda falha precisa chegar à tela
                final, erro = "falhou", str(falha)[:1500]
        print("reparo:", acao, final, erro, flush=True)
        with self.trava:
            self.atual.update(estado=final, erro=erro, intacto=self.oficina.intacto)


REPARO = Reparo()
DA_IA = ("inventario", "executar", "testar_inicio", "pedir_acesso_pessoal", "pedir_chave", "propor_plano")
DA_TELA = ("ver", "imagem", "novo", "confirmar", "desfazer", "responder_acesso", "responder_chave", "preparar")


def atender_ia(metodo, dados):
    if metodo not in DA_IA:
        raise Erro("método desconhecido")
    with REPARO.trava:
        if metodo not in REPARO.passos:
            REPARO.passos.append(metodo)
    print("IA:", metodo, json.dumps(dados, ensure_ascii=False)[:4000], flush=True)
    if metodo in ("inventario", "pedir_acesso_pessoal", "pedir_chave"):  # não prendem a oficina enquanto esperam a pessoa
        return getattr(REPARO, metodo)(dados)
    with REPARO.uso:
        return getattr(REPARO, metodo)(dados)


def atender_tela(metodo, dados):
    if metodo not in DA_TELA:
        raise Erro("método desconhecido")
    return getattr(REPARO, metodo)(dados)


if __name__ == "__main__":
    os.umask(0o022)
    (BASE / "copia").mkdir(parents=True, exist_ok=True)
    comando("mount", "-t", "tmpfs", "-o", f"size={MEMORIA_DA_COPIA},mode=755", "tmpfs", BASE / "copia")
    for disco in discos():
        liberar(disco, False)
    canal.atender(BASE / "ia.sock", "linia-ia", atender_ia, Erro)
    canal.atender(BASE / "tela.sock", "linia", atender_tela, Erro)
    threading.Event().wait()

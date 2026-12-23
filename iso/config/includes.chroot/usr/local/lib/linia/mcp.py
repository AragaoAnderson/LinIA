#!/usr/bin/python3
"""Ponte MCP: apresenta à IA as ferramentas do serviço de reparo."""

import json
import sys

import canal

SOCKET = "/run/linia-reparo/ia.sock"


def ferramenta(nome, descricao, propriedades=None, obrigatorios=()):
    return {
        "name": nome, "description": descricao,
        "inputSchema": {"type": "object", "properties": propriedades or {}, "required": list(obrigatorios)},
        "annotations": {"destructiveHint": False, "openWorldHint": False}}


FERRAMENTAS = [
    ferramenta("inventario", "Lista discos, partições e a saúde de cada disco. Comece por aqui."),
    ferramenta("executar", "Executa comandos de shell como root na oficina: uma máquina virtual com uma CÓPIA dos discos. "
               "Nada aqui muda o computador, então pode montar, editar, consertar e experimentar à vontade. As mudanças "
               "ficam na cópia entre um comando e outro, mas montagens e /tmp se perdem ao trocar de ambiente ou testar.", {
        "ambiente": {"type": "string", "enum": ["linux", "freebsd"], "description":
            "linux: Debian com ferramentas para Linux e Windows. freebsd: para pfSense, OPNsense e outros FreeBSD (ZFS e UFS)"},
        "comando": {"type": "string", "description": "Script de shell. Use opções que não façam perguntas"},
        "limite_segundos": {"type": "integer", "minimum": 1, "maximum": 1200, "default": 120}}, ["ambiente", "comando"]),
    ferramenta("testar_inicio", "Liga o computador a partir da cópia, sem guardar nada, e devolve a imagem da tela e o "
               "texto da porta serial. Use para ver o defeito e, obrigatoriamente, depois da última mudança.", {
        "uefi": {"type": "boolean", "description": "true para UEFI, false para BIOS. O padrão é o modo deste computador"},
        "segundos": {"type": "integer", "minimum": 5, "maximum": 600, "default": 60,
                     "description": "Quanto esperar antes de olhar a tela. Windows costuma precisar de 120 ou mais"}}),
    ferramenta("pedir_acesso_pessoal", "Pede à pessoa, na tela, permissão para abrir as pastas pessoais (Users, /home e "
               "partições de dados), que ficam fechadas. Use só depois de verificar o sistema e concluir que ele está bom e "
               "que a causa só pode estar nelas. Espera a resposta. Se for não, conclua sem elas.", {
        "motivo": {"type": "string", "description": "O que você precisa olhar e por quê, em uma frase simples"}}, ["motivo"]),
    ferramenta("pedir_chave", "Pede à pessoa, na tela, a chave de um volume com BitLocker ou LUKS e o abre na oficina. Você não "
               "recebe a chave, só o dispositivo já aberto. Use logo que encontrar o sistema em um volume criptografado.", {
        "volume": {"type": "string", "description": "O volume criptografado na oficina, como /dev/sda3"}}, ["volume"]),
    ferramenta("propor_plano", "Mostra à pessoa o que foi encontrado e o que foi corrigido na cópia. Se ela aceitar, o LinIA "
               "leva exatamente essas mudanças ao disco real. Use uma vez, no final. Se não conseguiu corrigir, envie "
               "'etapas' vazia e explique em 'orientacao'.", {
        "achado": {"type": "string", "description": "O problema em uma frase curta, sem termos técnicos"},
        "causa": {"type": "string", "description": "A causa, em linguagem simples"},
        "sistema": {"type": "string", "description": "Nome e versão do sistema com defeito"},
        "etapas": {"type": "array", "maxItems": 10, "items": {"type": "string"},
                   "description": "O que foi corrigido, uma frase simples por item"},
        "risco": {"type": "string", "enum": ["baixo", "medio", "alto"]},
        "orientacao": {"type": "string", "description": "Avisos para a pessoa, ou o que fazer se não houver reparo"}},
        ["achado", "causa", "etapas", "risco"]),
]


def chamar(parametros):
    try:
        resposta = canal.pedir(SOCKET, parametros["name"], parametros.get("arguments"))
        imagem = resposta.pop("imagem", "")
        # Texto direto, sem JSON, para a saída dos comandos ficar legível.
        texto = "\n".join(f"{k}: {v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)}" for k, v in resposta.items())
        conteudo = [{"type": "text", "text": texto}]
        if imagem:
            conteudo.append({"type": "image", "data": imagem, "mimeType": "image/png"})
        return {"content": conteudo, "isError": False}
    except (RuntimeError, OSError, ValueError, KeyError) as erro:
        return {"content": [{"type": "text", "text": f"Erro: {erro}"}], "isError": True}


def responder(pedido):
    metodo, parametros = pedido.get("method"), pedido.get("params") or {}
    if metodo == "initialize":
        return {"protocolVersion": parametros.get("protocolVersion", "2025-06-18"),
                "capabilities": {"tools": {}}, "serverInfo": {"name": "linia", "version": "1"}}
    if metodo == "tools/list":
        return {"tools": FERRAMENTAS}
    if metodo == "tools/call":
        return chamar(parametros)
    if metodo == "ping":
        return {}
    return None


def principal():
    for linha in sys.stdin:
        try:
            pedido = json.loads(linha)
        except ValueError:
            continue
        if not isinstance(pedido, dict) or "id" not in pedido:
            continue
        resultado = responder(pedido)
        saida = {"jsonrpc": "2.0", "id": pedido["id"]}
        if resultado is None:
            saida["error"] = {"code": -32601, "message": "método desconhecido"}
        else:
            saida["result"] = resultado
        print(json.dumps(saida, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    principal()

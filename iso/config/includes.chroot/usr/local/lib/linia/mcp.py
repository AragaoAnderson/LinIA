#!/usr/bin/python3
"""Ponte MCP: apresenta à IA as consultas do serviço de reparo. Não executa nada."""

import json
import sys

import canal

SOCKET = "/run/linia-reparo/ia.sock"
PARTICAO = {"type": "string", "description": "Nome da partição, como sda2"}
CAMINHO = {"type": "string", "description": "Caminho dentro da partição"}


def ferramenta(nome, descricao, propriedades=None, obrigatorios=()):
    return {
        "name": nome, "description": descricao,
        "inputSchema": {"type": "object", "properties": propriedades or {}, "required": list(obrigatorios)},
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False}}


FERRAMENTAS = [
    ferramenta("inventario", "Lista discos, partições e a saúde de cada disco. Comece por aqui."),
    ferramenta("sistemas", "Identifica os sistemas instalados: Windows, Linux ou FreeBSD/pfSense."),
    ferramenta("boot", "Examina a inicialização de um sistema: kernels, initramfs, GRUB, fstab, pacotes "
               "incompletos, arquivos do Windows, partições EFI e entradas UEFI.", {"particao": PARTICAO}, ["particao"]),
    ferramenta("registros", "Mostra erros e atualizações recentes de um sistema.", {"particao": PARTICAO}, ["particao"]),
    ferramenta("listar", "Lista uma pasta. Pastas pessoais são bloqueadas.",
               {"particao": PARTICAO, "caminho": CAMINHO}, ["particao", "caminho"]),
    ferramenta("ler", "Lê um arquivo de texto. Arquivos pessoais ou com senhas são bloqueados.",
               {"particao": PARTICAO, "caminho": CAMINHO, "do_fim": {"type": "boolean", "description": "Ler o final"}},
               ["particao", "caminho"]),
    ferramenta("propor_plano", "Registra o diagnóstico e o plano de reparo para a pessoa decidir na tela. Use uma vez, "
               "no final. Nada é executado. Se nenhuma ação resolver, envie 'acoes' vazia e explique em 'orientacao'.", {
        "achado": {"type": "string", "description": "O problema em uma frase curta, sem termos técnicos"},
        "causa": {"type": "string", "description": "A causa provável, em linguagem simples"},
        "sistema": {"type": "string", "description": "Nome do sistema com defeito"},
        "orientacao": {"type": "string", "description": "O que a pessoa pode fazer se não houver reparo automático"},
        "acoes": {"type": "array", "maxItems": 8, "items": {
            "type": "object", "required": ["acao", "particao"], "properties": {
                "acao": {"type": "string", "description":
                    "linux_initramfs (particao, kernel): recria o initramfs de um kernel; "
                    "linux_menu (particao): recria o menu do GRUB; "
                    "linux_grub (particao): reinstala o GRUB no disco; "
                    "linux_pacotes (particao): conclui pacotes interrompidos no Debian/Ubuntu; "
                    "linux_fstab (particao, linha): desativa uma linha do fstab cujo disco não existe; "
                    "verificar_ext (particao): corrige erros de ext2/3/4; "
                    "verificar_ntfs (particao): corrige erros simples de NTFS; "
                    "windows_boot (particao, efi): restaura os arquivos .efi de boot do Windows",
                    "enum": ["linux_initramfs", "linux_menu", "linux_grub", "linux_pacotes", "linux_fstab",
                             "verificar_ext", "verificar_ntfs", "windows_boot"]},
                "particao": PARTICAO, "kernel": {"type": "string"}, "linha": {"type": "integer"},
                "efi": {"type": "string", "description": "Partição EFI"}}}}},
        ["achado", "causa", "acoes"]),
]


def chamar(parametros):
    try:
        resposta = canal.pedir(SOCKET, parametros["name"], parametros.get("arguments"))
        texto, falhou = json.dumps(resposta, ensure_ascii=False), False
    except (RuntimeError, OSError, ValueError, KeyError) as erro:
        texto, falhou = f"Erro: {erro}", True
    return {"content": [{"type": "text", "text": texto}], "isError": falhou}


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

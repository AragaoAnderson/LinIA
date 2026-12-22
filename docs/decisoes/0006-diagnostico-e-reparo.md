# 0006: diagnóstico e reparo com permissões separadas

- **Data:** 22/12/2026
- **Situação:** aceita e testada em máquina virtual, ainda sem uma IA real

## Decisão

Três serviços, cada um com o seu usuário:

| Serviço | Usuário | Pode | Não pode |
|---|---|---|---|
| Interface (`servico.py`) | `linia` | Mostrar o plano e enviar a decisão da pessoa | Abrir discos ou se passar pela IA |
| Agente (`agente.py`) | `linia-ia` | Baixar, abrir o login e executar a ferramenta oficial da IA | Abrir discos, ver a tela ou confirmar planos |
| Reparo (`reparo.py`) | `root` | Ler os discos e executar o plano confirmado | Acessar a internet |

O reparo atende em dois canais. O da IA só lê e propõe. O da tela só mostra, confirma ou recusa. O sistema informa qual usuário está do outro lado, e os demais são recusados. A página da interface faz a mesma conferência, para que a IA não confirme um plano por ela.

## Leitura

- Todos os discos ficam protegidos contra gravação pelo kernel, exceto durante um reparo confirmado.
- A IA usa sete ferramentas via MCP: `inventario`, `sistemas`, `boot`, `registros`, `listar`, `ler` e `propor_plano`.
- Pastas pessoais e arquivos conhecidos de senhas ou chaves são bloqueados. Isso inclui `shadow`, `SAM` e o `config.xml` do pfSense.
- Valores depois de palavras como `password` e `token` são removidos dos textos. Esse filtro reduz o risco, mas não reconhece todo segredo possível.

## Reparo

A IA não envia comandos. Ela escolhe ações de uma lista fixa, e o serviço confere cada parâmetro ao propor e de novo ao executar:

| Ação | O que faz | Cópia antes de mudar |
|---|---|---|
| `linux_initramfs` | Recria o initramfs de um kernel | Sim |
| `linux_menu` | Recria o menu do GRUB | Sim |
| `linux_grub` | Reinstala o GRUB no disco | Não |
| `linux_pacotes` | Conclui pacotes interrompidos no Debian e derivados | Só do estado dos pacotes |
| `linux_fstab` | Desativa uma linha cujo disco não existe | Sim |
| `verificar_ext` | Corrige erros de ext2, ext3 e ext4 | Não |
| `verificar_ntfs` | Corrige erros simples de NTFS | Não |
| `windows_boot` | Restaura os arquivos `.efi` do Windows | Sim |

- As cópias ficam no próprio disco, em `/var/lib/linia` no Linux e em `EFI/linia-copia` no Windows.
- O serviço para no primeiro erro. Ele ainda não desfaz sozinho o que já foi feito.
- As etapas mostradas na tela são textos do LinIA. O achado e a causa são escritos pela IA.

## Login

A ferramenta oficial informa o endereço de login, e a interface o abre em outra janela do Firefox, com a barra de endereço visível. Só páginas da Anthropic, da OpenAI e do Google são aceitas. A janela usa um perfil temporário, apagado no fim.

## Limites atuais

- Ainda sem suporte a BitLocker, LUKS, LVM, RAID e BCD ausente ou danificado no Windows.
- pfSense e FreeBSD são reconhecidos pelo formato do disco, sem diagnóstico nem reparo.
- `linux_grub` usa o `grub-install`, então não atende Fedora e derivados com UEFI.
- Nos modelos gratuitos, o LinIA só usa aqueles cujo provedor, segundo o OpenCode, não treina com os dados. A lista fica em `agente.py` e precisa ser revista. O limite de uso pode impedir o diagnóstico.
- Cada ferramenta de IA ocupa cerca de 300 MB na memória, porque nada é gravado no pendrive.

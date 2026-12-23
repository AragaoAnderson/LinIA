# 0006: diagnóstico e reparo em uma cópia, com permissões separadas

- **Data:** 22/12/2026
- **Situação:** aceita. Substitui a primeira versão, que tinha uma lista fixa de oito reparos

## Problema

O LinIA precisa consertar qualquer sistema: Windows, Ubuntu, Debian, pfSense e outros. Uma lista fixa de reparos nunca cobriria todos os casos. Dar à IA comandos livres no disco real seria perigoso.

## Decisão

A IA trabalha com liberdade total, mas em uma **cópia**. O disco real só muda depois da confirmação da pessoa.

1. Cada disco ganha uma camada na memória, que guarda só o que mudar. O disco real serve de base e fica protegido contra gravação pelo kernel.
2. A **oficina** é uma máquina virtual com essa cópia. Nela a IA executa qualquer comando como root, em um de dois ambientes:
   - **linux:** o próprio LinIA, com ferramentas para Linux e Windows;
   - **freebsd:** a imagem oficial mínima do FreeBSD, para pfSense, OPNsense e parecidos.
3. A IA liga a cópia em `testar_inicio` e vê a tela do sistema. O LinIA só aceita um plano se esse teste foi feito depois da última mudança.
4. A pessoa vê o problema, o que foi corrigido e a foto do teste. Depois escolhe **Corrigir** ou **Não corrigir**.
5. Ao confirmar, o LinIA guarda o conteúdo original dos trechos que mudaram, grava e confere. Se a gravação falhar, devolve o original. A pessoa também pode desfazer até desligar.

## Por que o FreeBSD vai junto

O pfSense é feito sobre o FreeBSD. O `pkg` e os outros programas dele não rodam no Linux. Além disso, o Linux não grava com segurança em UFS. A imagem ocupa cerca de 530 MB antes da compactação e só é usada nesses casos.

## Quem pode o quê

| Serviço | Usuário | Pode | Não pode |
|---|---|---|---|
| Interface (`servico.py`) | `linia` | Mostrar o plano e enviar a decisão da pessoa | Abrir discos ou se passar pela IA |
| Agente (`agente.py`) | `linia-ia` | Baixar, abrir o login e executar a ferramenta oficial da IA | Abrir discos, ver a tela ou confirmar planos |
| Reparo (`reparo.py`, `oficina.py`) | `root` | Criar a cópia e gravar o plano confirmado | Alcançar os serviços locais pela rede |
| Máquina virtual | `linia-oficina` | Usar a cópia e a internet | Gravar no disco real |

O reparo atende em dois canais, um para a IA e outro para a tela, e o sistema informa qual usuário está do outro lado. A página da interface faz a mesma conferência.

O RAID e os volumes LVM do computador não são ativados pelo pendrive, porque isso poderia gravar nos discos. A oficina os ativa na cópia. A proteção contra gravação vale desde o início do boot.

## Privacidade

Com comandos livres, a IA pode ler os arquivos do sistema, e o que ela lê vai para o provedor escolhido.

- As pastas pessoais ficam fechadas até a pessoa permitir. O bloqueio e os limites dele estão na [decisão 0007](0007-pastas-pessoais.md).
- O LinIA esconde senhas, hashes e chaves privadas em formatos conhecidos. Esse filtro não reconhece todo segredo possível.
- A tela de escolha da IA avisa que arquivos do sistema serão lidos.

## Login

A ferramenta oficial informa o endereço de login, e a interface o abre em outra janela do Firefox, com a barra de endereço visível. Só páginas da Anthropic, da OpenAI e do Google são aceitas. A janela usa um perfil temporário, apagado no fim.

## Limites atuais

- **Discos criptografados** (BitLocker, LUKS): a pessoa digita a chave em uma tela do LinIA, e o teste de inicialização para no pedido de senha. Os detalhes estão na [decisão 0008](0008-discos-criptografados-e-zfs.md).
- **Memória:** a cópia, a máquina virtual e a IA ficam na memória. O recomendado é ter 8 GB; com menos de 4 GB, pode não funcionar. O tamanho do disco não importa: ele é lido do original, e a memória guarda só o que muda. Um disco de 1 TB abre tão rápido quanto um de 100 GB. As mudanças podem ocupar até 70% da memória. Se não couberem, o LinIA recusa o plano e nada é gravado.
- **Computador lento ou virtual:** a oficina pode levar vários minutos para abrir. Ela começa a abrir durante o login, e a espera dos testes aumenta conforme a velocidade medida.
- **Processador sem virtualização**, ou com ela desligada na BIOS: funciona, mas fica muito lento.
- **Pacotes do FreeBSD:** o `pkg` levou de 11 a 18 minutos nos testes, por causa do tamanho do catálogo.
- **Lista de boot da placa-mãe (UEFI):** a oficina não a altera. A IA apenas orienta.
- **Teste de inicialização:** acontece em um computador virtual. Um defeito ligado à placa de vídeo ou a outro equipamento pode não aparecer.
- **Processadores ARM e firewalls sem vídeo:** não atendidos.
- **Até cinco discos** por computador.
- **Modelos gratuitos:** só são usados aqueles cujo provedor, segundo o OpenCode, não treina com os dados. A lista fica em `agente.py`. O limite de uso é baixo e, nos nossos testes, impediu o diagnóstico.

## O que foi testado

Tudo em máquina virtual, com um roteiro no papel da IA.

| Disco | Defeito | Resultado |
|---|---|---|
| Debian 13 instalado (BIOS) | Pacote pela metade, sem initramfs, `fstab` errado e GRUB vazio | Consertado com o `apt` do próprio sistema; o disco ligou sozinho; desfazer devolveu o original |
| Proxmox VE 9.3 completo, sobre Debian 13, nos volumes do instalador (LVM-thin, BIOS) | Kernel sem initramfs, pacote do kernel pela metade e GRUB vazio | Consertado com as ferramentas do próprio Proxmox, com os discos das máquinas virtuais fechados; o disco ligou sozinho; desfazer devolveu o original |
| Proxmox VE 9.3 completo com a raiz em ZFS (BIOS) | Kernel sem initramfs, pacote do kernel pela metade e partição de boot vazia | Consertado com o `proxmox-boot-tool`, com contêineres e discos de máquinas virtuais fechados; o disco ligou sozinho; desfazer devolveu o original |
| Debian 13 em LUKS2 com LVM (BIOS) | Kernel sem initramfs e GRUB vazio | A senha errada foi recusada e a certa abriu o volume; `/home` separado continuou fechado; o disco pediu a senha e ligou sozinho; desfazer devolveu o original |
| Volume BitLocker criado no Windows, com NTFS simulado | Arquivo a corrigir em `Windows` | Abriu com a chave de recuperação e com a senha; a mudança foi gravada sem deixar nada fora da criptografia; desfazer devolveu o original |
| FreeBSD 15.2 instalado (ZFS) | Kernel apagado e `pkg.conf` corrompido | Kernel recuperado de um snapshot e pacotes instalados com o `pkg`; o disco ligou sozinho; desfazer devolveu o original |
| UFS simulado, como um pfSense antigo | Energia cortada durante uma gravação | `fsck_ffs` corrigiu e o `config.xml` foi preservado; desfazer devolveu o original |
| Windows simulado (EFI e NTFS) | Arquivo de boot vazio e atualização pendente | Arquivos corrigidos; desfazer devolveu o original |

Um disco com RAID, LVM e XFS também abriu e pôde ser lido na oficina.

Dentro da própria ISO, com os serviços e usuários reais, o teste confirmou que a IA não lê o disco real, não confirma nem desfaz um plano, e que a pessoa consegue os dois.

**Ainda não testado:** diagnóstico feito por uma IA real, Windows e pfSense instalados por completo e computadores reais.

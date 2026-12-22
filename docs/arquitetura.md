# Arquitetura

Este documento registra o que já foi definido e o que ainda precisa ser decidido. Por enquanto, só a ISO mínima de teste está em desenvolvimento.

## Definido

- O LinIA roda a partir de um pendrive, sem instalar nada no computador.
- O foco é resgate: diagnosticar e reparar Windows, Linux e sistemas baseados em FreeBSD, como o pfSense ([decisão 0003](decisoes/0003-sistemas-atendidos.md)).
- A interface tem vários idiomas, começando por português do Brasil, inglês e espanhol ([decisão 0005](decisoes/0005-idiomas.md)).
- A base é o Debian 13, com a ISO gerada pelo `live-build` ([decisão 0001](decisoes/0001-distribuicao-base.md)).
- O login é feito pelas ferramentas oficiais de cada IA, com Claude Code, Codex CLI e Antigravity CLI. Quem não tem conta usa os modelos gratuitos do OpenCode ([decisão 0002](decisoes/0002-login-e-agentes.md)).

## Do boot ao reparo

A pessoa faz só três coisas: conecta à internet, entra na IA e pede para corrigir. O resto é automático.

1. O pendrive inicializa e abre a tela inicial do LinIA.
2. A pessoa conecta à internet, escolhe a IA e entra com a própria conta na ferramenta oficial.
3. Ela pede, por exemplo: "meu computador não liga mais, conserta".
4. A IA investiga sozinha, sem perguntar qual é o sistema:
   - saúde e partições dos discos;
   - sistema instalado (Windows, Linux, pfSense ou outro) e versão;
   - registros de erro, atualizações recentes e situação do boot;
   - causa provável do problema.
5. A IA apresenta **um único plano**, em linguagem simples: o que encontrou, o que vai fazer e qual é o risco.
6. A pessoa escolhe **Corrigir** ou **Não corrigir**. Se não corrigir, nada é alterado. Se corrigir, o LinIA faz o backup possível, executa o plano inteiro e confere o resultado.
7. Se algo sair do plano ou falhar, o LinIA para, desfaz o que for possível e propõe um novo plano.

A pessoa só responde ao que não dá para descobrir sozinho. Segredos, como a chave do BitLocker, são pedidos em uma tela do LinIA e não chegam à IA.

## Modelo de permissões proposto

A ideia é separar a IA do acesso direto aos discos:

1. A IA roda como usuário comum, sem privilégios de administrador.
2. Um serviço separado, com privilégios, oferece ações conhecidas via MCP, como listar discos ou reparar a inicialização.
3. Ações de leitura são executadas diretamente.
4. Ações que alteram algo só são executadas se fizerem parte do plano confirmado em uma tela do LinIA, fora do controle da IA.
5. O serviço registra cada ação e faz backup quando possível.

## Em aberto

| Tema | Pergunta | O que pesa na decisão |
|---|---|---|
| Interface | Qual navegador usar no modo quiosque? ([decisão 0004](decisoes/0004-interface.md)) | Tamanho, memória e placas de vídeo problemáticas |
| Aprovação | Como garantir que só a pessoa consiga aprovar? | A IA não pode clicar nem responder no lugar dela |
| Reparos | Quais problemas a primeira versão resolve? | Frequência do problema e risco de perda de dados |
| BitLocker | Como lidar com discos criptografados? | A chave de recuperação não deve ser enviada à IA |
| pfSense | Módulo ZFS ou mini FreeBSD em máquina virtual? | Secure Boot, licença, tamanho e suporte a UFS |
| Uso sem internet | Incluir um modelo local? | Tamanho da ISO e memória dos PCs mais antigos |

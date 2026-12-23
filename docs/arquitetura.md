# Arquitetura

Este documento registra o que já foi definido e o que ainda precisa ser decidido. A ISO de teste já tem a interface, o login nas IAs e a oficina, onde a IA conserta uma cópia dos discos.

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
5. A IA corrige **uma cópia** dos discos, liga essa cópia para testar e mostra, em linguagem simples, o que encontrou, o que corrigiu e qual é o risco.
6. A pessoa escolhe **Corrigir** ou **Não corrigir**. Se não corrigir, nada é alterado. Se corrigir, o LinIA guarda o conteúdo original, grava a correção e confere.
7. Se a gravação falhar, o LinIA devolve o conteúdo original. A pessoa também pode desfazer até desligar.

A pessoa só responde ao que não dá para descobrir sozinho. No futuro, segredos como a chave do BitLocker serão pedidos em uma tela do LinIA e não chegarão à IA.

## Modelo de permissões

A IA fica separada do acesso direto aos discos ([decisão 0006](decisoes/0006-diagnostico-e-reparo.md)):

1. A IA roda com um usuário só dela, sem privilégios de administrador.
2. Um serviço separado, com privilégios, oferece via MCP uma oficina: uma máquina virtual com a cópia dos discos.
3. Na oficina, a IA executa qualquer comando. Nada disso muda o disco real.
4. As pastas pessoais ficam fechadas até a pessoa permitir ([decisão 0007](decisoes/0007-pastas-pessoais.md)).
5. As mudanças só são gravadas no disco real se a pessoa confirmar em uma tela do LinIA, fora do controle da IA.
6. O serviço registra os comandos da IA e guarda o conteúdo original para desfazer.

## Em aberto

| Tema | Pergunta | O que pesa na decisão |
|---|---|---|
| BitLocker | Como lidar com discos criptografados? | A chave de recuperação não deve ser enviada à IA |
| Memória | Como atender computadores com pouca memória? | A cópia e a IA ficam na memória, porque nada é gravado no pendrive |
| Uso sem internet | Incluir um modelo local? | Tamanho da ISO e memória dos PCs mais antigos |

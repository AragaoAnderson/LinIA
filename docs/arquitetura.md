# Arquitetura

Este documento registra o que já foi definido e o que ainda precisa ser decidido. Nada aqui foi implementado.

## Definido

- O LinIA roda a partir de um pendrive, sem instalar nada no computador.
- O foco é resgate: diagnosticar e reparar PCs com Windows ou Linux.
- A interface principal é em português do Brasil.
- A base é o Debian 13, com a ISO gerada pelo `live-build` ([decisão 0001](decisoes/0001-distribuicao-base.md)).
- O login é feito pelas ferramentas oficiais de cada IA, com Claude Code, Codex CLI e Antigravity CLI ([decisão 0002](decisoes/0002-login-e-agentes.md)).

## Do boot ao reparo

1. O pendrive inicializa e abre a tela inicial do LinIA.
2. A pessoa conecta à internet e escolhe a IA.
3. O LinIA baixa a ferramenta oficial, que abre o próprio login.
4. A IA investiga usando as ações oferecidas pelo serviço de reparo.
5. Cada alteração aparece na tela e só acontece depois da aprovação.

## Modelo de permissões proposto

A ideia é separar a IA do acesso direto aos discos:

1. A IA roda como usuário comum, sem privilégios de administrador.
2. Um serviço separado, com privilégios, oferece ações conhecidas via MCP, como listar discos ou reparar a inicialização.
3. Ações de leitura são executadas diretamente.
4. Ações que alteram algo só são executadas depois da aprovação em uma tela do LinIA, fora do controle da IA.
5. O serviço registra cada ação e faz backup quando possível.

## Em aberto

| Tema | Pergunta | O que pesa na decisão |
|---|---|---|
| Interface | Tela gráfica em modo quiosque ou texto? | Facilidade de uso, tamanho e placas de vídeo problemáticas |
| Aprovação | Como garantir que só a pessoa consiga aprovar? | A IA não pode clicar nem responder no lugar dela |
| Reparos | Quais problemas a primeira versão resolve? | Frequência do problema e risco de perda de dados |
| BitLocker | Como lidar com discos criptografados? | A chave de recuperação não deve ser enviada à IA |
| Uso sem internet | Incluir um modelo local? | Tamanho da ISO e memória dos PCs mais antigos |

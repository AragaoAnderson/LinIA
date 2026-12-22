# Arquitetura

Este documento registra o que já foi definido e o que ainda precisa ser decidido. Nada aqui foi implementado.

## Definido

- O LinIA roda a partir de um pendrive, sem instalar nada no computador.
- O foco é resgate: diagnosticar e reparar PCs com Windows ou Linux.
- A interface principal é em português do Brasil.

## Em aberto

| Tema | Pergunta | O que pesa na decisão |
|---|---|---|
| Distribuição base | Debian, Ubuntu, Fedora, Arch ou NixOS? | Secure Boot, suporte a hardware, tamanho e facilidade de gerar a ISO |
| Login | Conta por assinatura, chave de API ou ambos? | Termos de uso de cada provedor para produtos de terceiros |
| Agente | Usar os agentes de linha de comando existentes ou criar um próprio? | Controle sobre as permissões, manutenção e licença de redistribuição |
| Interface | Tela gráfica em modo quiosque ou texto? | Facilidade de uso, tamanho e placas de vídeo problemáticas |
| Permissões | Como impedir alterações sem aprovação? | O bloqueio precisa valer mesmo se a IA ignorar as instruções |
| BitLocker | Como lidar com discos criptografados? | A chave de recuperação não deve ser enviada à IA |
| Uso sem internet | Incluir um modelo local? | Tamanho da ISO e memória dos PCs mais antigos |

## Modelo de permissões proposto

A ideia é separar a IA do acesso direto aos discos:

1. A IA roda como usuário comum, sem privilégios de administrador.
2. Um serviço separado, com privilégios, oferece ações conhecidas, como listar discos ou reparar a inicialização.
3. Ações de leitura são executadas diretamente.
4. Ações que alteram algo só são executadas depois da aprovação na tela.
5. O serviço registra cada ação e faz backup quando possível.

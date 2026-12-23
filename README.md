<img src="docs/imagens/logo/horizontal.svg" alt="LinIA" height="110">

# LinIA

**Um pendrive Linux que liga direto numa IA para consertar computadores com problema.**

> [!WARNING]
> O projeto está em testes. Ainda não existe ISO para baixar, só para gerar. O reparo foi testado apenas em máquina virtual, e o diagnóstico com uma IA real ainda não foi confirmado. Não use em um computador com dados importantes sem cópia.

*English: LinIA is a planned bootable Linux rescue system that opens straight into an AI assistant to diagnose and repair Windows, Linux and pfSense machines. Available languages will start with Brazilian Portuguese, English and Spanish. It is in early testing, with nothing to download yet.*

![Tela da análise: a IA verifica os discos, investiga e corrige em uma cópia e testa se o sistema liga](docs/imagens/telas/analise.png)

## A ideia

1. Você liga o computador com problema pelo pendrive do LinIA.
2. Conecta à internet.
3. Escolhe a IA e entra com a sua conta, ou usa um modelo gratuito.
4. Pede para corrigir, com as suas palavras.
5. A IA identifica o sistema, descobre o que está errado e conserta **uma cópia** do disco, feita na memória.
6. A cópia é ligada para testar. Você vê o problema, o que foi corrigido e a tela do teste.
7. Você escolhe corrigir ou não. Sem a sua confirmação, o disco não é alterado. Depois de corrigir, dá para desfazer até desligar.

## Objetivos

- **Simples:** feito para quem não conhece Linux nem linha de comando.
- **Em vários idiomas:** português do Brasil, inglês e espanhol primeiro, com espaço para outros.
- **Sua escolha de IA:** mais de um provedor, usando a conta da própria pessoa.
- **Windows, Linux e pfSense:** diagnóstico e reparo, incluindo sistemas que pararam depois de uma atualização.
- **Seguro por padrão:** proteção aplicada pelo sistema, não apenas pedida à IA.

## Princípios de segurança

Uma IA com acesso aos discos de alguém pode causar perda de dados. Por isso, o LinIA deve seguir estas regras:

- **As pastas pessoais ficam fechadas.** `Users`, `/home` e partições só de dados não são lidas no diagnóstico. Se o sistema estiver bom e a causa puder estar nelas, o LinIA explica o motivo e pede permissão. Veja [como funciona e os limites](docs/decisoes/0007-pastas-pessoais.md).
- A IA trabalha em uma cópia. O disco real fica protegido contra gravação.
- As alterações são apresentadas em um plano claro e só são gravadas depois da confirmação.
- O conteúdo original é guardado antes da gravação, para poder desfazer até desligar.
- Todos os comandos executados ficam registrados.
- Credenciais não são gravadas no pendrive, a menos que a pessoa peça.
- A pessoa é avisada de que a IA lê arquivos do sistema e de que essas informações vão para o provedor escolhido. O LinIA esconde as senhas que reconhece, mas esse filtro não é perfeito.

## Etapas

- [x] Definir a distribuição base e a forma de login
- [x] Gerar a primeira ISO que inicializa em máquina virtual, com Secure Boot
- [x] Interface gráfica e rede
- [x] Oficina: a IA conserta uma cópia dos discos, com aprovação e desfazer, testada em máquina virtual
- [ ] Pastas pessoais fechadas, com pedido de permissão na tela (pronto, em teste na ISO)
- [ ] Confirmar o login e o diagnóstico com cada IA
- [ ] Testar reparos em instalações completas de Windows e pfSense
- [ ] Atender discos criptografados (BitLocker e LUKS)
- [ ] Testes em computadores reais, com Secure Boot
- [ ] Primeira versão pública

A arquitetura e as decisões em aberto estão em [docs/arquitetura.md](docs/arquitetura.md). Como o reparo funciona, os limites e o que já foi testado estão na [decisão 0006](docs/decisoes/0006-diagnostico-e-reparo.md).

Para gerar a ISO de teste, veja [docs/gerar-iso.md](docs/gerar-iso.md). O protótipo da interface está em [interface/index.html](interface/index.html).

## Como participar

Ideias, relatos de problemas reais e código são bem-vindos. Veja [CONTRIBUTING.md](CONTRIBUTING.md). Para falhas de segurança, siga [SECURITY.md](SECURITY.md).

## Licença

O código do LinIA é distribuído sob a [GNU GPL v3](LICENSE) ou posterior. Programas de terceiros incluídos em futuras ISOs mantêm as próprias licenças.

O LinIA é um projeto independente, sem vínculo com Anthropic, OpenAI, Google ou outros provedores de IA.

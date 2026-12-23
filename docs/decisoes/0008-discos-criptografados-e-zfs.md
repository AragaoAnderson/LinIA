# 0008: discos criptografados e ZFS no Linux

- **Situação:** aceita
- **Data:** 23/12/2026

## Contexto

Muitos computadores com Windows saem de fábrica com o BitLocker ligado, e o instalador do Linux oferece o LUKS. Sem a chave, o LinIA não conseguia ver o sistema. O Proxmox também pode ser instalado com a raiz em ZFS, que o kernel do Debian não abre.

## Discos criptografados

1. A IA encontra o volume trancado e chama `pedir_chave`, informando só qual é o volume.
2. O LinIA confere que ele é mesmo BitLocker ou LUKS e mostra uma tela para a pessoa digitar a chave de recuperação ou a senha. No BitLocker, a tela diz onde achar a chave e o começo do código dela, para a pessoa escolher a certa na conta da Microsoft.
3. A chave vai da tela para o serviço de reparo, que abre o volume **na cópia**. Se ela estiver errada, a tela pede de novo.
4. A IA só recebe a informação de que o volume abriu e onde. Se a pessoa não tiver a chave, a IA conclui sem ele.
5. No LUKS, o volume é aberto com o nome que está no `crypttab` do próprio sistema. Sem isso, um boot recriado na oficina não pediria a senha ao ligar.
6. As mudanças continuam criptografadas: o que é gravado no disco real são os mesmos blocos cifrados que o próprio sistema gravaria.

| Cuidado | Como |
|---|---|
| A chave não chega à IA | Nenhuma resposta a inclui, e ela é apagada da saída dos comandos se aparecer |
| A chave não é guardada | Fica na memória do serviço de reparo até a próxima análise ou até desligar. Não vai para registros nem para o pendrive |
| Um comando da IA não consegue vigiar a digitação | A chave só entra em uma oficina recém-ligada, sem nada da IA rodando |
| A IA não troca nem apaga chaves | O serviço de reparo recusa comandos como `luksErase`, `reencrypt` e `systemd-cryptenroll`, e os que mostram a chave do volume |
| Pastas pessoais | As regras da [decisão 0007](0007-pastas-pessoais.md) valem também dentro do volume aberto |

### Limites

- **O teste de inicialização para no pedido de senha.** Ele mostra que o boot chegou até ali, mas não que o sistema abre depois. A chave verdadeira não é digitada na máquina virtual, porque a imagem da tela vai para a IA.
- **O Windows pode pedir a chave de recuperação** na primeira vez em que ligar depois de um reparo no boot. É o comportamento normal do BitLocker.
- **Volumes que abrem só com o TPM, um cartão ou um arquivo** precisam da chave de recuperação. O LinIA não usa o TPM do computador.
- **BitLocker suspenso**, sem chave de recuperação, não abre.
- Depois que o volume abre, a oficina guarda a chave interna dele no kernel, e a IA é administradora ali. Os comandos que a mostram são recusados, mas uma IA que ignorasse as instruções teria como procurá-la.
- **Memória:** o LUKS2 pode exigir 1 GB só para conferir a senha. Se faltar, a oficina é religada com mais memória.

## ZFS no Linux

O módulo ZFS 2.4, do repositório `trixie-backports` do Debian, é compilado durante a geração da ISO. É a mesma linha usada pelo Proxmox VE 9.

- **Ele só carrega na oficina.** Abrir um conjunto ZFS grava nele, então o pendrive bloqueia o módulo. A oficina é uma máquina virtual sem Secure Boot e trabalha na cópia, por isso o módulo sem assinatura funciona nela mesmo em um computador com Secure Boot ligado.
- **Volumes pessoais:** o kernel só monta o que está em `ROOT` ou `BOOT`, ou o que vai para uma pasta do sistema. `/home`, discos de contêineres (`subvol-*`) e volumes de dados ficam fechados. Os discos de máquinas virtuais (`/dev/zd*`) são retirados.
- **pfSense e FreeBSD** continuam no ambiente FreeBSD, que tem as ferramentas deles.

### Licença

O ZFS usa a licença CDDL, e o Linux, a GPL. O Debian distribui só o código do módulo, porque há dúvida se as duas permitem distribuir o módulo já compilado. Compilar para uso próprio não tem esse problema. **Para distribuir uma ISO pronta, gere com `ZFS=nao`.** Sem o módulo, o LinIA não abre raiz em ZFS no Linux, e o resto funciona igual.

## Fontes

- [cryptsetup: suporte ao BitLocker](https://gitlab.com/cryptsetup/cryptsetup/-/blob/main/man/cryptsetup-open.8.adoc)
- [Microsoft: encontrar a chave de recuperação do BitLocker](https://support.microsoft.com/windows/find-your-bitlocker-recovery-key-6b71ad27-0b89-ea08-f143-056f5ab347d6)
- [Proxmox: ZFS no Linux](https://pve.proxmox.com/wiki/ZFS_on_Linux)
- [Debian Wiki: ZFS](https://wiki.debian.org/ZFS)

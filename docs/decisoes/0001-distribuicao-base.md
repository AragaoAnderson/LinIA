# 0001: Debian 13 como distribuição base

- **Data:** 22/12/2026
- **Situação:** aceita, a validar com a primeira ISO

## Decisão

O LinIA será baseado no Debian 13 (trixie), com a ISO gerada pelo `live-build`.

## Motivos

- **Secure Boot:** o Debian usa um carregador (`shim`) assinado pela Microsoft, e o kernel padrão não exige cadastrar chaves no computador. O `live-build` tem suporte a esse carregador.
- **Certificados novos:** o certificado de 2011 da Microsoft venceu em junho de 2026, e alguns PCs recentes só aceitam o de 2023. O Debian preparou um `shim` com as duas assinaturas, versão 16.1-2, já disponível no trixie.
- **Ferramentas de reparo:** `ntfs-3g`, `chntpw`, `cryptsetup`, `dislocker` e `cage` (modo quiosque) estão nos repositórios.
- **Estabilidade:** a base muda pouco, o que facilita testar reparos.

## Alternativas

- **Ubuntu:** também funciona com Secure Boot, mas exige atenção à política de marca da Canonical em derivados.
- **Fedora:** tem ciclo de vida mais curto e regras próprias de marca para remixes.
- **Arch e NixOS:** não oferecem uma imagem com Secure Boot pronta para PCs comuns. O Agentic Rescue, baseado em NixOS, pede para desativá-lo.

## Consequências

- Usar somente o kernel e os módulos assinados pelo Debian.
- Gerar a ISO com `--uefi-secure-boot enable`, para que a falta de um arquivo assinado interrompa a geração.
- Alguns PCs vêm com o certificado de terceiros da Microsoft desativado. Será preciso explicar como ativá-lo.
- Testar com Secure Boot ligado em máquina virtual e em PCs antigos e novos.

## Fontes

- [Debian Wiki: SecureBoot](https://wiki.debian.org/SecureBoot)
- [Debian Wiki: mudança dos certificados](https://wiki.debian.org/SecureBoot/CAChanges)
- [Código do live-build](https://salsa.debian.org/live-team/live-build/-/blob/master/scripts/build/binary_grub-efi)

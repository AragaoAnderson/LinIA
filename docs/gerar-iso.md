# Como gerar e testar a ISO

A ISO atual é uma versão mínima de teste. Ela inicializa, abre a tela inicial, conecta à internet e mostra os discos. Ainda não tem IA nem faz reparos.

## O que é preciso

- Debian 13 em um computador, máquina virtual ou ambiente isolado (`chroot`).
- Acesso de administrador (root).
- Cerca de 10 GB livres.

```sh
apt install live-build qemu-system-x86 ovmf e2fsprogs
```

## Gerar

```sh
scripts/gerar-iso.sh
```

O resultado fica em `dist/`, junto com o arquivo de verificação SHA-256. A versão vem do arquivo `VERSAO`.

A pasta de trabalho padrão é `/var/tmp/linia-iso`. Ela precisa ficar em um sistema de arquivos Linux, então não use uma pasta do Windows montada no WSL.

## Testar em máquina virtual

```sh
scripts/testar-iso.sh uefi dist/linia-*.iso /tmp/teste-linia
scripts/testar-iso.sh bios dist/linia-*.iso /tmp/teste-linia
```

O teste liga a ISO como um pendrive e:

- no modo `uefi`, usa as chaves da Microsoft com o Secure Boot ligado;
- salva imagens da tela inicial e da lista de discos, para conferência visual;
- falha se o disco interno da máquina virtual tiver mudado.

## Organização

| Caminho | Conteúdo |
|---|---|
| `iso/auto/config` | Opções do `live-build` |
| `iso/config/package-lists/` | Pacotes instalados |
| `iso/config/includes.chroot/` | Arquivos copiados para o sistema |
| `iso/config/hooks/` | Ajustes feitos durante a geração |
| `scripts/` | Geração e teste |

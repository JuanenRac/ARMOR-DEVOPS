# Cópias de segurança, restauro e regresso à versão anterior

Idiomas: [English](RECOVERY.md) · [Español](RECOVERY_spa.md) · [Deutsch](RECOVERY_deu.md) · [Français](RECOVERY_fra.md) · [Italiano](RECOVERY_ita.md) · [日本語](RECOVERY_jpn.md) · [中文](RECOVERY_zho.md)

## A cópia diária

* `--with-backup` cria um arquivo cifrado por dia. Conserva os **14 mais recentes** (`--backup-keep N`; `0` conserva todos, até encher o disco).
* `--backup-copy-to DIR` copia também cada arquivo para uma partilha montada ou um disco externo.
* `--backup-settings on` (desligado se não for pedido) inclui também `etc/`: segredos, contas do broker e autoridades de certificação, para reconstruir um disco novo sem voltar a adotar cada nó. A cópia corre então como root e os arquivos vão para `backups-settings/`, que só o root lê.
* As três escolhas ficam guardadas em `etc/armor.backup.conf`. A frase-passe nunca vai dentro de um arquivo: **guarde uma cópia noutro sítio**.

## Restaurar

A pasta de dados só é movida depois de o arquivo inteiro ter sido descompactado, e o comando é recusado enquanto o servidor estiver a funcionar. As definições vão para uma pasta à parte e nunca substituem as que estão em uso.

```bash
sudo systemctl stop armor-server
sudo /opt/armor/bin/restore_data.sh --file armor-data-....tar.gz.enc --data-dir /opt/armor/data --passphrase-file /opt/armor/etc/armor.backup.passphrase --apply --etc-to /root/armor-settings
sudo systemctl start armor-server
```

## A cópia feita antes de uma atualização

* Antes de uma atualização ou de uma segunda execução do instalador alterar um programa, `etc/` e `data/` (sem gravações) são copiados para `backups-update/`. Só o root a lê; **não é cifrada**. Fica sem cifra de propósito, tal como `backups/before-own-users-*` (feita quando os serviços passam a ter utilizadores próprios): só o root as consegue ler.
* Ficam as 3 mais recentes. `ARMOR_MAINT_PRE_UPDATE_BACKUP=N` em `etc/armor.maint.env` muda o número; `0` desliga a cópia. Se a cópia não puder ser feita, nada é atualizado.
* Voltar ao programa anterior **não** traz os dados de volta por si só. Para os recuperar, pare os serviços, descompacte o arquivo numa pasta vazia e copie o que precisar.

## Voltar atrás

Voltar atrás no servidor altera só o servidor, e no Studio só o Studio. Uma segunda execução do instalador que falhe repõe também os outros programas e as unidades que tinha substituído.

## Pontes

Uma ponte nova só chega aos dispositivos declarados para ela (sem nenhum declarado, apenas a `armor/device/<o seu nome>/#`), também quando é adicionada a partir da consola. `bridge-scope` muda a lista; `all` dá todos os dispositivos da casa, apenas de propósito. As pontes que já existiam mantêm o seu acesso.

```bash
sudo /opt/armor/bin/mqtt_identity.sh add bridge zigbee porch garage
sudo /opt/armor/bin/mqtt_identity.sh bridge-scope zigbee porch garage
sudo /opt/armor/bin/mqtt_identity.sh bridge-scope zigbee all
```

## Verificar

`armor_doctor.py` avisa quando um certificado expira em menos de 30 dias, e falha quando já expirou ou quando a cópia mais recente está incompleta ou tem mais de dois dias.

# Sauvegardes, restauration et retour en arrière

Langues: [English](RECOVERY.md) · [Español](RECOVERY_spa.md) · [Deutsch](RECOVERY_deu.md) · [Italiano](RECOVERY_ita.md) · [日本語](RECOVERY_jpn.md) · [中文](RECOVERY_zho.md) · [Português](RECOVERY_por.md)

## La sauvegarde quotidienne

* `--with-backup` crée une archive chiffrée par jour. Les **14 plus récentes** sont gardées (`--backup-keep N` ; `0` les garde toutes, jusqu'à remplir le disque).
* `--backup-copy-to DIR` copie en plus chaque archive vers un partage monté ou un disque externe.
* `--backup-settings on` (désactivé par défaut) ajoute aussi `etc/` : secrets, comptes du broker et autorités de certification, pour reconstruire un disque neuf sans adopter de nouveau chaque nœud. La sauvegarde s'exécute alors en root et les archives vont dans `backups-settings/`, que seul root lit.
* Les trois choix sont mémorisés dans `etc/armor.backup.conf`. La phrase secrète n'est jamais dans une archive : **gardez-en une copie ailleurs**.

## Restaurer

Le dossier de données n'est déplacé qu'une fois toute l'archive décompressée, et la commande est refusée tant que le serveur tourne. Les réglages sont placés dans un dossier à part et n'écrasent jamais ceux en service.

```bash
sudo systemctl stop armor-server
sudo /opt/armor/bin/restore_data.sh --file armor-data-....tar.gz.enc --data-dir /opt/armor/data --passphrase-file /opt/armor/etc/armor.backup.passphrase --apply --etc-to /root/armor-settings
sudo systemctl start armor-server
```

## La copie faite avant une mise à jour

* Avant qu'une mise à jour ou une nouvelle exécution de l'installeur ne change un programme, `etc/` et `data/` (sans les enregistrements) sont copiés dans `backups-update/`. Seul root la lit ; elle n'est **pas chiffrée**. Elle reste volontairement non chiffrée, comme `backups/before-own-users-*` (faite quand les services reçoivent leurs propres utilisateurs) : seul root peut les lire.
* Les 3 plus récentes sont gardées. `ARMOR_MAINT_PRE_UPDATE_BACKUP=N` dans `etc/armor.maint.env` change ce nombre ; `0` désactive la copie. Si la copie est impossible, rien n'est mis à jour.
* Revenir à l'ancien programme ne ramène **pas** les données tout seul. Pour les récupérer, arrêtez les services, décompressez l'archive dans un dossier vide et recopiez ce qu'il vous faut.

## Revenir en arrière

Le retour en arrière du serveur ne change que le serveur, et celui de Studio que Studio. Une nouvelle exécution de l'installeur qui échoue remet aussi en place les autres programmes et les unités remplacés.

## Passerelles

Une nouvelle passerelle n'atteint que les appareils déclarés pour elle (sans déclaration, seulement `armor/device/<son nom>/#`), y compris quand elle est ajoutée depuis la console. `bridge-scope` change la liste ; `all` donne tous les appareils de la maison, uniquement de façon volontaire. Les passerelles existantes gardent leur accès.

```bash
sudo /opt/armor/bin/mqtt_identity.sh add bridge zigbee porch garage
sudo /opt/armor/bin/mqtt_identity.sh bridge-scope zigbee porch garage
sudo /opt/armor/bin/mqtt_identity.sh bridge-scope zigbee all
```

## Vérifier

`armor_doctor.py` avertit quand un certificat expire dans moins de 30 jours, et échoue quand il a expiré ou quand la dernière sauvegarde est inachevée ou date de plus de deux jours.

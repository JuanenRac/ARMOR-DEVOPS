# Backups, restoring and going back

Languages: [Español](RECOVERY_spa.md) · [Deutsch](RECOVERY_deu.md) · [Français](RECOVERY_fra.md) · [Italiano](RECOVERY_ita.md) · [日本語](RECOVERY_jpn.md) · [中文](RECOVERY_zho.md) · [Português](RECOVERY_por.md)

## The daily backup

* `--with-backup` makes one encrypted archive a day. It keeps the **14 newest** (`--backup-keep N`; `0` keeps every one, until the disk is full).
* `--backup-copy-to DIR` also copies every archive to a mounted share or an external disk.
* `--backup-settings on` (off unless given) also puts `etc/` inside: secrets, broker accounts and certificate authorities, so a new disk can be rebuilt without adopting every node again. The backup then runs as root and its archives go to `backups-settings/`, which only root reads.
* The three choices are remembered in `etc/armor.backup.conf`. The passphrase is never inside an archive: **keep a copy of it somewhere else**.

## Restoring

The data folder is only moved once the whole archive has been unpacked, and the command is refused while the server runs. Settings are put in a folder of their own and never written over the live ones.

```bash
sudo systemctl stop armor-server
sudo /opt/armor/bin/restore_data.sh --file armor-data-....tar.gz.enc --data-dir /opt/armor/data --passphrase-file /opt/armor/etc/armor.backup.passphrase --apply --etc-to /root/armor-settings
sudo systemctl start armor-server
```

## The copy made before an update

* Before an update or a second run of the installer changes a program, `etc/` and `data/` (without recordings) are copied to `backups-update/`. Only root reads it; it is **not encrypted**.
* The 3 newest are kept. `ARMOR_MAINT_PRE_UPDATE_BACKUP=N` in `etc/armor.maint.env` changes the number; `0` turns the copy off. When the copy cannot be made, nothing is updated.
* Going back to the old program does **not** bring the data back by itself. To recover it, stop the services, unpack the archive into an empty folder and copy back what you need.

## Going back

"Go back" for the server changes only the server, and for Studio only Studio. A second run of the installer that fails also puts back the other programs and the units it had replaced.

## Narrowing a bridge

A new bridge may write every device of the house. This limits it to its own; `all` gives the wide access back.

```bash
sudo /opt/armor/bin/mqtt_identity.sh bridge-scope zigbee porch garage
sudo /opt/armor/bin/mqtt_identity.sh bridge-scope zigbee all
```

## Checking

`armor_doctor.py` warns when a certificate ends within 30 days, and fails when it has ended or when the newest backup is unfinished or more than two days old.

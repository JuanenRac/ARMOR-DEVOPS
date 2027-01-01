# Sicherungen, Wiederherstellen und Zurückgehen

Sprachen: [English](RECOVERY.md) · [Español](RECOVERY_spa.md) · [Français](RECOVERY_fra.md) · [Italiano](RECOVERY_ita.md) · [日本語](RECOVERY_jpn.md) · [中文](RECOVERY_zho.md) · [Português](RECOVERY_por.md)

## Die tägliche Sicherung

* `--with-backup` erstellt täglich ein verschlüsseltes Archiv. Die **14 neuesten** bleiben erhalten (`--backup-keep N`; `0` behält alle, bis die Platte voll ist).
* `--backup-copy-to DIR` kopiert jedes Archiv zusätzlich auf eine eingehängte Freigabe oder eine externe Platte.
* `--backup-settings on` (ohne Angabe aus) nimmt auch `etc/` auf: Geheimnisse, Broker-Konten und Zertifizierungsstellen, damit eine neue Platte aufgebaut werden kann, ohne jeden Knoten neu aufzunehmen. Die Sicherung läuft dann als root, und die Archive liegen in `backups-settings/`, das nur root liest.
* Die drei Einstellungen werden in `etc/armor.backup.conf` gemerkt. Die Passphrase liegt nie in einem Archiv: **bewahren Sie eine Kopie anderswo auf**.

## Wiederherstellen

Der Datenordner wird erst verschoben, wenn das ganze Archiv entpackt ist, und der Befehl wird abgelehnt, solange der Server läuft. Einstellungen kommen in einen eigenen Ordner und überschreiben nie die aktiven.

```bash
sudo systemctl stop armor-server
sudo /opt/armor/bin/restore_data.sh --file armor-data-....tar.gz.enc --data-dir /opt/armor/data --passphrase-file /opt/armor/etc/armor.backup.passphrase --apply --etc-to /root/armor-settings
sudo systemctl start armor-server
```

## Die Kopie vor einer Aktualisierung

* Bevor eine Aktualisierung oder ein erneuter Lauf des Installationsskripts ein Programm ändert, werden `etc/` und `data/` (ohne Aufnahmen) nach `backups-update/` kopiert. Nur root liest sie; sie ist **nicht verschlüsselt**. Sie bleibt absichtlich unverschlüsselt, ebenso `backups/before-own-users-*` (entsteht, wenn die Dienste eigene Benutzer bekommen): Nur root kann sie lesen.
* Die 3 neuesten bleiben. `ARMOR_MAINT_PRE_UPDATE_BACKUP=N` in `etc/armor.maint.env` ändert die Zahl; `0` schaltet die Kopie ab. Kann die Kopie nicht erstellt werden, wird nichts aktualisiert.
* Das Zurückgehen zum alten Programm stellt die Daten **nicht** von selbst wieder her. Dazu die Dienste anhalten, das Archiv in einen leeren Ordner entpacken und das Nötige zurückkopieren.

## Zurückgehen

"Zurück" beim Server ändert nur den Server, bei Studio nur Studio. Ein erneuter Lauf des Installationsskripts, der scheitert, stellt auch die übrigen ersetzten Programme und Units wieder her.

## Brücken

Eine neue Brücke erreicht nur die für sie angegebenen Geräte (ohne Angabe nur `armor/device/<ihr Name>/#`), auch wenn sie in der Konsole angelegt wird. `bridge-scope` ändert die Liste; `all` gibt alle Geräte des Hauses frei, nur mit Absicht. Bereits vorhandene Brücken behalten ihren Zugriff.

```bash
sudo /opt/armor/bin/mqtt_identity.sh add bridge zigbee porch garage
sudo /opt/armor/bin/mqtt_identity.sh bridge-scope zigbee porch garage
sudo /opt/armor/bin/mqtt_identity.sh bridge-scope zigbee all
```

## Prüfen

`armor_doctor.py` warnt, wenn ein Zertifikat in weniger als 30 Tagen endet, und meldet einen Fehler, wenn es abgelaufen ist oder die neueste Sicherung unvollständig oder älter als zwei Tage ist.

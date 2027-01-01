# Backup, ripristino e ritorno indietro

Lingue: [English](RECOVERY.md) · [Español](RECOVERY_spa.md) · [Deutsch](RECOVERY_deu.md) · [Français](RECOVERY_fra.md) · [日本語](RECOVERY_jpn.md) · [中文](RECOVERY_zho.md) · [Português](RECOVERY_por.md)

## Il backup giornaliero

* `--with-backup` crea un archivio cifrato al giorno. Conserva i **14 più recenti** (`--backup-keep N`; `0` li conserva tutti, finché il disco non è pieno).
* `--backup-copy-to DIR` copia inoltre ogni archivio su una condivisione montata o un disco esterno.
* `--backup-settings on` (spento se non richiesto) include anche `etc/`: segreti, account del broker e autorità di certificazione, per ricostruire un disco nuovo senza adottare di nuovo ogni nodo. Il backup gira allora come root e gli archivi vanno in `backups-settings/`, leggibile solo da root.
* Le tre scelte sono ricordate in `etc/armor.backup.conf`. La passphrase non è mai dentro un archivio: **conservane una copia altrove**.

## Ripristinare

La cartella dei dati viene spostata solo dopo aver estratto tutto l'archivio, e il comando è rifiutato mentre il server è in funzione. Le impostazioni finiscono in una cartella a parte e non sovrascrivono mai quelle in uso.

```bash
sudo systemctl stop armor-server
sudo /opt/armor/bin/restore_data.sh --file armor-data-....tar.gz.enc --data-dir /opt/armor/data --passphrase-file /opt/armor/etc/armor.backup.passphrase --apply --etc-to /root/armor-settings
sudo systemctl start armor-server
```

## La copia fatta prima di un aggiornamento

* Prima che un aggiornamento o una seconda esecuzione dell'installer cambi un programma, `etc/` e `data/` (senza registrazioni) vengono copiati in `backups-update/`. La legge solo root; **non è cifrata**. Resta non cifrata di proposito, come `backups/before-own-users-*` (creata quando i servizi ricevono utenti propri): solo root può leggerle.
* Restano le 3 più recenti. `ARMOR_MAINT_PRE_UPDATE_BACKUP=N` in `etc/armor.maint.env` cambia il numero; `0` disattiva la copia. Se la copia non si può fare, non si aggiorna nulla.
* Tornare al programma precedente **non** riporta da solo i dati. Per recuperarli, ferma i servizi, estrai l'archivio in una cartella vuota e ricopia ciò che serve.

## Tornare indietro

Il ritorno indietro del server cambia solo il server, quello di Studio solo Studio. Una seconda esecuzione dell'installer che fallisce rimette anche gli altri programmi e le unit che aveva sostituito.

## Ponti

Un nuovo ponte raggiunge solo i dispositivi dichiarati per esso (senza dichiarazione, solo `armor/device/<il suo nome>/#`), anche quando viene aggiunto dalla console. `bridge-scope` cambia l'elenco; `all` dà tutti i dispositivi della casa, solo di proposito. I ponti già esistenti conservano il loro accesso.

```bash
sudo /opt/armor/bin/mqtt_identity.sh add bridge zigbee porch garage
sudo /opt/armor/bin/mqtt_identity.sh bridge-scope zigbee porch garage
sudo /opt/armor/bin/mqtt_identity.sh bridge-scope zigbee all
```

## Controllare

`armor_doctor.py` avvisa quando un certificato scade entro 30 giorni, e fallisce quando è scaduto o quando l'ultimo backup è incompleto o ha più di due giorni.

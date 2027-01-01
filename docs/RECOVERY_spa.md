# Copias de seguridad, restaurar y volver atrás

Idiomas: [English](RECOVERY.md) · [Deutsch](RECOVERY_deu.md) · [Français](RECOVERY_fra.md) · [Italiano](RECOVERY_ita.md) · [日本語](RECOVERY_jpn.md) · [中文](RECOVERY_zho.md) · [Português](RECOVERY_por.md)

## La copia diaria

* `--with-backup` crea un archivo cifrado al día. Conserva los **14 más recientes** (`--backup-keep N`; `0` los conserva todos, hasta llenar el disco).
* `--backup-copy-to DIR` copia además cada archivo a una carpeta de red montada o a un disco externo.
* `--backup-settings on` (apagado si no se pide) mete también `etc/`: secretos, cuentas del broker y autoridades de certificación, para poder rehacer un disco nuevo sin volver a adoptar cada nodo. La copia se ejecuta entonces como root y los archivos van a `backups-settings/`, que solo lee root.
* Las tres elecciones se recuerdan en `etc/armor.backup.conf`. La frase de paso nunca va dentro de un archivo: **guarda una copia en otro sitio**.

## Restaurar

La carpeta de datos solo se mueve cuando el archivo entero se ha desempaquetado, y la orden se rechaza mientras el servidor funciona. Los ajustes se dejan en una carpeta aparte y nunca se escriben sobre los que están en uso.

```bash
sudo systemctl stop armor-server
sudo /opt/armor/bin/restore_data.sh --file armor-data-....tar.gz.enc --data-dir /opt/armor/data --passphrase-file /opt/armor/etc/armor.backup.passphrase --apply --etc-to /root/armor-settings
sudo systemctl start armor-server
```

## La copia previa a una actualización

* Antes de que una actualización o una segunda ejecución del instalador cambie un programa, `etc/` y `data/` (sin grabaciones) se copian en `backups-update/`. Solo la lee root; **no va cifrada**. Se deja sin cifrar a propósito, igual que `backups/before-own-users-*` (se hace cuando los servicios pasan a tener usuarios propios): solo root puede leerlas.
* Se conservan las 3 más recientes. `ARMOR_MAINT_PRE_UPDATE_BACKUP=N` en `etc/armor.maint.env` cambia el número; `0` desactiva la copia. Si la copia no se puede hacer, no se actualiza nada.
* Volver al programa anterior **no** devuelve los datos por sí solo. Para recuperarlos, para los servicios, desempaqueta el archivo en una carpeta vacía y copia lo que necesites.

## Volver atrás

"Volver atrás" en el servidor cambia solo el servidor, y en Studio solo Studio. Una segunda ejecución del instalador que falla restituye además los otros programas y las unidades que había sustituido.

## Puentes

Un puente nuevo solo llega a los dispositivos declarados para él (si no se declara ninguno, solo a `armor/device/<su nombre>/#`), también cuando se añade desde la consola. `bridge-scope` cambia la lista; `all` da todos los dispositivos de la casa, solo a propósito. Los puentes que ya existían conservan su acceso.

```bash
sudo /opt/armor/bin/mqtt_identity.sh add bridge zigbee porch garage
sudo /opt/armor/bin/mqtt_identity.sh bridge-scope zigbee porch garage
sudo /opt/armor/bin/mqtt_identity.sh bridge-scope zigbee all
```

## Comprobar

`armor_doctor.py` avisa cuando un certificado caduca en menos de 30 días, y falla cuando ya ha caducado o cuando la copia más reciente está sin terminar o tiene más de dos días.

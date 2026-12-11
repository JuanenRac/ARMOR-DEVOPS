# Actualizar la máquina desde un fichero firmado, sin GitHub

Un administrador sube un fichero en Studio y la máquina pasa sus programas de A.R.M.O.R. (`server`, `studio`, `network`, `ai`, `voice`, `devops`) a las versiones que contiene. La vía de las versiones de GitHub sigue igual. Esta está **apagada** hasta que se enciende en dos sitios.

## Lo que haces tú

1. **Sube la versión** de cada programa que hayas cambiado. Un programa cuya versión en el fichero sea la ya instalada se deja como está.
2. **Compila** el servidor y Studio (`npm run build` en cada uno). Los demás programas no se compilan.
3. **Crea el fichero** en tu ordenador, desde `ARMOR-DEVOPS`:

   ```
   py -3 scripts/update_bundle.py make --name primavera --component server --component studio --component devops
   ```

   Escribe `dist/bundle-primavera/armor-bundle-primavera.tar` y su `.sha256`. Firma con `node ~/.armor/sign.mjs` y la clave de las versiones; `--key FICHERO` indica otro fichero de clave, que debe ser la parte privada de la clave en la que confía la máquina. `py -3 scripts/update_bundle.py verify FICHERO` comprueba un fichero sin instalar nada.
4. En Studio: **Configuración > Actualizaciones > Actualizar desde un fichero**. Elige el fichero, pulsa **Subir y comprobar**, lee las versiones y los cambios y pulsa **Instalar**.

## Lo que hace la máquina

* Antes de descomprimir nada: el límite de tamaño, el espacio libre, solo ficheros normales con nombres conocidos, la firma de la lista (`armor-bundle/1|<sha256 de bundle.json>`), el tamaño y el SHA-256 de cada fichero, la firma de cada paquete (el `.sig2` de las versiones) y ningún enlace ni nombre que salga de su carpeta dentro de un paquete. Un fichero que falle algo se borra y no cambia nada. `ARMOR_MAINT_ALLOW_UNSIGNED` aquí no cuenta.
* No se instala nada hasta pulsar Instalar. Se permite una versión más antigua, con aviso y pidiendo otra vez la contraseña del administrador. Si el ayudante tiene autenticador, también se pide su código.
* Una instalación a la vez. Un programa que no está instalado en la máquina se omite.
* Todo servicio instalado que estaba sano antes debe estarlo después. Si alguno no lo está, **todos** los programas del fichero vuelven a lo que había, y Studio lo dice. Una instalación cortada por falta de corriente se deshace cuando el ayudante vuelve a arrancar. Los scripts nuevos (`devops`) reinician el propio ayudante: una copia efímera del código antiguo vigila ese reinicio y lo repone todo si el ayudante nuevo no se mantiene en marcha.
* Cada subida e instalación queda en el registro de auditoría del servidor y en el historial del ayudante.

Si las dependencias del servidor cambiaron, instalar ejecuta `npm ci`, que necesita internet (el registro de npm, no GitHub). Sin él la instalación falla y todo vuelve atrás.

## Encenderlo (en la máquina, como root)

El ayudante de la máquina debe ser uno que ya tenga esto: ejecuta una vez el instalador (`install_cm5.sh --with-maintenance`, o `deploy_cm5.sh`) con esta versión de los scripts. No hace falta ninguna unidad ni permiso nuevo: lo hace el ayudante de mantenimiento, que ya se ejecuta como root.

En `/opt/armor/etc/armor.maint.env`:

```
ARMOR_MAINT_BUNDLE=1
```

Después `sudo systemctl restart armor-maintenance`, y en Studio activa **Seguridad > Actualizar desde un fichero** (o pon `ARMOR_UPDATE_BUNDLE=1` en `/opt/armor/etc/armor.env`).

## Ajustes

| Ajuste | Fichero | De serie | Significado |
|---|---|---|---|
| `ARMOR_MAINT_BUNDLE` | `armor.maint.env` | apagado | `1` permite al ayudante aceptar un fichero |
| `ARMOR_MAINT_BUNDLE_MAX_MB` | `armor.maint.env` | 300 | el fichero más grande (1 a 2048) |
| `ARMOR_MAINT_BUNDLE_WAIT_S` | `armor.maint.env` | 60 | cuánto puede tardar un servicio en volver a estar sano |
| `ARMOR_MAINT_BUNDLE_SETTLE_S` | `armor.maint.env` | 20 | cuánto debe seguir sano para dar por buena la actualización |
| `ARMOR_MAINT_BUNDLE_UPLOAD` | `armor.maint.env` | `/opt/armor/data/update-bundle/upload.armorbundle` | dónde deja el servidor el fichero; cámbialo solo si la carpeta de datos del servidor está en otro sitio |
| `ARMOR_UPDATE_BUNDLE` | `armor.env` | apagado | de dónde parte la opción de Studio |
| `ARMOR_UPDATE_BUNDLE_MAX_MB` | `armor.env` | 300 | el fichero más grande que recibe el servidor; cuenta el menor de los dos límites |

El ayudante lee sus ajustes cada vez que los usa.

## Las apps de Android

El mismo fichero puede traer el APK firmado de la app del móvil y de la del reloj, solos o junto con programas. Cada APK necesita su `.sha256` al lado; qué app es y su versión se leen del propio fichero.

```
py -3 scripts/update_bundle.py make --name apps --apk ../ARMOR-ANDROID-CONTROL/dist/release-X.Y.Z/ARMOR-ANDROID-CONTROL-release.apk --apk ../ARMOR-WATCH/dist/release-X.Y.Z/ARMOR-WATCH-release.apk
```

La máquina los deja en `/opt/armor/app-releases`, solo cuando todo lo demás ha ido bien, y nunca cambia una app por otra más antigua. El servidor las ofrece a las apps de la red local cuando **Seguridad > Actualizar apps desde esta máquina** está encendido (o `ARMOR_APP_UPDATES=1`); un administrador también puede subir un solo APK en **Configuración > Actualizaciones > Apps de Android**. El móvil solo instala un APK firmado con el mismo certificado que la app que tiene, con un código de versión mayor y cuando su dueño pulsa el botón. El reloj recibe su app a través del móvil. Las apps de iPhone y Apple Watch no se pueden instalar así: el sistema no lo permite.

Un fichero con apps necesita un asistente de mantenimiento que las conozca: actualiza primero el asistente (`--component devops` en un fichero sin apps, o el instalador). Un asistente antiguo rechaza el fichero.

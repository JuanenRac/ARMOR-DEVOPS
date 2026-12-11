# Die Maschine aus einer signierten Datei aktualisieren, ohne GitHub

Ein Administrator lädt in Studio eine Datei hoch, und die Maschine bringt ihre A.R.M.O.R.-Programme (`server`, `studio`, `network`, `ai`, `voice`, `devops`) auf die darin enthaltenen Versionen. Der Weg über GitHub-Releases bleibt unverändert. Dieser hier ist **ausgeschaltet**, bis er an zwei Stellen eingeschaltet wird.

## Was du tust

1. **Erhöhe die Version** jedes geänderten Programms. Ein Programm, dessen Version in der Datei bereits installiert ist, bleibt wie es ist.
2. **Baue** Server und Studio (`npm run build` in beiden). Die anderen Programme brauchen keinen Build.
3. **Erstelle die Datei** auf deinem Rechner, aus `ARMOR-DEVOPS`:

   ```
   py -3 scripts/update_bundle.py make --name fruehling --component server --component studio --component devops
   ```

   Geschrieben werden `dist/bundle-fruehling/armor-bundle-fruehling.tar` und die `.sha256`. Signiert wird mit `node ~/.armor/sign.mjs` und dem Schlüssel der Releases; `--key DATEI` nennt eine andere Schlüsseldatei, die der private Teil des Schlüssels sein muss, dem die Maschine vertraut. `py -3 scripts/update_bundle.py verify DATEI` prüft eine Datei, ohne etwas zu installieren.
4. In Studio: **Konfiguration > Aktualisierungen > Aus einer Datei aktualisieren**. Datei wählen, **Hochladen und prüfen** drücken, Versionen und Änderungen lesen, **Installieren** drücken.

## Was die Maschine tut

* Bevor irgendetwas entpackt wird: Größengrenze, freier Speicher, nur normale Dateien mit bekannten Namen, die Signatur der Liste (`armor-bundle/1|<sha256 von bundle.json>`), Größe und SHA-256 jeder Datei, die Signatur jedes Pakets (die `.sig2` der Releases) und keine Verknüpfungen oder Namen, die in einem Paket ihren Ordner verlassen. Eine Datei, die an etwas davon scheitert, wird gelöscht, und nichts ändert sich. `ARMOR_MAINT_ALLOW_UNSIGNED` gilt hier nicht.
* Installiert wird erst nach Drücken von Installieren. Eine ältere Version ist erlaubt, mit Warnung und erneuter Eingabe des Administratorpassworts. Hat der Helfer einen Authentifikator, wird auch dessen Code verlangt.
* Immer nur eine Installation. Ein auf der Maschine nicht installiertes Programm wird ausgelassen.
* Jeder installierte Dienst, der vorher gesund war, muss es nachher sein. Ist einer es nicht, gehen **alle** Programme der Datei auf den vorherigen Stand zurück, und Studio sagt es. Ein durch Stromausfall abgebrochener Lauf wird beim nächsten Start des Helfers rückgängig gemacht. Neue Hilfsskripte (`devops`) starten den Helfer selbst neu: Eine kurzlebige Kopie des alten Codes überwacht diesen Neustart und stellt alles wieder her, falls der neue Helfer nicht läuft.
* Jedes Hochladen und Installieren steht im Prüfprotokoll des Servers und im Verlauf des Helfers.

Haben sich die Abhängigkeiten des Servers geändert, führt die Installation `npm ci` aus und braucht das Internet (die npm-Registry, nicht GitHub). Ohne schlägt sie fehl, und alles geht zurück.

## Einschalten (auf der Maschine, als root)

Der Helfer auf der Maschine muss diese Funktion bereits haben: Führe das Installationsskript (`install_cm5.sh --with-maintenance` oder `deploy_cm5.sh`) einmal mit dieser Version der Skripte aus. Es ist keine neue Unit und keine neue Berechtigung nötig: Die Arbeit erledigt der Wartungshelfer, der bereits als root läuft.

In `/opt/armor/etc/armor.maint.env`:

```
ARMOR_MAINT_BUNDLE=1
```

Dann `sudo systemctl restart armor-maintenance`, und in Studio **Sicherheit > Aus einer Datei aktualisieren** einschalten (oder `ARMOR_UPDATE_BUNDLE=1` in `/opt/armor/etc/armor.env` setzen).

## Einstellungen

| Einstellung | Datei | Standard | Bedeutung |
|---|---|---|---|
| `ARMOR_MAINT_BUNDLE` | `armor.maint.env` | aus | `1` erlaubt dem Helfer, eine Datei anzunehmen |
| `ARMOR_MAINT_BUNDLE_MAX_MB` | `armor.maint.env` | 300 | größte Datei (1 bis 2048) |
| `ARMOR_MAINT_BUNDLE_WAIT_S` | `armor.maint.env` | 60 | wie lange ein Dienst brauchen darf, um wieder gesund zu sein |
| `ARMOR_MAINT_BUNDLE_SETTLE_S` | `armor.maint.env` | 20 | wie lange er gesund bleiben muss, damit die Aktualisierung zählt |
| `ARMOR_MAINT_BUNDLE_UPLOAD` | `armor.maint.env` | `/opt/armor/data/update-bundle/upload.armorbundle` | wo der Server die Datei ablegt; nur ändern, wenn der Datenordner des Servers woanders liegt |
| `ARMOR_UPDATE_BUNDLE` | `armor.env` | aus | Ausgangswert der Option in Studio |
| `ARMOR_UPDATE_BUNDLE_MAX_MB` | `armor.env` | 300 | größte Datei, die der Server annimmt; es zählt die kleinere der beiden Grenzen |

Der Helfer liest seine Einstellungen bei jeder Verwendung neu.

## Die Android-Apps

Dieselbe Datei kann die signierte APK der Telefon-App und der Uhren-App mitbringen, allein oder zusammen mit Programmen. Jede APK braucht ihre `.sha256` daneben; welche App es ist und ihre Version werden aus der Datei selbst gelesen.

```
py -3 scripts/update_bundle.py make --name apps --apk ../ARMOR-ANDROID-CONTROL/dist/release-X.Y.Z/ARMOR-ANDROID-CONTROL-release.apk --apk ../ARMOR-WATCH/dist/release-X.Y.Z/ARMOR-WATCH-release.apk
```

Die Maschine legt sie in `/opt/armor/app-releases` ab, nur wenn alles andere gut ging, und ersetzt eine App nie durch eine ältere. Der Server bietet sie den Apps im lokalen Netz an, sobald **Sicherheit > App-Updates von dieser Maschine** eingeschaltet ist (oder `ARMOR_APP_UPDATES=1`); ein Administrator kann auch eine einzelne APK unter **Konfiguration > Updates > Android-Apps** hochladen. Ein Telefon installiert nur eine APK, die mit demselben Zertifikat wie seine App signiert ist, einen höheren Versionscode hat, und nur wenn die Person die Taste drückt. Die Uhr bekommt ihre App über das Telefon. Apps für iPhone und Apple Watch lassen sich so nicht installieren: das System erlaubt es nicht.

Eine Datei mit Apps braucht einen Wartungshelfer, der sie kennt: zuerst den Helfer aktualisieren (`--component devops` in einer Datei ohne Apps oder das Installationsskript). Ein älterer Helfer lehnt die Datei ab.

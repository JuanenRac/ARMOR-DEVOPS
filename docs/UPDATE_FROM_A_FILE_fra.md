# Mettre à jour la machine depuis un fichier signé, sans GitHub

Un administrateur envoie un fichier dans Studio et la machine fait passer ses programmes A.R.M.O.R. (`server`, `studio`, `network`, `ai`, `voice`, `devops`) aux versions qu'il contient. La voie des versions publiées sur GitHub reste inchangée. Celle-ci est **désactivée** tant qu'elle n'est pas activée à deux endroits.

## Ce que vous faites

1. **Augmentez la version** de chaque programme modifié. Un programme dont la version dans le fichier est déjà installée est laissé tel quel.
2. **Compilez** le serveur et Studio (`npm run build` dans chacun). Les autres programmes ne se compilent pas.
3. **Créez le fichier** sur votre ordinateur, depuis `ARMOR-DEVOPS` :

   ```
   py -3 scripts/update_bundle.py make --name printemps --component server --component studio --component devops
   ```

   Il écrit `dist/bundle-printemps/armor-bundle-printemps.tar` et son `.sha256`. Il signe avec `node ~/.armor/sign.mjs` et la clé des versions ; `--key FICHIER` désigne un autre fichier de clé, qui doit être la partie privée de la clé à laquelle la machine fait confiance. `py -3 scripts/update_bundle.py verify FICHIER` vérifie un fichier sans rien installer.
4. Dans Studio : **Configuration > Mises à jour > Mettre à jour depuis un fichier**. Choisissez le fichier, appuyez sur **Envoyer et vérifier**, lisez les versions et les changements, appuyez sur **Installer**.

## Ce que fait la machine

* Avant de décompresser quoi que ce soit : la limite de taille, l'espace libre, uniquement des fichiers ordinaires aux noms connus, la signature de la liste (`armor-bundle/1|<sha256 de bundle.json>`), la taille et le SHA-256 de chaque fichier, la signature de chaque paquet (le `.sig2` des versions) et aucun lien ni nom sortant de son dossier dans un paquet. Un fichier qui échoue est supprimé et rien ne change. `ARMOR_MAINT_ALLOW_UNSIGNED` ne compte pas ici.
* Rien n'est installé avant d'appuyer sur Installer. Une version plus ancienne est permise, avec un avertissement et le mot de passe de l'administrateur à nouveau. Si l'assistant a un authentificateur, son code est aussi demandé.
* Une seule installation à la fois. Un programme non installé sur la machine est ignoré.
* Tout service installé qui était sain avant doit l'être après. Sinon, **tous** les programmes du fichier reviennent à l'état précédent, et Studio le dit. Une installation coupée par une panne de courant est annulée au redémarrage de l'assistant. De nouveaux scripts (`devops`) redémarrent l'assistant lui-même : une copie éphémère de l'ancien code surveille ce redémarrage et rétablit tout si le nouvel assistant ne reste pas en marche.
* Chaque envoi et chaque installation figurent dans le journal d'audit du serveur et dans l'historique de l'assistant.

Si les dépendances du serveur ont changé, l'installation lance `npm ci`, qui a besoin d'internet (le registre npm, pas GitHub). Sans lui, l'installation échoue et tout revient en arrière.

## L'activer (sur la machine, en root)

L'assistant de la machine doit déjà disposer de cette fonction : lancez une fois l'installateur (`install_cm5.sh --with-maintenance`, ou `deploy_cm5.sh`) avec cette version des scripts. Aucune nouvelle unité ni permission n'est nécessaire : c'est l'assistant de maintenance, déjà exécuté en root, qui fait le travail.

Dans `/opt/armor/etc/armor.maint.env` :

```
ARMOR_MAINT_BUNDLE=1
```

Puis `sudo systemctl restart armor-maintenance`, et dans Studio activez **Sécurité > Mettre à jour depuis un fichier** (ou mettez `ARMOR_UPDATE_BUNDLE=1` dans `/opt/armor/etc/armor.env`).

## Réglages

| Réglage | Fichier | Par défaut | Signification |
|---|---|---|---|
| `ARMOR_MAINT_BUNDLE` | `armor.maint.env` | désactivé | `1` permet à l'assistant d'accepter un fichier |
| `ARMOR_MAINT_BUNDLE_MAX_MB` | `armor.maint.env` | 300 | le plus grand fichier (1 à 2048) |
| `ARMOR_MAINT_BUNDLE_WAIT_S` | `armor.maint.env` | 60 | le temps qu'un service peut mettre à redevenir sain |
| `ARMOR_MAINT_BUNDLE_SETTLE_S` | `armor.maint.env` | 20 | le temps qu'il doit rester sain pour que la mise à jour compte |
| `ARMOR_MAINT_BUNDLE_UPLOAD` | `armor.maint.env` | `/opt/armor/data/update-bundle/upload.armorbundle` | où le serveur dépose le fichier ; à changer seulement si le dossier de données du serveur est ailleurs |
| `ARMOR_UPDATE_BUNDLE` | `armor.env` | désactivé | valeur de départ de l'option de Studio |
| `ARMOR_UPDATE_BUNDLE_MAX_MB` | `armor.env` | 300 | le plus grand fichier que reçoit le serveur ; la plus petite des deux limites compte |

L'assistant relit ses réglages à chaque utilisation.

## Les applications Android

Le même fichier peut apporter l'APK signé de l'application du téléphone et de celle de la montre, seuls ou avec des programmes. Chaque APK a besoin de son `.sha256` à côté ; l'application et sa version sont lues dans le fichier lui-même.

```
py -3 scripts/update_bundle.py make --name apps --apk ../ARMOR-ANDROID-CONTROL/dist/release-X.Y.Z/ARMOR-ANDROID-CONTROL-release.apk --apk ../ARMOR-WATCH/dist/release-X.Y.Z/ARMOR-WATCH-release.apk
```

La machine les dépose dans `/opt/armor/app-releases`, seulement quand tout le reste s'est bien passé, et ne remplace jamais une application par une plus ancienne. Le serveur les propose aux applications du réseau local dès que **Sécurité > Mises à jour des applications depuis cette machine** est activé (ou `ARMOR_APP_UPDATES=1`) ; un administrateur peut aussi envoyer un seul APK dans **Configuration > Mises à jour > Applications Android**. Un téléphone n'installe qu'un APK signé avec le même certificat que l'application qu'il a, avec un code de version supérieur, et quand la personne appuie sur le bouton. La montre reçoit son application par le téléphone. Les applications iPhone et Apple Watch ne peuvent pas être installées ainsi : le système ne le permet pas.

Un fichier contenant des applications demande un assistant de maintenance qui les connaît : mettez d'abord l'assistant à jour (`--component devops` dans un fichier sans applications, ou l'installateur). Un assistant plus ancien refuse le fichier.

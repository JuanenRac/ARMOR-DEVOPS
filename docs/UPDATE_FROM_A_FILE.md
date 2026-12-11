# Updating the machine from a signed file, without GitHub

An administrator uploads one file in Studio and the machine moves its A.R.M.O.R. programs (`server`, `studio`, `network`, `ai`, `voice`, `devops`) to the versions inside it. The way through GitHub releases stays as it was. This one is **off** until it is switched on in two places.

## What you do

1. **Raise the version** of each program you changed. A program whose version in the file is the one already installed is left as it is.
2. **Build** the server and Studio (`npm run build` in each). The other programs need no build.
3. **Make the file** on your computer, from `ARMOR-DEVOPS`:

   ```
   py -3 scripts/update_bundle.py make --name spring --component server --component studio --component devops
   ```

   It writes `dist/bundle-spring/armor-bundle-spring.tar` and its `.sha256`. It signs with `node ~/.armor/sign.mjs` and the key of the releases; `--key FILE` names another key file, which must be the private half of the key the machine trusts. `py -3 scripts/update_bundle.py verify FILE` checks a file without installing anything.
4. In Studio: **Configuration > Updates > Update from a file**. Choose the file, press **Upload and check**, read the versions and the changes, press **Install**.

## What the machine does

* Before anything is unpacked: the size limit, the free space, only plain files with known names, the signature of the list (`armor-bundle/1|<sha256 of bundle.json>`), the size and SHA-256 of every file, the signature of every package (the `.sig2` of the releases) and no links or names that leave their folder inside a package. A file that fails any of these is deleted and nothing changes. `ARMOR_MAINT_ALLOW_UNSIGNED` does not count here.
* Nothing is installed until Install is pressed. An older version is allowed, with a warning and the administrator's password again. When the helper has an authenticator, its code is asked too.
* One installation at a time. A program that is not installed on the machine is left out.
* Every installed service that was well before must be well afterwards. If one is not, **every** program of the file goes back to what was there, and Studio says so. A run cut by a power loss is undone when the helper starts again. New helper scripts (`devops`) restart the helper itself: a short-lived copy of the old code watches that restart and puts everything back if the new helper does not stay up.
* Every upload and installation is written in the audit trail of the server and in the history of the helper.

When the dependencies of the server changed, installing runs `npm ci`, which needs the internet (the npm registry, not GitHub). Without it the installation fails and everything goes back.

## Switching it on (on the machine, as root)

The helper that runs on the machine must be one that has this: run the installer (`install_cm5.sh --with-maintenance`, or `deploy_cm5.sh`) once with this version of the scripts. No new unit and no new permission are needed: the maintenance helper, which already runs as root, does the work.

In `/opt/armor/etc/armor.maint.env`:

```
ARMOR_MAINT_BUNDLE=1
```

Then `sudo systemctl restart armor-maintenance`, and in Studio switch on **Security > Update from a file** (or put `ARMOR_UPDATE_BUNDLE=1` in `/opt/armor/etc/armor.env`).

## Settings

| Setting | File | Default | Meaning |
|---|---|---|---|
| `ARMOR_MAINT_BUNDLE` | `armor.maint.env` | off | `1` lets the helper take a file |
| `ARMOR_MAINT_BUNDLE_MAX_MB` | `armor.maint.env` | 300 | the largest file (1 to 2048) |
| `ARMOR_MAINT_BUNDLE_WAIT_S` | `armor.maint.env` | 60 | how long a service may take to be well again |
| `ARMOR_MAINT_BUNDLE_SETTLE_S` | `armor.maint.env` | 20 | how long it must stay well before the update counts |
| `ARMOR_MAINT_BUNDLE_UPLOAD` | `armor.maint.env` | `/opt/armor/data/update-bundle/upload.armorbundle` | where the server leaves the file; change it only if the data folder of the server is elsewhere |
| `ARMOR_UPDATE_BUNDLE` | `armor.env` | off | where the Studio option starts |
| `ARMOR_UPDATE_BUNDLE_MAX_MB` | `armor.env` | 300 | the largest file the server receives; the smaller of the two limits counts |

The helper reads its settings every time they are used.

## The Android apps

The same file can bring the signed APK of the phone app and of the watch app, alone or together with programs. Each APK needs its `.sha256` beside it; which app it is and its version are read from the file itself.

```
py -3 scripts/update_bundle.py make --name apps --apk ../ARMOR-ANDROID-CONTROL/dist/release-X.Y.Z/ARMOR-ANDROID-CONTROL-release.apk --apk ../ARMOR-WATCH/dist/release-X.Y.Z/ARMOR-WATCH-release.apk
```

The machine leaves them in `/opt/armor/app-releases`, only when everything else went well, and never replaces an app with an older one. The server offers them to the apps on the local network once **Security > App updates from this machine** is on (or `ARMOR_APP_UPDATES=1`); an administrator can also upload a single APK in **Configuration > Updates > Android apps**. A phone only installs an APK signed with the same certificate as the app it has, with a higher version code, and when its person presses the button. The watch gets its app through the phone. iPhone and Apple Watch apps cannot be installed this way: the system does not allow it.

A file with apps needs a maintenance helper that knows them: update the helper first (`--component devops` in a file without apps, or the installer). An older helper refuses the file.

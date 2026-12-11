# Aggiornare la macchina da un file firmato, senza GitHub

Un amministratore carica un file in Studio e la macchina porta i suoi programmi A.R.M.O.R. (`server`, `studio`, `network`, `ai`, `voice`, `devops`) alle versioni che contiene. La via delle versioni pubblicate su GitHub resta com'era. Questa è **spenta** finché non viene accesa in due punti.

## Cosa fai tu

1. **Aumenta la versione** di ogni programma modificato. Un programma la cui versione nel file è già installata resta com'è.
2. **Compila** il server e Studio (`npm run build` in ciascuno). Gli altri programmi non si compilano.
3. **Crea il file** sul tuo computer, da `ARMOR-DEVOPS`:

   ```
   py -3 scripts/update_bundle.py make --name primavera --component server --component studio --component devops
   ```

   Scrive `dist/bundle-primavera/armor-bundle-primavera.tar` e il suo `.sha256`. Firma con `node ~/.armor/sign.mjs` e la chiave delle versioni; `--key FILE` indica un altro file di chiave, che deve essere la parte privata della chiave di cui la macchina si fida. `py -3 scripts/update_bundle.py verify FILE` controlla un file senza installare nulla.
4. In Studio: **Configurazione > Aggiornamenti > Aggiorna da un file**. Scegli il file, premi **Carica e controlla**, leggi versioni e modifiche, premi **Installa**.

## Cosa fa la macchina

* Prima di estrarre qualsiasi cosa: il limite di dimensione, lo spazio libero, solo file normali con nomi noti, la firma dell'elenco (`armor-bundle/1|<sha256 di bundle.json>`), dimensione e SHA-256 di ogni file, la firma di ogni pacchetto (il `.sig2` delle versioni) e nessun collegamento né nome che esca dalla sua cartella dentro un pacchetto. Un file che non supera questi controlli viene cancellato e nulla cambia. `ARMOR_MAINT_ALLOW_UNSIGNED` qui non conta.
* Non si installa nulla finché non premi Installa. Una versione precedente è permessa, con avviso e di nuovo la password dell'amministratore. Se l'assistente ha un autenticatore, viene chiesto anche il codice.
* Un'installazione alla volta. Un programma non installato sulla macchina viene escluso.
* Ogni servizio installato che stava bene prima deve stare bene dopo. Se uno non lo è, **tutti** i programmi del file tornano com'erano, e Studio lo dice. Un'installazione interrotta da un blackout viene annullata al riavvio dell'assistente. I nuovi script (`devops`) riavviano l'assistente stesso: una copia temporanea del vecchio codice sorveglia il riavvio e ripristina tutto se il nuovo assistente non resta attivo.
* Ogni caricamento e installazione è scritto nel registro di controllo del server e nella cronologia dell'assistente.

Se le dipendenze del server sono cambiate, l'installazione esegue `npm ci`, che richiede internet (il registro npm, non GitHub). Senza, l'installazione fallisce e tutto torna indietro.

## Accenderlo (sulla macchina, come root)

L'assistente della macchina deve già avere questa funzione: esegui una volta l'installatore (`install_cm5.sh --with-maintenance`, o `deploy_cm5.sh`) con questa versione degli script. Non serve nessuna nuova unità né nuovo permesso: il lavoro lo fa l'assistente di manutenzione, che già gira come root.

In `/opt/armor/etc/armor.maint.env`:

```
ARMOR_MAINT_BUNDLE=1
```

Poi `sudo systemctl restart armor-maintenance`, e in Studio attiva **Sicurezza > Aggiorna da un file** (oppure metti `ARMOR_UPDATE_BUNDLE=1` in `/opt/armor/etc/armor.env`).

## Impostazioni

| Impostazione | File | Predefinito | Significato |
|---|---|---|---|
| `ARMOR_MAINT_BUNDLE` | `armor.maint.env` | spento | `1` permette all'assistente di accettare un file |
| `ARMOR_MAINT_BUNDLE_MAX_MB` | `armor.maint.env` | 300 | il file più grande (da 1 a 2048) |
| `ARMOR_MAINT_BUNDLE_WAIT_S` | `armor.maint.env` | 60 | quanto può impiegare un servizio a tornare sano |
| `ARMOR_MAINT_BUNDLE_SETTLE_S` | `armor.maint.env` | 20 | quanto deve restare sano perché l'aggiornamento valga |
| `ARMOR_MAINT_BUNDLE_UPLOAD` | `armor.maint.env` | `/opt/armor/data/update-bundle/upload.armorbundle` | dove il server lascia il file; cambialo solo se la cartella dati del server è altrove |
| `ARMOR_UPDATE_BUNDLE` | `armor.env` | spento | valore iniziale dell'opzione di Studio |
| `ARMOR_UPDATE_BUNDLE_MAX_MB` | `armor.env` | 300 | il file più grande che il server riceve; vale il minore dei due limiti |

L'assistente legge le sue impostazioni ogni volta che le usa.

## Le app Android

Lo stesso file può portare l'APK firmato dell'app del telefono e di quella dell'orologio, da soli o insieme ai programmi. Ogni APK ha bisogno del suo `.sha256` accanto; di quale app si tratta e la sua versione si leggono dal file stesso.

```
py -3 scripts/update_bundle.py make --name apps --apk ../ARMOR-ANDROID-CONTROL/dist/release-X.Y.Z/ARMOR-ANDROID-CONTROL-release.apk --apk ../ARMOR-WATCH/dist/release-X.Y.Z/ARMOR-WATCH-release.apk
```

La macchina li lascia in `/opt/armor/app-releases`, solo quando tutto il resto è andato bene, e non sostituisce mai un'app con una più vecchia. Il server le offre alle app della rete locale quando **Sicurezza > Aggiornamenti delle app da questa macchina** è acceso (o `ARMOR_APP_UPDATES=1`); un amministratore può anche caricare un solo APK in **Configurazione > Aggiornamenti > App Android**. Un telefono installa solo un APK firmato con lo stesso certificato dell'app che ha, con un codice di versione maggiore, e quando la persona preme il pulsante. L'orologio riceve la sua app dal telefono. Le app per iPhone e Apple Watch non si possono installare così: il sistema non lo permette.

Un file con le app richiede un assistente di manutenzione che le conosca: aggiorna prima l'assistente (`--component devops` in un file senza app, o l'installatore). Un assistente più vecchio rifiuta il file.

# GitHub を使わず、署名済みファイルでマシンを更新する

管理者が Studio でファイルを1つアップロードすると、マシンは A.R.M.O.R. のプログラム（`server`、`studio`、`network`、`ai`、`voice`、`devops`）をファイル内のバージョンにします。GitHub リリースによる更新はこれまでどおりです。この方法は2か所で有効にするまで**オフ**です。

## 利用者が行うこと

1. 変更した各プログラムの**バージョンを上げます**。ファイル内のバージョンがインストール済みと同じプログラムは、そのままになります。
2. サーバーと Studio を**ビルドします**（それぞれで `npm run build`）。他のプログラムはビルド不要です。
3. 自分のコンピューターの `ARMOR-DEVOPS` で**ファイルを作成します**。

   ```
   py -3 scripts/update_bundle.py make --name spring --component server --component studio --component devops
   ```

   `dist/bundle-spring/armor-bundle-spring.tar` とその `.sha256` が作られます。署名には `node ~/.armor/sign.mjs` とリリース用の鍵を使います。`--key ファイル` で別の鍵ファイルを指定できますが、マシンが信頼する鍵の秘密鍵でなければなりません。`py -3 scripts/update_bundle.py verify ファイル` は何もインストールせずに検査します。
4. Studio の**設定 > 更新 > ファイルから更新**でファイルを選び、**アップロードして検査**を押し、バージョンと変更内容を確認して**インストール**を押します。

## マシンが行うこと

* 何かを展開する前に、サイズ上限、空き容量、既知の名前の通常ファイルのみであること、一覧の署名（`armor-bundle/1|<bundle.json の sha256>`）、各ファイルのサイズと SHA-256、各パッケージの署名（リリースの `.sig2`）、パッケージ内にリンクやフォルダー外へ出る名前がないことを確認します。どれかに失敗したファイルは削除され、何も変わりません。ここでは `ARMOR_MAINT_ALLOW_UNSIGNED` は無効です。
* 「インストール」を押すまで何もインストールしません。古いバージョンは、警告を表示し管理者パスワードを再入力すれば許可されます。ヘルパーに認証アプリが設定されていれば、そのコードも求められます。
* インストールは一度に1つです。マシンに入っていないプログラムは対象外です。
* 事前に正常だったサービスは、すべて事後も正常でなければなりません。1つでも正常でなければ、ファイル内の**すべての**プログラムを元に戻し、Studio がそれを表示します。停電で中断した実行は、ヘルパーの再起動時に取り消されます。新しい補助スクリプト（`devops`）はヘルパー自身を再起動します。古いコードの一時的なコピーがその再起動を監視し、新しいヘルパーが動き続けなければすべてを元に戻します。
* アップロードとインストールはすべて、サーバーの監査ログとヘルパーの履歴に記録されます。

サーバーの依存関係が変わった場合は `npm ci` を実行するためインターネット接続が必要です（GitHub ではなく npm レジストリ）。接続がなければ失敗し、すべて元に戻ります。

## 有効にする（マシン上で root として）

マシンのヘルパーがこの機能を持っている必要があります。このバージョンのスクリプトでインストーラー（`install_cm5.sh --with-maintenance` または `deploy_cm5.sh`）を一度実行してください。新しいユニットや権限は不要です。すでに root で動作しているメンテナンスヘルパーが処理します。

`/opt/armor/etc/armor.maint.env` に追記します。

```
ARMOR_MAINT_BUNDLE=1
```

次に `sudo systemctl restart armor-maintenance` を実行し、Studio の**セキュリティ > ファイルから更新**をオンにします（または `/opt/armor/etc/armor.env` に `ARMOR_UPDATE_BUNDLE=1` を設定します）。

## 設定

| 設定 | ファイル | 既定値 | 意味 |
|---|---|---|---|
| `ARMOR_MAINT_BUNDLE` | `armor.maint.env` | オフ | `1` でヘルパーがファイルを受け付ける |
| `ARMOR_MAINT_BUNDLE_MAX_MB` | `armor.maint.env` | 300 | 最大ファイルサイズ（1〜2048） |
| `ARMOR_MAINT_BUNDLE_WAIT_S` | `armor.maint.env` | 60 | サービスが正常に戻るまでの猶予（秒） |
| `ARMOR_MAINT_BUNDLE_SETTLE_S` | `armor.maint.env` | 20 | 更新成功とみなすまで正常を保つ時間（秒） |
| `ARMOR_MAINT_BUNDLE_UPLOAD` | `armor.maint.env` | `/opt/armor/data/update-bundle/upload.armorbundle` | サーバーがファイルを置く場所。サーバーのデータフォルダーが別の場所の場合のみ変更 |
| `ARMOR_UPDATE_BUNDLE` | `armor.env` | オフ | Studio の設定の初期値 |
| `ARMOR_UPDATE_BUNDLE_MAX_MB` | `armor.env` | 300 | サーバーが受け取る最大サイズ。2つの上限の小さい方が有効 |

ヘルパーは設定を使うたびに読み直します。

## Android アプリ

同じファイルに、電話用アプリと時計用アプリの署名済み APK を入れることができます。単独でも、プログラムと一緒でもかまいません。各 APK の隣に `.sha256` が必要です。どのアプリか、そのバージョンはファイル自体から読み取ります。

```
py -3 scripts/update_bundle.py make --name apps --apk ../ARMOR-ANDROID-CONTROL/dist/release-X.Y.Z/ARMOR-ANDROID-CONTROL-release.apk --apk ../ARMOR-WATCH/dist/release-X.Y.Z/ARMOR-WATCH-release.apk
```

マシンは、ほかのすべてがうまくいった場合にのみ APK を `/opt/armor/app-releases` に置き、アプリを古いものに置き換えることはありません。**セキュリティ > このマシンからのアプリ更新** をオンにする（または `ARMOR_APP_UPDATES=1`）と、サーバーはローカルネットワークのアプリに提供します。管理者は **設定 > 更新 > Android アプリ** で APK を 1 つだけアップロードすることもできます。電話がインストールするのは、今のアプリと同じ証明書で署名され、バージョンコードが大きい APK だけで、利用者がボタンを押したときに限ります。時計のアプリは電話を経由して届きます。iPhone と Apple Watch のアプリはこの方法ではインストールできません。システムが許可していないためです。

アプリを含むファイルには、それに対応した保守ヘルパーが必要です。先にヘルパーを更新してください（アプリを含まないファイルの `--component devops`、またはインストーラー）。古いヘルパーはファイルを拒否します。

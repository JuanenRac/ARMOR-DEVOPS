# バックアップ、復元、以前の版に戻す

言語: [English](RECOVERY.md) · [Español](RECOVERY_spa.md) · [Deutsch](RECOVERY_deu.md) · [Français](RECOVERY_fra.md) · [Italiano](RECOVERY_ita.md) · [中文](RECOVERY_zho.md) · [Português](RECOVERY_por.md)

## 毎日のバックアップ

* `--with-backup` は 1 日に 1 つ暗号化アーカイブを作ります。**新しい 14 個**を残します(`--backup-keep N`。`0` はディスクが一杯になるまですべて残します)。
* `--backup-copy-to DIR` は各アーカイブをマウントした共有フォルダーや外付けディスクにもコピーします。
* `--backup-settings on`(指定しなければ無効)は `etc/`(秘密情報、ブローカーのアカウント、認証局)も含めます。新しいディスクを、全ノードを登録し直さずに再構築できます。このときバックアップは root で動き、アーカイブは root だけが読める `backups-settings/` に置かれます。
* 3 つの選択は `etc/armor.backup.conf` に記憶されます。パスフレーズはアーカイブに入りません。**別の場所にも控えを保管してください**。

## 復元

データフォルダーはアーカイブ全体を展開し終えてから移動します。サーバーの動作中はコマンドは拒否されます。設定は別のフォルダーに出され、使用中の設定を上書きしません。

```bash
sudo systemctl stop armor-server
sudo /opt/armor/bin/restore_data.sh --file armor-data-....tar.gz.enc --data-dir /opt/armor/data --passphrase-file /opt/armor/etc/armor.backup.passphrase --apply --etc-to /root/armor-settings
sudo systemctl start armor-server
```

## 更新前のコピー

* 更新やインストーラーの再実行がプログラムを変える前に、`etc/` と `data/`(録画を除く)を `backups-update/` にコピーします。読めるのは root だけで、**暗号化されていません**。これは意図的に暗号化していません。`backups/before-own-users-*`（各サービスに専用ユーザーを割り当てるときに作成）も同様で、読めるのは root だけです。
* 新しい 3 個を残します。`etc/armor.maint.env` の `ARMOR_MAINT_PRE_UPDATE_BACKUP=N` で数を変えます。`0` で無効になります。コピーできない場合は何も更新しません。
* 古いプログラムに戻しても、データは**自動では**戻りません。サービスを止め、アーカイブを空のフォルダーに展開して、必要なものをコピーしてください。

## 以前の版に戻す

サーバーを戻すとサーバーだけが、Studio を戻すと Studio だけが変わります。インストーラーの再実行が失敗した場合は、置き換えた他のプログラムとユニットも元に戻ります。

## ブリッジ

新しいブリッジは、指定した機器にだけアクセスできます（指定がなければ `armor/device/<ブリッジ名>/#` のみ）。コンソールから追加した場合も同じです。`bridge-scope` で一覧を変更します。`all` は家中のすべての機器を許可するもので、意図して指定した場合に限ります。既存のブリッジの権限は変わりません。

```bash
sudo /opt/armor/bin/mqtt_identity.sh add bridge zigbee porch garage
sudo /opt/armor/bin/mqtt_identity.sh bridge-scope zigbee porch garage
sudo /opt/armor/bin/mqtt_identity.sh bridge-scope zigbee all
```

## 確認

`armor_doctor.py` は証明書の期限が 30 日以内なら警告し、期限切れの場合や最新のバックアップが未完了または 2 日より古い場合は失敗にします。

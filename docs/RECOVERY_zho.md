# 备份、恢复与回退

语言: [English](RECOVERY.md) · [Español](RECOVERY_spa.md) · [Deutsch](RECOVERY_deu.md) · [Français](RECOVERY_fra.md) · [Italiano](RECOVERY_ita.md) · [日本語](RECOVERY_jpn.md) · [Português](RECOVERY_por.md)

## 每日备份

* `--with-backup` 每天生成一个加密归档,保留**最新的 14 个**(`--backup-keep N`;`0` 表示全部保留,直到磁盘写满)。
* `--backup-copy-to DIR` 还会把每个归档复制到已挂载的共享目录或外接磁盘。
* `--backup-settings on`(不指定则关闭)同时包含 `etc/`:密钥、代理账户和证书颁发机构,这样换新磁盘时无需重新添加每个节点。此时备份以 root 运行,归档放在只有 root 能读的 `backups-settings/`。
* 这三项选择记录在 `etc/armor.backup.conf`。口令从不写入归档:**请在别处另存一份**。

## 恢复

只有整个归档解包完成后才移动数据目录;服务器运行时该命令会被拒绝。设置会放到单独的目录,绝不覆盖正在使用的设置。

```bash
sudo systemctl stop armor-server
sudo /opt/armor/bin/restore_data.sh --file armor-data-....tar.gz.enc --data-dir /opt/armor/data --passphrase-file /opt/armor/etc/armor.backup.passphrase --apply --etc-to /root/armor-settings
sudo systemctl start armor-server
```

## 更新前的副本

* 在更新或再次运行安装脚本改动程序之前,`etc/` 和 `data/`(不含录像)会复制到 `backups-update/`。只有 root 能读;它**未加密**。它有意不加密，`backups/before-own-users-*`（在各服务改用独立用户时生成）也一样：只有 root 能读取。
* 保留最新的 3 个。在 `etc/armor.maint.env` 中用 `ARMOR_MAINT_PRE_UPDATE_BACKUP=N` 修改数量;`0` 关闭。无法生成副本时不做任何更新。
* 回退到旧程序**不会**自动恢复数据。如需恢复,请停止服务,把归档解包到空目录,再复制需要的内容。

## 回退

回退服务器只改变服务器,回退 Studio 只改变 Studio。再次运行安装脚本失败时,也会恢复它替换过的其他程序和单元。

## 网桥

新网桥只能访问为它声明的设备（未声明时只能访问 `armor/device/<网桥名>/#`），从控制台添加时也是如此。`bridge-scope` 修改列表；`all` 授予家中所有设备，仅在明确需要时使用。已有的网桥保留原有权限。

```bash
sudo /opt/armor/bin/mqtt_identity.sh add bridge zigbee porch garage
sudo /opt/armor/bin/mqtt_identity.sh bridge-scope zigbee porch garage
sudo /opt/armor/bin/mqtt_identity.sh bridge-scope zigbee all
```

## 检查

`armor_doctor.py` 在证书 30 天内到期时发出警告;证书已过期,或最新备份未完成、超过两天时判为失败。

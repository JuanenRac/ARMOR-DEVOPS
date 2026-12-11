# 无需 GitHub，用已签名的文件更新设备

管理员在 Studio 中上传一个文件，设备便将其 A.R.M.O.R. 程序（`server`、`studio`、`network`、`ai`、`voice`、`devops`）更新到文件中的版本。通过 GitHub 发布版本更新的方式保持不变。本方式默认**关闭**，需要在两处开启。

## 您需要做的

1. **提升版本号**：为每个修改过的程序提升版本。文件中版本与已安装版本相同的程序保持不变。
2. **构建**服务器和 Studio（各自执行 `npm run build`）。其他程序无需构建。
3. 在您的电脑上于 `ARMOR-DEVOPS` 中**制作文件**：

   ```
   py -3 scripts/update_bundle.py make --name spring --component server --component studio --component devops
   ```

   生成 `dist/bundle-spring/armor-bundle-spring.tar` 及其 `.sha256`。使用 `node ~/.armor/sign.mjs` 和发布密钥签名；`--key 文件` 可指定其他密钥文件，但必须是设备所信任公钥对应的私钥。`py -3 scripts/update_bundle.py verify 文件` 只检查文件而不安装。
4. 在 Studio 中进入**配置 > 更新 > 从文件更新**：选择文件，点击**上传并检查**，阅读版本和变更内容，点击**安装**。

## 设备所做的

* 解压任何内容之前：检查大小限制、可用空间、仅包含名称已知的普通文件、清单签名（`armor-bundle/1|<bundle.json 的 sha256>`）、每个文件的大小和 SHA-256、每个软件包的签名（发布版本的 `.sig2`），且软件包内不得有链接或跳出目录的名称。任一项不通过，文件即被删除，设备不做任何改动。`ARMOR_MAINT_ALLOW_UNSIGNED` 在此无效。
* 点击“安装”之前不会安装任何内容。允许安装旧版本，但会给出警告并要求再次输入管理员密码。若维护助手启用了验证器，还需输入验证码。
* 同一时间只进行一次安装。设备上未安装的程序会被跳过。
* 安装前正常的每个服务在安装后也必须正常。若有任一不正常，文件中的**所有**程序都恢复原状，Studio 会给出提示。因断电而中断的安装会在维护助手再次启动时撤销。新的辅助脚本（`devops`）会重启维护助手本身：旧代码的一个临时副本会监视该重启，若新助手无法持续运行则恢复全部内容。
* 每次上传和安装都记录在服务器审计日志和维护助手历史中。

如果服务器依赖项发生变化，安装时会执行 `npm ci`，需要联网（访问 npm 仓库，而非 GitHub）。无法联网时安装失败并全部回退。

## 开启（在设备上以 root 身份）

设备上的维护助手必须已具备此功能：用本版本脚本运行一次安装程序（`install_cm5.sh --with-maintenance` 或 `deploy_cm5.sh`）。无需新的服务单元或新权限：工作由已经以 root 运行的维护助手完成。

在 `/opt/armor/etc/armor.maint.env` 中写入：

```
ARMOR_MAINT_BUNDLE=1
```

然后执行 `sudo systemctl restart armor-maintenance`，并在 Studio 中打开**安全 > 从文件更新**（或在 `/opt/armor/etc/armor.env` 中设置 `ARMOR_UPDATE_BUNDLE=1`）。

## 设置

| 设置 | 文件 | 默认值 | 含义 |
|---|---|---|---|
| `ARMOR_MAINT_BUNDLE` | `armor.maint.env` | 关闭 | `1` 表示允许维护助手接收文件 |
| `ARMOR_MAINT_BUNDLE_MAX_MB` | `armor.maint.env` | 300 | 最大文件大小（1 至 2048） |
| `ARMOR_MAINT_BUNDLE_WAIT_S` | `armor.maint.env` | 60 | 服务恢复正常的最长等待时间（秒） |
| `ARMOR_MAINT_BUNDLE_SETTLE_S` | `armor.maint.env` | 20 | 服务需持续正常多久才算更新成功（秒） |
| `ARMOR_MAINT_BUNDLE_UPLOAD` | `armor.maint.env` | `/opt/armor/data/update-bundle/upload.armorbundle` | 服务器放置文件的位置；仅当服务器数据目录在别处时修改 |
| `ARMOR_UPDATE_BUNDLE` | `armor.env` | 关闭 | Studio 选项的初始值 |
| `ARMOR_UPDATE_BUNDLE_MAX_MB` | `armor.env` | 300 | 服务器接收的最大文件；两个限制中较小者生效 |

维护助手每次使用时都会重新读取设置。

## Android 应用

同一个文件可以带上手机应用和手表应用的已签名 APK，可单独携带，也可与程序一起。每个 APK 旁边需要它的 `.sha256`；是哪个应用以及版本号都从文件本身读取。

```
py -3 scripts/update_bundle.py make --name apps --apk ../ARMOR-ANDROID-CONTROL/dist/release-X.Y.Z/ARMOR-ANDROID-CONTROL-release.apk --apk ../ARMOR-WATCH/dist/release-X.Y.Z/ARMOR-WATCH-release.apk
```

设备只有在其他一切顺利时才把它们放到 `/opt/armor/app-releases`，并且从不用旧版本替换应用。开启 **安全 > 从本机更新应用**（或设置 `ARMOR_APP_UPDATES=1`）后，服务器向局域网内的应用提供它们；管理员也可以在 **设置 > 更新 > Android 应用** 中只上传一个 APK。手机只安装与现有应用使用同一证书签名、版本代码更高的 APK，并且只在使用者按下按钮时安装。手表的应用通过手机传送。iPhone 和 Apple Watch 的应用无法这样安装：系统不允许。

包含应用的文件需要认识它们的维护助手：请先更新助手（在不含应用的文件中使用 `--component devops`，或运行安装脚本）。旧版助手会拒绝该文件。

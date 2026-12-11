# Atualizar a máquina a partir de um ficheiro assinado, sem o GitHub

Um administrador carrega um ficheiro no Studio e a máquina passa os seus programas do A.R.M.O.R. (`server`, `studio`, `network`, `ai`, `voice`, `devops`) para as versões que ele contém. A via das versões do GitHub mantém-se igual. Esta está **desligada** até ser ligada em dois sítios.

## O que faz

1. **Suba a versão** de cada programa que alterou. Um programa cuja versão no ficheiro seja a já instalada fica como está.
2. **Compile** o servidor e o Studio (`npm run build` em cada um). Os restantes programas não se compilam.
3. **Crie o ficheiro** no seu computador, a partir de `ARMOR-DEVOPS`:

   ```
   py -3 scripts/update_bundle.py make --name primavera --component server --component studio --component devops
   ```

   Escreve `dist/bundle-primavera/armor-bundle-primavera.tar` e o respetivo `.sha256`. Assina com `node ~/.armor/sign.mjs` e a chave das versões; `--key FICHEIRO` indica outro ficheiro de chave, que tem de ser a parte privada da chave em que a máquina confia. `py -3 scripts/update_bundle.py verify FICHEIRO` verifica um ficheiro sem instalar nada.
4. No Studio: **Configuração > Atualizações > Atualizar a partir de um ficheiro**. Escolha o ficheiro, prima **Carregar e verificar**, leia as versões e as alterações e prima **Instalar**.

## O que a máquina faz

* Antes de descomprimir seja o que for: o limite de tamanho, o espaço livre, apenas ficheiros normais com nomes conhecidos, a assinatura da lista (`armor-bundle/1|<sha256 de bundle.json>`), o tamanho e o SHA-256 de cada ficheiro, a assinatura de cada pacote (o `.sig2` das versões) e nenhuma ligação nem nome que saia da sua pasta dentro de um pacote. Um ficheiro que falhe é apagado e nada muda. `ARMOR_MAINT_ALLOW_UNSIGNED` não conta aqui.
* Nada é instalado até premir Instalar. Uma versão mais antiga é permitida, com aviso e pedindo outra vez a palavra-passe do administrador. Se o assistente tiver autenticador, também se pede o código.
* Uma instalação de cada vez. Um programa que não esteja instalado na máquina é ignorado.
* Todos os serviços instalados que estavam saudáveis antes têm de o estar depois. Se algum não estiver, **todos** os programas do ficheiro voltam ao que existia, e o Studio diz isso. Uma instalação interrompida por falta de energia é desfeita quando o assistente volta a arrancar. Os scripts novos (`devops`) reiniciam o próprio assistente: uma cópia efémera do código antigo vigia esse reinício e repõe tudo se o assistente novo não se mantiver a funcionar.
* Cada carregamento e instalação fica no registo de auditoria do servidor e no histórico do assistente.

Se as dependências do servidor mudaram, a instalação executa `npm ci`, que precisa de internet (o registo do npm, não o GitHub). Sem ela a instalação falha e tudo volta atrás.

## Ligar (na máquina, como root)

O assistente da máquina tem de ser um que já tenha isto: execute uma vez o instalador (`install_cm5.sh --with-maintenance`, ou `deploy_cm5.sh`) com esta versão dos scripts. Não é preciso nenhuma unidade nem permissão nova: o trabalho é feito pelo assistente de manutenção, que já corre como root.

Em `/opt/armor/etc/armor.maint.env`:

```
ARMOR_MAINT_BUNDLE=1
```

Depois `sudo systemctl restart armor-maintenance`, e no Studio ative **Segurança > Atualizar a partir de um ficheiro** (ou coloque `ARMOR_UPDATE_BUNDLE=1` em `/opt/armor/etc/armor.env`).

## Definições

| Definição | Ficheiro | Por defeito | Significado |
|---|---|---|---|
| `ARMOR_MAINT_BUNDLE` | `armor.maint.env` | desligado | `1` permite ao assistente aceitar um ficheiro |
| `ARMOR_MAINT_BUNDLE_MAX_MB` | `armor.maint.env` | 300 | o maior ficheiro (1 a 2048) |
| `ARMOR_MAINT_BUNDLE_WAIT_S` | `armor.maint.env` | 60 | quanto um serviço pode demorar a ficar saudável outra vez |
| `ARMOR_MAINT_BUNDLE_SETTLE_S` | `armor.maint.env` | 20 | quanto tem de se manter saudável para a atualização contar |
| `ARMOR_MAINT_BUNDLE_UPLOAD` | `armor.maint.env` | `/opt/armor/data/update-bundle/upload.armorbundle` | onde o servidor deixa o ficheiro; altere só se a pasta de dados do servidor estiver noutro sítio |
| `ARMOR_UPDATE_BUNDLE` | `armor.env` | desligado | ponto de partida da opção do Studio |
| `ARMOR_UPDATE_BUNDLE_MAX_MB` | `armor.env` | 300 | o maior ficheiro que o servidor recebe; conta o menor dos dois limites |

O assistente lê as suas definições sempre que as usa.

## As aplicações Android

O mesmo ficheiro pode trazer o APK assinado da aplicação do telemóvel e da do relógio, sozinhos ou juntamente com programas. Cada APK precisa do seu `.sha256` ao lado; qual é a aplicação e a sua versão são lidos do próprio ficheiro.

```
py -3 scripts/update_bundle.py make --name apps --apk ../ARMOR-ANDROID-CONTROL/dist/release-X.Y.Z/ARMOR-ANDROID-CONTROL-release.apk --apk ../ARMOR-WATCH/dist/release-X.Y.Z/ARMOR-WATCH-release.apk
```

A máquina deixa-os em `/opt/armor/app-releases`, apenas quando tudo o resto correu bem, e nunca substitui uma aplicação por uma mais antiga. O servidor oferece-as às aplicações da rede local quando **Segurança > Atualizações de aplicações a partir desta máquina** está ligado (ou `ARMOR_APP_UPDATES=1`); um administrador também pode carregar um único APK em **Configuração > Atualizações > Aplicações Android**. Um telemóvel só instala um APK assinado com o mesmo certificado da aplicação que tem, com um código de versão superior, e quando a pessoa carrega no botão. O relógio recebe a sua aplicação através do telemóvel. As aplicações para iPhone e Apple Watch não podem ser instaladas assim: o sistema não o permite.

Um ficheiro com aplicações precisa de um assistente de manutenção que as conheça: atualize primeiro o assistente (`--component devops` num ficheiro sem aplicações, ou o instalador). Um assistente mais antigo recusa o ficheiro.

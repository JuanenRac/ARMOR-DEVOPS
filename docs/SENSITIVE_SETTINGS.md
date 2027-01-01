# Who may change the sensitive settings of the maintenance helper

The maintenance helper (`scripts/armor_maintenance_agent.py`) listens on a Unix socket that the group `armor` can open and wants a token. Every service of that group can read the token, so for what changes the machine two more checks can be switched on. Both are **off until the administrator writes them** in `armor.maint.env`, so an update never locks anybody out.

The calls they protect: `POST /v1/console/run`, `POST /v1/system/reboot`, `POST /v1/system/upgrade`, `POST /v1/system/auto-updates`, `POST /v1/staging`, `POST /v1/remote/wireguard/setup`, `POST /v1/remote/ddns/setup`, `POST /v1/updater/apply` and `POST /v1/bundle/install` (an update from a signed file). Reading and the updates of the programs are not affected.

| Setting | What it does |
|---|---|
| `ARMOR_MAINT_PEER_UIDS=998,0` | The kernel tells the helper the user number of the process on the other end of the socket (`SO_PEERCRED`); a user that is not in the list gets `403 peer_not_allowed`. Empty: not checked. |
| `ARMOR_MAINT_SENSITIVE_EXTENDED` (default `0`) | With `1` the two checks above also guard the WireGuard peers (adding one, reading its configuration, which holds its private key, removing it), the forced refresh of the DDNS name, removing the DDNS name, the rollback of a program and an update that asks for `force`. Off by default so that an update of the helper locks nobody out. |
| `ARMOR_MAINT_TOTP_FILE` (default `<prefix>/etc/maint.totp`) | When the file exists, a sensitive call must bring a current six-digit code in the header `X-Armor-Maint-Totp` (`401 totp_required`, `401 totp_invalid`). A code is good once. |
| `ARMOR_MAINT_TOTP_LOCKOUT` (default `1`; `0` turns it off), `ARMOR_MAINT_TOTP_FAILURES` (default `5`), `ARMOR_MAINT_TOTP_LOCK_S` (default `30`), `ARMOR_MAINT_TOTP_LOCK_MAX_S` (default `3600`) | After that many wrong codes in a row the helper (and the admin agent, which shares the file and these settings) answers `429 totp_locked` without looking at any code for `LOCK_S` seconds; every further wrong code doubles the wait up to `LOCK_MAX_S`, and a right code clears the count. A call with no code does not count. Without the lock a process of the group `armor` that holds the token could try thousands of codes a second. |

Make the secret of the authenticator with `armor_maintenance_agent.py --totp-enroll` (as root): it writes the file with mode 0600 and shows the secret once, to be added to an authenticator app (SHA-1, six digits, 30 seconds). Delete the file to turn the code off again.

The tests are in `scripts/test_maintenance_guard.py`.

## Updating a program through the updater engine

Off until `ARMOR_MAINT_UPDATER=1` is written in `armor.maint.env`. `POST /v1/updater/preview` with `{"project": "ARMOR-SERVER"}` runs `armor-updater status --json` (read-only) and, when the program is outdated, answers with a `plan_id` that is good once and for five minutes. `POST /v1/updater/apply` with the project and that `plan_id` is a sensitive call (the user and code checks above) and starts `armor-updater update <project> --json` without a shell; the helper forces `ARMOR_UPDATER_REQUIRE_SIGNED=1`, so an unsigned revision is never built, and refuses the preview when the engine does not report the policy `require`. Only the programs of `COMPONENTS` are accepted, one apply every `ARMOR_MAINT_UPDATER_MIN_INTERVAL_S` seconds (300 by default; `ARMOR_UPDATER_BIN` and `ARMOR_UPDATER_WORKSPACE` say where the engine and its workspace are). The tests are in `scripts/test_maintenance_updater.py`.

## Secrets of the .env files never leave the admin agent

The admin agent (`scripts/armor_admin_agent.py`) answers a read of `server.env`, `mqtt.env` or `network.env` with the value of every secret key replaced by `********` and the login or token of an address (`mqtt://user:secret@host`, `?token=...`) removed, and marks the answer `masked: true`. A file saved with `********` where a secret was gets the value it had from the file on disk; a mask for a key that is no longer in the file is refused (`masked_value_without_original:<KEY>`). The server and the console therefore never hold the originals. The rules and their vectors are `env_masking.json` of the shared repository (this repository keeps a copy in `scripts/env_masking.json`, and `scripts/test_admin_agent.py` compares it and runs every vector).

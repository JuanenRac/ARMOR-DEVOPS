# Changelog

All notable changes to this project are documented here.

## [Unreleased]

### Fixed

- The network watcher can look for a second DHCP server: while that option is on in its `config.json`, the installer gives the service the one capability the DHCP client port asks for.
- The maintenance and administration helpers read what a caller sends before they answer a refusal, so the caller gets the answer instead of a broken connection.

### Changed

- The figures of the READMEs are brought up to date with the code, in the eight languages.

## [0.8.0.8] - Bridges limited to their devices, safer updates and backups and hidden passwords

### Added

- **The certificate of the broker renews itself.** `armor_mqtt_tls.sh renew`, and a daily timer that `setup` adds from the installed copy (`--no-auto-renew` leaves it out).
- `armor_doctor.py` warns about a certificate that ends within 30 days and fails on one that has ended, and on a daily backup that did not finish or is older than two days.
- **The daily backup can carry the settings** (`--backup-settings on`, off unless given): secrets, broker accounts and certificate authorities, made as root into `backups-settings/`. `backup_data.sh --etc-dir` and `restore_data.sh --etc-to`.
- `--backup-keep N` (14 unless given) and `--backup-copy-to DIR` for the daily backup. An installation that already has one keeps 14 archives from its next install on.
- `mqtt_identity.sh bridge-scope NAME DEVICE...|all` narrows a bridge to its own devices.
- **A new bridge is limited to a declared list** (`mqtt_identity.sh add bridge NAME DEVICE...`); with no device it reaches only `armor/device/NAME/#`, also when it is added from the console. Every device of the house is given only on purpose (`bridge-scope NAME all`). Bridges that already exist keep their access.
- With `ARMOR_MAINT_SENSITIVE_EXTENDED=1`, removing the dynamic DNS name asks for the same checks as the other sensitive calls, and the guide of those calls now names the update from a signed file. The console of this version of the family must send the code; an older one cannot remove the name with that setting on.
- The administration helper lists the daily backup among the services and says whether the broker keeps its accounts in the dynamic-security plugin.
- The guide [Backups, restoring and going back](docs/RECOVERY.md) in eight languages.
- The systemd bench installs every optional service, runs the backup and flips the switch of the host firewall.

### Fixed

- Passwords in commented or `export`ed settings, around spaces before `=`, or in several logins of one address are now hidden too, and come back intact when the text is saved.
- Hiding those secrets reads a line once, however long its runs of spaces or addresses are; what is hidden is the same as before.
- **An update or a second install copies the settings and the data aside first** (`backups-update/`, the 3 newest, root only; `ARMOR_MAINT_PRE_UPDATE_BACKUP=0` turns it off). Going back to the old program did not bring the data back and there was no copy.
- **A second install that fails puts back** the voice, observation and network programs, the helper scripts and the units, not only `current`.
- **Going back no longer trusts an empty copy**, and an archive that is refused leaves none behind: "go back" could delete the program that was installed.
- **"Go back" for Studio no longer takes the server back with it**, nor the other way round.
- A service that takes too long to restart is treated as not well, and the previous program is put back instead of the job ending half way.
- A restart of the machine while the new helper was being watched left the update open for ever.
- The dependencies of an updated server are installed as the service account and without running the scripts of the packages.
- An update from Studio carries `restore_data.sh`, `armor_lan_cert.py`, `armor_doctor.py`, `armor_dynsec.py` and `firewall_core.sh`, and `deploy_cm5.sh` sends what the installer reads and passes its options on.
- The switch of the host firewall in Studio works on an installed machine: the script is there and the unit of the helper may load the rules and write them (run the installer again to get it).
- The account of a screen node can be made and removed from Studio, and `mqtt_identity.sh remove` takes it.
- A broker kept in the dynamic-security plugin is no longer edited through the files it does not read: the helper answers `broker_uses_dynsec`.
- The backup no longer fails because a file changed while it was read, and a failed one leaves no half archive.
- A restore unpacks the whole archive before it moves the data, and is refused while the server runs.
- The Docker installation passes the server the settings it reads (time zone, notifications, panel, evidence key and others).

### Changed

- The test counts and figures of the README match what runs now.

## [0.8.0.7] - Safer backup, restore and rollback scripts

### Fixed

- `scripts/test_compose.sh` runs in a Compose project of its own. It used the name of the real installation, so on a machine with ARMOR installed with Docker it recreated its containers and its cleanup deleted its volumes.
- **The daily backup works next to the network watcher.** Its folder belongs to another user, `tar` failed on it and no archive was verified. The backup service now joins that group, and anything it still cannot read is left out, named in the log and counted (`skipped=N`).
- **A backup with thousands of files can be restored again:** the restore ended without a message when the listing was long.
- **"Go back" never picks a release that failed:** a release folder that did not come up is removed (or marked by the installer), and if the one gone back to does not answer, the release that was running is put back.
- **Sample data:** the tests and examples use invented names and addresses.
- **Tried on the bench:** the broker over TLS, the upgrade rollback, the host firewall and the LAN certificate; the README, the manifest and the pages say so.
- **What has been proven on real hardware:** the manifest says bench evidence: it works on the CM5 test bench.
- The test count in the READMEs matches the tests that run now.

## [0.8.0.6] - Persistent speech programs, safer update files, shared workflow up to date and many new tests

- Dependabot proposes dependency updates once a week, grouped.

### Fixed

- **A version, or the name of a package or an app, written with the digits of other scripts was taken as numbers:** the version of an update file, the names of its packages and apps, the name of a package to sign or to pack from a build and the version of a repository now take only the digits 0 to 9, and the helper of the machine reads only those as the parts of a version.

### Changed

- The READMEs, the repository structure figures and the Project status state the current number of tests (786).
- New tests of the limits of a version and of the names of the packages and apps of an update file (`scripts/test_ascii_versions.py`): three or four numbers of up to six digits, the six programs and the two apps, and a name that is not exactly one of them.

- New tests of limits and faults (`scripts/test_limits_and_faults.py`): giving the files the services read to a group (no group asks nothing of the system; an unknown or refused group is one clear error that does not repeat the text of the system) and the reader of the events socket of the bench (a close frame, text that is not JSON or not an object, a message in two pieces, a closed or broken connection, silence up to the deadline and no longer).

- The name and e-mail of the author are now in the file headers and at the start of the README.
- **The shared workflow is brought up to the current template:** a failed clone of the sibling repositories is tried again, up to three attempts with a short wait.

- **The speech programs can stay running, and the hearing one follows a closed grammar:** `stt.py --serve` and `tts.py --serve` load their model once, say they are ready and then answer one request after another over their standard input and output (four bytes of length and the data in; a status byte, the length and the result out). The voice gateway uses that form only when its resident engines are switched on; without the option each program does one turn and ends, as before. `stt.py` now gives Vosk the list of `ARMOR_VOICE_ENGINE_GRAMMAR` when the gateway sets it (its closed grammar, off by default) and drops the `[unk]` it writes for other words; a value that is not a list of phrases is refused, never replaced by free recognition. Tested with stand-ins for Vosk and Piper; not tried with the real models or on the CM5. An installation gets the new programs by running `install_voice_engines.sh --apply` again.

- The generated README files (eight languages) are regenerated from the current sources, so the figures they state (test counts and the like) match the repository again.

## [0.8.0.5] - More reliable speech programs and installer, safer update uploads and many new tests

- The installer of the speech programs and the settings it writes for the voice gateway are now consistent with each other, and the speech programs, the workflows and the scripts in folders are covered by new tests and checks.
- An upload that is a folder is refused with a name instead of a crash, and the test of the systemd bench asks for the data folder mode the installer really gives.
- The update from one file has many more tests.

- **The installer of the speech programs answers an option without its value with the usage:** `install_voice_engines.sh --languages` or `--prefix` as the last word used to end without a message (or with an unbound-variable error); both now print the usage and exit with 2.
- **The example lines of the speech programs in the settings of the voice gateway are the ones the installer writes:** `install_cm5.sh --with-voice` left commented examples that named `stt.sh` and `tts.sh`, which do not exist; they now show the Python of the installed environment with `stt.py` and `tts.py` and point to `install_voice_engines.sh`.
- New tests of the speech programs of the voice gateway (`scripts/test_voice_engines.py`): what the installer says it would do for every list of languages and what it refuses, the table of models (a digest and a secure address for each, a model for hearing in every language and one for speaking in all but Japanese, packages pinned), speech to text with a stand-in for Vosk (stretches joined, empty ones dropped, stereo and 8-bit audio refused, missing model, accents) and text to speech with a stand-in for Piper (resampling to 16 kHz, blank text, missing voice, both package names, text that is not UTF-8).
- The consistency test also checks the scripts that live in a folder under `scripts/` (the speech programs): shebang, stop at the first error, line endings, executable bit, syntax of bash, no download piped into a shell, and that the installer finds the programs it copies.
- The consistency test of the workflows checks that no `run:` step holds an expression of the workflow (the values go through `env`, so a branch name or a title cannot become a command) and that every job that runs steps has a time limit.
- **An upload that is a folder is refused with a name, not with a crash:** when the place where the server leaves the update file holds a folder, the helper now answers `bundle_bad_format` instead of failing with an unhandled error.
- The test of the real systemd bench asks for the data folder to be `armor 751`, the mode the installer gives it so that the services with users of their own can pass through to their own folder inside it.
- New tests of the update from one file: every way the list of a bundle can be wrong, the headers, the packages and the opening of the file, how a bundle is made and refused, how the apps are read from their APK and what the helper tells about them, so that the coverage is above its floor again.

## [0.8.0.4] - Speech programs for the voice gateway in eight languages and no timers in the workflows

- The list of the apps of an update file reads the version of the app held on the machine only when there is a record of it, so the type check of the scripts passes again.
- **The speech programs can be installed in eight languages:** `install_voice_engines.sh --languages es,en,de,fr,it,pt,ja,zh` (default Spanish and English, English always) installs the chosen Vosk and Piper models, each checked against its SHA-256. There is no Japanese speaking voice: Japanese is heard and answered in text. Not tried on the machine of the gateway.
- **Speech programs for the voice gateway:** `scripts/voice_engines` installs Vosk (speech to text) and Piper (text to speech) in Spanish and English on the machine of the gateway, checks every model against its SHA-256 and writes the two settings the gateway reads. It only says what it would do unless `--apply` is given. Tried on a PC with a sentence spoken by one program and heard by the other; not yet installed on a CM5 or tried with a microphone.
- **No workflow runs on a timer any more:** the scheduled triggers (and the notice sent to the central dashboard, where there was one) are removed, so GitHub Actions only works on the software of this repository when it changes or when a person starts it.

## [0.8.0.3] - Service mode of battery groups in the broker, safer helper tokens and Android apps in the update file

- **The broker knows the service mode of a battery group:** a solar node may write `armor/solar/NODE/service/result` and `.../service/session` (the copy of the table of roles is the current one), and the new `mqtt_identity.sh battery-service NODE on|off` (off in every install, like the line for writing to batteries) lets the server publish `armor/solar/NODE/service/command` and the node read it. Without it the server's orders of the mode do not reach the node. Not tried on the CM5.
- **The tokens of the administration helper and of the maintenance helper are readable by root only:** `armor.admin.env` and `armor.maint.env` are `root:root` with mode 0600 (a new file is made with that mode, an existing one is changed on the next upgrade); systemd reads them when it starts the units, so the group of the services no longer can. Not tried on the CM5.
- **The first upgrade that gives the services users of their own keeps a copy before it changes anything:** the settings and the data go to `backups/before-own-users-<time>.tar.gz` (root only; nothing for a first install; the upgrade stops if the copy cannot be made). Not tried on the CM5.
- **Broker lines for the settings of a battery port:** a solar node may write `armor/solar/NODE/settings/result`; the new `mqtt_identity.sh port-settings NODE on|off` (off in every install) lets the server publish `armor/solar/NODE/settings/command` and the node read it, and adds the answer line to a node made before.
- **The update file can bring the Android apps:** `update_bundle.py make --apk` puts the signed APK of the phone app and of the watch app into the signed file, alone or with programs; the maintenance helper checks them like everything else, says what they would change and, only when everything went well, leaves them in `<prefix>/app-releases`, where the server offers them to the apps on the local network. An app never goes back to an older version. A file with apps needs the helper of this version; a file without them is made as before.
- The test of the default ports of the firewall reads each port on its own, so the new ports between them do not break it.

## [0.8.0.2] - Update of the machine from one signed file and separate users for the services

- `deploy_cm5.sh` accepts `--shared-user` and passes it to the installer.
- The CI fetches the sibling repositories from the server and the owner it runs on, so it also works on a copy of the ecosystem hosted somewhere else.
- **The voice, observation and network services have users of their own:** they can no longer read the server's secrets or data, or order anything to the administration helper that runs as root. `--shared-user` gives the earlier behaviour.
- **The alarm goes first:** the server and the broker no longer run at the low priority; only the voice, observation and network services do (`--low-priority` puts everything behind).
- **The firewall also closes the encrypted door of the broker** (port 8883, field network only) and covers the port the node panels are served from (18082, clients' network).
- The README is made again from its shared source.
- **The machine can be updated from one signed file, without GitHub:** `scripts/update_bundle.py` makes and signs the file on the computer of the maintainer with the key of the releases, and the maintenance helper (`scripts/armor_update_bundle.py`) takes it from the server. Before anything is unpacked it checks the size, the free space, the signature of the list, the size and hash of every file, the signature of every package and that nothing leaves its folder; it says which program goes from which version to which and installs nothing until asked. If anything fails, or a service that was well is not well afterwards, every program of the file goes back, also after a cut by a power loss or when the new helper itself does not stay up. An older version needs to be confirmed. Off unless `armor.maint.env` says `ARMOR_MAINT_BUNDLE=1`; the way through GitHub is unchanged. See `docs/UPDATE_FROM_A_FILE.md`.
- Two releases of the server or Studio made within the same second no longer collide: the second folder gets a number.
- **The broker lets the server ask a solar node for the history a battery keeps itself:** the rules of the server get `topic write armor/solar/+/history/command`, and a solar node made from now on reads that request and writes its answer (the table of roles is the one of the shared repository). The rules already written on a machine change when the installer is run again.

## [0.8.0.1] - Optional HTTPS in the installer, helper fixes and tests

- A system upgrade could end as done with its last step still shown as running: the progress lines of apt are now read to the end before the steps are closed.
- The installer can switch on a second HTTPS listener for the server and for Studio (`--https`, off by default; ports 18443 and 18444). The HTTP ports are not changed.
- The administration helper keeps the local authority in a folder it can write (it could not see any home folder), the services get a readable copy of the certificate of the address, and the deployment script now sends the certificate tool.
- **Studio shows the processor and the network of the machine again:** the unit of the server hid `/proc/stat`, `meminfo`, `cpuinfo`, `net/dev` and `mounts` (`ProcSubset=pid`), so the machine monitor answered no cores, no load, no network cards, no disks and a wrong memory figure. The server unit now states `ProcSubset=all`; other users' processes stay invisible (`ProtectProc=invisible`).
- **The tool of the local certificate authority is installed with the other helpers:** `armor_lan_cert.py` was never copied next to the administration helper, so Studio always answered that the authority tool is not installed.
- **A one-time code written with digits of another alphabet is refused instead of raising:** the helpers of the machine checked the code with `isdigit()`, which accepts digits such as the full-width or Arabic-Indic ones, and the comparison then raised an error that ended as an internal error; the code, the update interval and the list of allowed users now accept only ASCII digits.
- **Tests for the administration helpers and the converters:** every way a password file or an ACL file can be wrong for the broker converter and the check that the converted file allows exactly what the ACL allowed; the settings of the local certificate authority, the addresses and names it refuses and what each command says without an authority; the administration helper's limits, locks, relays, certificate orders and start-up checks; and the maintenance helper's odd settings, answers of GitHub, downloads over the limit, checksums, links and pruning.
- **Tests for the installation doctor when what it reads is missing, too big or odd:** a table of ports that cannot be read, an env file over the limit, comments and quotes in an env file, a broker configuration with no listener or on another port, a disk that cannot be measured or is nearly full, an access list that cannot be compared, and the call to the server. No behaviour changes.

## [0.8.0.0] - Private administration files, sensitive console address list, signature check cases

- **The list of addresses the console is opened from (`reach.txt`) is a sensitive file of the administration helper:** with `ARMOR_ADMIN_SENSITIVE=second_token` it is only written with the second secret, and with `read_only` never from a request, like the `.env` files and the broker rules. Behaviour change for installations that already use `second_token`: saving this file from Studio now asks for the second secret too. With the default (`open`) nothing changes.
- **The trial run of a new server before an update writes its log through a handle made first:** the folder of the trial is opened to the account of the server, and the log is now created exclusively and held open before that, then read back through the same handle, so a link put there by another account is not followed by the maintenance service.
- **The administration helper keeps its file copies private from the first byte and answers an unknown file with 404:** the copy of a file with secrets was made with the default mode of the machine and restricted a moment later; a save of a file that does not exist answered 500; a stamp of the last read that is not a number now counts as a change instead of skipping the check.
- **Fixed cases for the signature check of the maintenance service:** `scripts/fixtures/ed25519_vectors.json` holds the three vectors of RFC 8032 and the changes of them a verifier must refuse (a scalar that is not canonical, points that are not canonical, not on the curve or of small order, wrong lengths, one bit changed), and `scripts/test_ed25519_vectors.py` walks them. The verifier gives every case its answer; no code of the service changed.
- **The shared tools read the output of processes as UTF-8:** `tools/status_lights.py`, `tools/sync_manifests.py` and `tools/universal_readme_check.py` are the current copies; on Windows a character outside the code page no longer breaks a check.

## [0.7.9] - Cut downloads and damaged files handled by the helpers

- **Downloads and answers cut in the middle are named for what they are:** a package that arrives short is a failed download instead of a checksum mismatch, a cut answer of GitHub or of the server is unreachable, and the armed state stays unknown (handled as armed).
- **Damaged files no longer stop the helpers:** a cut history of operations starts again and is written whole, and a configuration file in another encoding is refused by name, never rewritten, without hiding the other files of the list.
- **The shared project tool is the current one:** the copy follows the shared repository, which now knows the new solar panel node.
- **The shared CI workflow pins the current setup-java action:** the line follows the template of the shared repository.
- **The copy of the shared validator is current:** `tools/armor_ci_validate.py` now also checks with `node --check` that the scripts served to a browser parse, in a repository that has them under `panel/` or `public/`.

## [0.7.8] - Generated file tree, evidence ceiling lights, sixteen voice commands and simulator evidence

- **The structure generator can write a figure read from the code:** `tools/make_structure.py` resolves `{{fact:NAME|LAST}}` in the descriptions of `docs/structure.json` where the documentation tools are next to the repository, and writes LAST (the figure it had when last written) everywhere else, so a repository still builds on its own.
- **The Security and Updates lights of the Project status table follow the evidence ceiling:** they cannot be above what the Hardware row may show for the evidence of the manifest, and Security is never green; the rows that were higher are now orange in the eight READMEs, and `tools/status_lights.py` is the new shared copy.
- **The file tree of the README is drawn from the structure source:** the text tree in the eight READMEs is generated from `docs/structure.json`, the file that also draws the picture, so the two cannot disagree.
- The installer help, its summary, the voice gateway unit and the maintenance agent say sixteen commands (eleven that ask and five that act), as the voice gateway has them.
- **The Architecture picture rounds its coordinates to two decimals:** the legend positions no longer carry floating-point noise such as 399.9999999999999, so `make_architecture.py --check` gives the same answer on every machine; the shared tool is the one of ARMOR-COMMON.
- **The shared tools of the manifest and the status lights gain an opt-in strict check of the evidence:** `sync_manifests.py` and `status_lights.py` take `--strict-evidence` (off by default; `ARMOR_STRICT_EVIDENCE=1` switches it on for `armor_ci_validate.py`).
- **The manifest says simulator evidence until the record of a test on real hardware is kept:** it said bench with no record, so the Hardware light goes down to orange in the eight READMEs (a person raises them again with the record).

## [0.7.7] - Hardened admin and maintenance agents, whole-topology and repository tests, executable scripts

- **The sensitive calls of the maintenance helper can include the keys of remote access:** with `ARMOR_MAINT_SENSITIVE_EXTENDED=1` the check of the user and the code of the authenticator also guards adding a WireGuard peer, reading its configuration (which holds its private key), removing it, the forced refresh of the DDNS name, the rollback of a program and an update that asks for `force`. Off by default, so nothing changes until the administrator writes it. See `docs/SENSITIVE_SETTINGS.md`.

- **The update of a program through the engine installs the version that was approved, and `force` never goes back:** the preview hands out a plan with the version it saw, but the engine installs the newest signed release at the moment it runs, up to five minutes later. The target is now read again just before the update (`plan_stale` if it changed, nothing installed) and the version in place is read after it (`version_mismatch` if it is not the approved one). In `POST /v1/updates`, `force` reinstalls the same version to repair it but refuses an older release (`downgrade_refused`), which a signed release that moved back to an old firmware would otherwise have installed.

- **The environment check warns about `ARMOR_TRUST_PROXY` set to a number or `true` for remote access:** behind the `tls` profile (Caddy, then the nginx of Studio) the server would take the address of the proxy as the client, so every client from the Internet would look like the house; the check says to use `uniquelocal`, the value of the compose files.
- **The code of the authenticator that guards the sensitive calls of the agents has a lock for wrong codes:** the maintenance agent and the admin agent accepted any number of wrong codes (and three codes are valid at any moment), so a process of the group that holds the token could try them all. After `ARMOR_MAINT_TOTP_FAILURES` wrong codes in a row (5) the agents answer `429 totp_locked` and do not look at a code for `ARMOR_MAINT_TOTP_LOCK_S` seconds (30), doubling with every further wrong code up to `ARMOR_MAINT_TOTP_LOCK_MAX_S` (3600); `ARMOR_MAINT_TOTP_LOCKOUT=0` turns it off. See `docs/SENSITIVE_SETTINGS.md`.
- **The token of GitHub goes only to the API of GitHub:** the maintenance agent put it on every request, including the checksum and signature files of a release (served from another host after a redirect) and the health check of the local server. It now sends it only to `api.github.com` and drops it when a redirect leaves that host. The HTTPS pairing guide gives `ARMOR_TRUST_PROXY=uniquelocal`, the value the compose file and `.env.example` use, instead of `1`, which made every client of the Internet look local behind two proxies.

- **The broker configuration can be locked like the rules, behind a switch:** with `ARMOR_ADMIN_SENSITIVE_CONF=1` the admin agent treats `mosquitto.conf` as a sensitive file (the second secret and the administrator's code are asked for, as for the rules) and takes only a closed list of directives: no anonymous access, no plugin or include, and the files of the accounts and of the rules stay the ones the installation has. Off by default, so nothing deployed changes; the agent says so when it starts.
- **The signature check of the maintenance service refuses points of small order, and its negative cases are a fixed test:** a public key or a nonce point of small order (the neutral element and the seven others) made the Ed25519 equation hold for any message, so such a key written as the next key would have accepted any package; both are now refused. Fixed vectors cover a scalar that is not canonical, a `y` that is not below the field prime, a point off the curve, a sign with no `x`, wrong lengths and empty signatures.
- **Static tests of the whole service topology (`scripts/test_topology.py`, 78 tests):** every service of `docker-compose.yml` and of the TLS overlay is checked without Docker: the services that start by default and the profile of each optional one, the hardened block (read-only, every capability dropped, no new privileges), the few capabilities added and why, no privileged mode, host namespace or Docker socket, pinned images with a digest, memory, CPU and process limits that `.env.example` repeats, the two networks (the core one internal), every published port bound to a variable that defaults to the loopback and matching the table of ports, dependencies without cycles, volumes and secrets declared and used once, every variable the file reads documented in `.env.example`, the checks of the services, and the well-formedness of the broker, ACL example and Caddy files.
- **Consistency tests of the repository (`scripts/test_repo_consistency.py`, 52 tests):** the shell scripts have a shebang, stop at the first error, parse with `bash -n`, are stored with the executable bit and hold no download piped into a shell or private key; the data files parse; the eight READMEs carry the manifest version, the same sections, the same family list (checked against the registry of ARMOR-COMMON) and the same status lights; the guides exist in eight languages with the same headings and commands; every workflow pins its actions to a commit and keeps least privilege.
- **More tests of the maintenance helper (`scripts/test_maintenance_gaps.py`, 56 tests):** the routes of its socket one by one (token, unknown routes, bodies that are not valid, busy refusals, the staging switch, the history, the remote-access and DDNS helpers with stand-in scripts, the updater when off), the one-time codes against the vectors of RFC 6238 including replay, and the allowed users.
- **Eight scripts are stored as executable:** `build.sh`, `run.sh`, `build-test.sh`, `armor_tls_check.sh`, `service_bench.sh`, `systemd_bench.sh`, `test_install_rollback.sh` and `test_tls_check.sh` were recorded as plain files, which fails with "Permission denied" in a clean checkout when they are run directly; a test now fails for any script that is not.
- **The floor of the test coverage rises to what the run measures:** 91.7 % of the lines (it was 90.4) and 88.4 % of the branches (it was 85.4), against 91.9 % and 88.6 % measured; the README now states the number of Python tests.

## [0.7.6] - Public access guide, local LAN authority orders, solar summary access and workflow time limits

- **A node may publish its own `armor/solar/<name>/system` summary (and nobody else's):** the table of the access lines (`node_roles.json`, copied from ARMOR-COMMON) gives the line to the solar and the field kinds, `mqtt_identity.sh` is regenerated from it, the example ACL shows it and a test of the enforcement checks that the server cannot write it and that another node's topic stays closed.
- **The floor of the test coverage rises to what the run measures:** 90.4 % of the lines (it was 89.5) and 85.4 % of the branches (it was 85.0), against 90.42 % and 85.50 % measured.
- **A reusable workflow to skip expensive jobs on changes that cannot affect them:** `changed-paths.yml` takes globs (and an optional pull request label that forces the answer) and tells a caller, with `matched` and `reason`, whether a change touches them; it reads two commits with a sparse checkout, asks for `contents: read` only, and answers `true` whenever it cannot find what the change is compared with. `test-changed-paths.yml` tries its rules on throw-away repositories (a pull request that touches the paths and one that does not, the label, a push, a manual run, the patterns) and makes one real call. No workflow of the family calls it yet.
- **The workflows have a time limit and a concurrency group:** the CI baseline, the coverage floor and the dashboard notice gained `timeout-minutes`, and every workflow that lacked one gained a `concurrency` group (a newer run cancels an older one of the same branch except on `main`; scheduled runs and the dashboard notice are never cancelled).
- **Studio can order the local authority of the LAN through the admin agent:** `GET /v1/lan-ca` (days left of the authority and of the certificate, and which are within `renew_days` of their end) and `POST /v1/lan-ca` with `action` `setup`, `renew` or `rotate` (always with the one-time code of the maintenance authenticator; the address must be a private IPv4 one and the names end in `.lan` or `.local`); the key of the authority is never read or sent. `armor_lan_cert.py status` also prints `renew_days`. Tests with a stand-in script.
- **The guides no longer say that port 18080 is never opened to the Internet:** it can be forwarded with the hardened public mode (`network.public_access`, off by default), described in `PUBLIC_ACCESS.md`; the guides of the remote access and of the LAN certificate (eight languages) say so and the LAN guide has a section on ordering the authority from Studio.
- **A guide for opening port 18080 to the Internet, in the eight languages (`docs/PUBLIC_ACCESS*.md`):** what to check before forwarding the port (strong secrets, TLS, two-step sign-in, remote policy, the remote check), how the server option that allows requests from outside works (off by default) and what to read afterwards.

## [0.7.5] - Pinned SSH deploy, local LAN CA and package in every release

- **The deploy to the CM5 can pin its SSH host key:** `deploy_cm5.sh --host-fingerprint SHA256:...` asks the host for its keys before anything is built, keeps only the key with that fingerprint in a temporary known-hosts file and then connects with strict host key checking, so another machine at that address is refused (`scripts/ssh_host_pin.sh`, with host tests that use stand-ins for `ssh-keyscan` and `ssh-keygen`). Without the option nothing changes.
- **More tests of the public certificate mode and of the health check of the server image:** the proxy asks for a certificate from one variable (local authority by default), publishes the console and the check of the authority on the two ports only when asked and binds to the loopback otherwise; the health check of the server image is run as it is against a stand-in server (plain HTTP, a failing answer and nobody answering).
- **The certificate of the LAN can be served by the proxy, and its guide speaks eight languages:** `caddy/Caddyfile.lan-issued` serves the certificate that `scripts/armor_lan_cert.py` issued (mounted read only through `ARMOR_LAN_CADDYFILE` and `ARMOR_LAN_CERT_DIR`; without them the proxy keeps Caddy's own authority), and `docs/LAN_CERTIFICATE.md` is translated into Spanish, German, French, Italian, Japanese, Chinese and Portuguese.
- **An optional local authority and a certificate for the LAN address of the machine:** `scripts/armor_lan_cert.py` (`plan`, `setup`, `status`, `fingerprint`, `export-ca`, `remove`) makes, in the user's `~/.armor/lan-ca` folder (keys 0600, never printed, never in a repository), an authority that can vouch only for private addresses and `.lan` / `.local` names and a second certificate for the address of the machine, so `https://192.168.0.180` is trusted after the authority is installed once. Off until the settings file says `enabled` (or `setup --enable`); a public address is refused; the settings (`ca_days`, `leaf_days`, `renew_days`, `curve`, `name_constraints`) are checked; `remove` puts the folder aside and deletes nothing. Port 18080 stays on the local network and the VPN. Documented in `docs/LAN_CERTIFICATE.md`; tests make a real authority and certificate with openssl and verify the chain for the address and not for another.
- **The guide of backup and TLS says how to get a real certificate:** `docs/BACKUP_AND_TLS.md` now explains that a name on the Internet (DuckDNS, No-IP or your own domain) takes `ARMOR_TLS_ISSUER` with an e-mail address so that Caddy asks Let's Encrypt for the certificate and renews it, and points to `REMOTE_ACCESS.md` for the whole procedure.
- **Every release can carry its package:** the workflow `package-build.yml` (started by hand, `dry_run` on by default) packs the `devops` scripts twice on two runners, stops unless both packages are the same bytes and uploads `armor-devops-<version>.tgz` with `SHA256SUMS` and an attestation, so a release is signed and published with the `.sha256`, `.sig` and `.sig2` the maintenance helper needs (a release without them made the machine say the repository has no release). `build-watch.yml` finds a build that never ends. The steps are in `docs/SIGNED_PACKAGES.md`.
- **The doctor compares the contract versions as versions:** with `--server-url` it asks `GET /api/v1/contract` and names the nodes that are behind the server or do not say their version; a server without that route is asked the old way (`/api/v1/info` and `/api/v1/node-health`) and compared here. Before, it expected whole numbers while the server and the nodes say versions such as `0.8.0.7`, so it never compared anything against a real server. Four parts or three are compared part by part (`0.10.0` is above `0.9.9`).

## [0.7.4] - A floor for the test coverage: the workflow `coverage-floor.yml` runs the Python tests under coverage and fails when the lines or the branches fall below `docs/coverage_threshold.json`. Floor of scripts/: lines 89.5, branches 85.0 (measured

- **A floor for the test coverage:** the workflow `coverage-floor.yml` runs the Python tests under coverage and fails when the lines or the branches fall below `docs/coverage_threshold.json`. Floor of scripts/: lines 89.5, branches 85.0 (measured 89.92 and 85.28; the shell scripts are tested by their own shell tests and are not counted). Raising it is a change of that file, made with a figure measured by the workflow.

- **Tests for the live bench and for the generator of the identity lines:** `scripts/test_bench_live_flow.py` runs the whole of `bench_live.py` against a stand-in server on the loopback address (what it checks, what a wrong answer does to the count, how the server process is started and stopped, the command line) and `scripts/test_generate_node_roles.py` checks what the generator writes for each kind of identity, that the committed script is what the table makes and that `--check` refuses one that drifted.

- **The images pulled from a registry are fixed by digest:** the broker (`eclipse-mosquitto:2.0.21`, also the one `generate_secrets.sh` runs) and both Caddy proxies (`caddy:2.9`) carry the digest of their multi-architecture index after the tag, so a pull can never bring another image than the one that was tried. Updating one is a change of the file. Tests check that every image from a registry has a digest, that the two proxies share it and that the secrets script uses the broker image of the compose file.

- **The backup can go to another machine and can include Docker volumes:** `backup_data.sh --copy-ssh HOST:/DIR` (scp, checked with sha256sum over ssh), `--copy-rclone REMOTE:PATH` (checked with rclone check) and `--compose-volume NAME` (the contents of a named volume, read-only, under `armor-volumes/`); `restore_data.sh --volumes-to DIR` gives the volume archives back. Names that could be read as an option are refused before anything is written, and a failed copy or an unreadable volume is an error. Tests with stand-ins for scp, ssh, rclone and docker in `scripts/test_backup.sh`.
- **`install_cm5.sh` no longer stops at the end of a first install:** with `set -o pipefail`, the line that prunes the releases set aside failed when that folder had no release in it yet (`ls` finds nothing), which ended the script with an error after the services were already running. Found by the new run on a real systemd; the two pruning lines now tolerate an empty folder.

- **The installer and its units run on a real systemd in CI:** the job `systemd-install` of the container bench builds a Debian image whose first process is systemd, unpacks a release as the CM5 does and runs `install_cm5.sh --apply` with the broker and the two root agents (`scripts/systemd_bench.sh`). It checks that the units are active and enabled, that the server and Studio answer, that the hardening of the unit is in force (no new privileges, a read-only system, the service account, a memory limit), the owners and modes of the files with secrets, that a broker identity made by `mqtt_identity.sh` publishes its own topic and is refused with a wrong password, that systemd starts a server that was killed, that an upgrade switches `current` and keeps the secrets and the identity, and that `armor_doctor.py` finds the installation sound. Not covered: the arm64 processor, the kernel, the network and the resources of the CM5 itself.

- **`armor_doctor.py` compares the access list of the broker with the kinds of identity:** every identity of a known kind must have the lines `node_roles.json` gives its kind (the most specific kind wins for a name two kinds fit) and the server those of `armor_server.acl`; a line that opens everything (`#`, `armor/#`, `$SYS/#`) to an identity that is not the server fails, a line beyond the kind or a line of the kind that is missing is a warning that names the first one, and the number of identities that are exactly as their kind says is reported. It only reads. Tests included.

- **`check-required-env.sh` looks at the private key of the broker's TLS door:** `secrets/mqtt_server.key` readable by every user of the machine is refused (exit 2); readable only by its owner is a note (the broker starts as root and drops to user 1883, so it reads such a key at the start but not when it reloads its certificate; the note says to `chown 1883` it or give it mode 0640 and the group 1883); a key readable by its group passes without a word. Tests included.

- **The installer can keep the broker's identities in the dynamic-security plugin:** `install_cm5.sh --with-mqtt --broker-auth dynsec` (the default stays `acl`, the password and ACL files) converts them once with `armor_dynsec.py`, which checks that every identity can do exactly what the ACL file allowed, writes `dynamic-security.json` for the broker user (mode 0600) and the generated administrator password to `etc/armor.dynsec.admin` (root, mode 0600, never printed), and replaces `password_file` and `acl_file` in `mosquitto.conf` with the plugin lines. It needs the plugin, `mosquitto_ctrl` and `python3` on the machine and says so before changing anything; an upgrade keeps the mode, going back is refused (not silently done), and `--broker-auth` without `--with-mqtt` or with any other word is refused. Once the plugin file exists `mqtt_identity.sh` refuses every command and says to use `mosquitto_ctrl`, because editing files the broker no longer reads would look done and change nothing. The plan and the identity tests cover it.

- **The trial of a new server before the switch can be chosen from Studio:** the maintenance helper answers `GET`/`POST /v1/staging` (`{ "enabled": true|false }`, a real boolean or `422 bad_enabled`, any other key `422 unknown_setting`); the choice is kept with the helper's other settings, wins over `ARMOR_MAINT_STAGING` in `armor.maint.env` once it has been made, and the answer says which of the two decides (`source`). Changing it is a sensitive call (the same second checks as the automatic updates). Tests included.

- **Limits and health checks in the compose file:** every service gets a limit of processes (`ARMOR_PIDS_LIMIT`, 512) and, each one, of memory and CPUs (`ARMOR_MEM_<SERVICE>`, `ARMOR_CPUS_<SERVICE>`, all generous, `0` means none), and the broker and both Caddy proxies get a health check of their own (the server and Studio already carry one in their images). The example environment lists them, tests check that every service has them and that a service is only waited for as healthy when something checks it, and a job of the container-bench workflow validates the file with every profile and starts the broker, waits for it to be healthy and reads the limits back from Docker.
- **`firewall_core.sh field-http on|off` changes one switch of the rules already loaded:** `apply` now keeps the options it was given (`/etc/armor/firewall.options`, which `revert` removes) and the new command loads the same rules again with only `--field-http` changed, after nft has checked them; `--dry-run` prints the result and changes nothing, and it refuses when no rules were loaded by `apply`. The container bench loads the table, turns the switch off and on and reads the real table.
- **The admin agent can turn the field HTTP rule on and off:** `GET /v1/firewall` says whether rules are loaded and whether the switch is on; `POST /v1/firewall/field-http` with `{"state": "on"|"off"}` runs the command above and needs the same one-time code of the authenticator as the broker switches (and the second secret when the agent is set to need it). The answers are `firewall_not_loaded` when there is nothing to change and `firewall_failed` when the script refuses. Off unless somebody asks.
- **`mqtt_identity.sh alarm-z2m-state NODE on|off [TOPIC]`:** one read line (default `zigbee2mqtt/bridge/state`, a plain topic, no wildcard) that lets an alarm node read whether Zigbee2MQTT is alive, so that with its setting `zigbee_local.bridge_state_topic` it takes the Zigbee coordinator of the network when Zigbee2MQTT is down while the broker is up. Off by default and part of no install; idempotent, the previous ACL is kept, `off` takes the line away; tested in `test_mqtt_identity.sh`.

- **The service bench:** `scripts/service_bench.sh` and a second job of the container-bench workflow run the real, built server as an unprivileged service account in a Debian trixie container, behind a real Mosquitto broker with the server's block of the access list taken from `scripts/armor_server.acl` and a node identity made by `mqtt_identity.sh`: the server answers `/healthz`, hears its node through the access list, does not hear a node that writes on another node's topic, keeps answering while the broker is gone and takes the node again when it returns, and its data directory is private. The same container runs the updater's own tests as the unprivileged user. systemd, the arm64 processor and the machine itself are not in it; nothing here has run on the CM5.

- **A container bench for the scripts:** `scripts/container_bench.sh` runs as root in a Debian (trixie) container, with the real nftables parser and a real Mosquitto broker, and checks the host firewall (the rules are accepted, the table loads and is removed again), the identities of `mqtt_identity.sh` (a node reaches its own topics and no other, a wrong password, a repeated or badly named identity and a removed identity are refused) and a closed port and a full disk (the script fails, the ACL is left as it was, no password is printed). The workflow `DevOps container bench` runs it on every push. It proves the scripts on a Debian userland; the CM5 itself (its processor, kernel, services and network) is still to be tried.
- **`firewall_core.sh --field-http` lets the field network reach the server over HTTP, off unless given:** one more rule accepts the field network on the server's port only (Studio stays closed to it), before the drop; without `--clients` it changes nothing. The test prints the rules with and without it and checks the order. Not loaded on a machine yet.

## [0.7.3] - The maintenance helper can update a program through the engine of the updater, in two steps and off by default: with ARMORMAINTUPDATER=1 in armor.maint.env, GET /v1/updater says whether it is on, POST /v1/updater/preview reads... (and 1 more changes)

- **The maintenance helper can update a program through the engine of the updater, in two steps and off by default:** with `ARMOR_MAINT_UPDATER=1` in `armor.maint.env`, `GET /v1/updater` says whether it is on, `POST /v1/updater/preview` reads what is installed against the newest release (read-only) and hands out a one-use plan that lives five minutes, and `POST /v1/updater/apply` (one of the sensitive calls: allowed user and one-time code when those are on) wants that plan, starts `armor-updater update <project> --json` without a shell with the signature policy `require` forced, and follows it as a job. Only the programs the helper manages are accepted, one apply every `ARMOR_MAINT_UPDATER_MIN_INTERVAL_S` seconds (300 by default); twelve tests in `scripts/test_maintenance_updater.py` with a stand-in engine.
- **The access lines of the solar and field nodes leave out the order topic of the batteries:** `mqtt_identity.sh` (made from `node_roles.json`) gives `solar-node` and `node` identities `topic write armor/solar/<node>/+/state` and `.../maintenance/result` instead of `armor/solar/<node>/#`, so a node can no longer publish `armor/solar/<node>/maintenance/command`: only the server writes it (after `battery-write <node> on`), the solar node still reads it. `upgrade-node` writes the narrow lines too. Nodes already installed: their blocks keep the wide line until `sudo mqtt_identity.sh narrow-solar-acl <node>` swaps it (idempotent, the previous list is kept as `acl.before-narrow-solar`); the firmware of ARMOR-NODE-SOLAR only publishes its readings and its maintenance answers, so nothing stops working, and an old firmware that published on the order topic would be refused by the broker. Compatibility switch: `ARMOR_ACL_STRICT_MAINTENANCE_COMMAND=0` writes the old wide line as well (default `1`, strict). New tests run the real script and a simulated broker access list to show that a solar identity publishes its readings and cannot publish the order.

## [0.7.2] - An optional compose profile for HTTPS on the local network with the internal authority of Caddy: docker compose --profile lan-ca up -d starts proxylan, which serves Studio and the API only on port 443 (no port 80 and no... (and 6 more changes)

- **An optional compose profile for HTTPS on the local network with the internal authority of Caddy:** `docker compose --profile lan-ca up -d` starts `proxy_lan`, which serves Studio and the API only on port 443 (no port 80 and no redirect), with a certificate for `ARMOR_LAN_HOST` issued by an authority of its own kept in its own volume, listening on `ARMOR_LAN_BIND` (loopback until the administrator says otherwise). The profile `tls` is not changed. `scripts/armor_ca_fingerprint.sh` prints the SHA-256 fingerprint of the root certificate, which the wall panel pins instead of trusting the authority in its system (`--spki` prints the base64 key hash the phone app pins and `--pem` the certificate itself). Covered by tests of the profile (one published port, nothing on 80, the other profile untouched, the fingerprint of a real certificate).
- **The unit of the observation service can be limited to the addresses it needs, off by default:** `install_cm5.sh --with-ai --ai-ip-restrict on` gives `armor-server-ai.service` `IPAddressDeny=any` and `IPAddressAllow=localhost`, plus the addresses or networks of `--ai-ip-allow A,B` when the server is on another machine, so the kernel drops every other connection of that service; the plan says so, `off` (the default) adds nothing, an upgrade keeps what the install had (`etc/armor.ai.ip-allow`), and a value that is not on/off or not a plain address is refused. Covered by the tests of the plan.
- **Changing the broker rules from the admin agent needs the authenticator:** the same one-time code of the maintenance agent (RFC 6238, the file `etc/maint.totp` made by `--totp-enroll`, header `X-Armor-Maint-Totp`) is asked, once its authenticator is set up, to save the broker rules file; until it is set up the file is saved as it always was. Two new calls open or close the two switches of the broker rules that no install turns on, `POST /v1/mqtt/relays/battery-write` (one solar node) and `POST /v1/mqtt/relays/alarm-state-relay`, and `GET /v1/mqtt/relays` says which are on; they refuse (`403 totp_not_enrolled`) until the authenticator exists, ask for the code every time (`401 totp_required`, `401 totp_invalid`, each code good once) and still need the second secret when the agent has one. Covered by tests with the vectors of the RFC.
- **The admin agent never returns a secret of an `.env` file:** what it answers for `server.env`, `mqtt.env` and `network.env` has the value of every secret key replaced by `********` and the login or token of an address removed (`masked: true` in the answer); a file saved with a mask where a secret was gets the value it had from the file on disk, and a mask for a key that is not in the file any more is refused with `masked_value_without_original:<KEY>`. The rules are the shared ones (`scripts/env_masking.json` is a copy of the table of the shared repository, and a test runs all its vectors and compares the copy). The server and the console never hold the originals any more.
- **Packages are packed from the verified artifact of the build workflow, and nothing is compiled on this machine:** `package_component.py --from-actions FOLDER` takes the artifact of `package-build.yml` (the unsigned `armor-<component>-<version>.tgz` and its `SHA256SUMS`), checks the package against the sums and the build manifest, writes its `.sha256` and signs and publishes it like any other package, without looking at a local `dist`. The refusals of a stale or missing build now say to launch `package-build.yml` in GitHub Actions; with `ALLOW_LOCAL_BUILD=1` they keep saying `npm run build`, and packing from a local `dist` works as before. Three tests added.
- **The sensitive settings of the maintenance helper can need the right user and a one-time code:** `ARMOR_MAINT_PEER_UIDS` limits the console, the reboot, the system upgrade, the automatic updates and the remote access to the users the kernel reports for the caller of the socket (`SO_PEERCRED`), and an enrolled authenticator (`--totp-enroll`, `ARMOR_MAINT_TOTP_FILE`) makes each of those calls bring a current code in `X-Armor-Maint-Totp`, good once. Both are off until written in `armor.maint.env`; nine tests in `scripts/test_maintenance_guard.py` and `docs/SENSITIVE_SETTINGS.md`.
- **A live bench of the REST and WebSocket contract that needs no Docker:** `scripts/bench_live.py` starts a real server on a free loopback port with throw-away tokens, plays simulated nodes into it and checks 31 things over HTTP and over the live events socket (the health and info routes, that the operator routes refuse a missing, a wrong and a control token, that the events socket refuses a caller with no token and opens for the control token, that every simulated node shows in the node list and in the panel summary, the alarm lists, the history count and that the socket mentioned every node). The workflow `bench-live.yml` runs it every night and by hand with read-only permissions. Its frame reader and counting have unit tests.

## [0.7.1] - Bans for the addresses that keep failing to sign in: scripts/armorfail2ban.sh (plan, setup, status, remove) writes a fail2ban filter that reads the refused Studio sign-ins and refused second-factor codes in the server's audit... (and 14 more changes)

- **Bans for the addresses that keep failing to sign in:** `scripts/armor_fail2ban.sh` (`plan`, `setup`, `status`, `remove`) writes a `fail2ban` filter that reads the refused Studio sign-ins and refused second-factor codes in the server's audit log (a name made to look like another address cannot get that address banned; a refusal for a missing second factor is not counted) and a jail with the numbers in one file (5 failures in 10 minutes, one hour). Tests check the filter against sample lines and the refusals of bad options; it has not run on the CM5.
- **Backups can go to a USB disk safely:** `backup_data.sh --copy-to DIR --require-mount` refuses, before backing up anything, unless `DIR` is a mounted disk of its own, refuses a disk without room for the archive and flushes the copy to the disk; tests use a stand-in for `mountpoint`. Remote access and backup guides updated (eight languages for the first).
- **The virtual bench is checked together with the TLS overlay and the real bench script:** tests that the overlay changes only the broker and publishes only the encrypted port, that the simulated nodes hold no broker secret and reach the server inside the core network, and that the dry run of the simulator's bench script builds one command per node (per-node token, solar option, server address), never prints the ingest token and refuses a missing token or a wrong node count.
- **The launchers find the shared repository through `ARMOR_COMMON_DIR`:** `build`, `build-test`, `test` and `run` (`.sh` and `.bat`) use the folder named by that variable when it is set and the sibling `ARMOR-COMMON` folder otherwise, so a checkout with another layout builds without changing a file.
- **`mqtt_identity.sh` takes the access of each kind of identity from the table:** the user name and the lines of every kind of identity are generated into the script from `scripts/node_roles.json` by `python3 scripts/generate_node_roles.py` (`--check` and a test fail when the script is not what the table makes), and a test checks that the commented examples of `mosquitto/acl.example` do not carry a line the table lacks. The server's own block was already one file (`scripts/armor_server.acl`).
- **What `mqtt_identity.sh` writes for each kind of identity is checked against the one table of the shared repository:** `scripts/node_roles.json` is a copy of `src/armor_common/node_roles.json` (a test fails when they differ) and `scripts/test_node_roles.py` adds every kind of identity with the script and compares the block it writes with the table, so the script and the table cannot drift apart.
- **Automatic security updates of the system:** the maintenance helper configures `unattended-upgrades` for the security source of the distribution only (on by default, switch and reboot window in Studio), never lets the package reboot the machine, keeps a record of what was applied, checks after each run that every A.R.M.O.R. service is active (restarting one that is not, once) and reboots by itself only inside a window of the night and only when the server says that nothing is armed (an unknown answer counts as armed); `install_cm5.sh --with-maintenance` installs the package. Routes `GET` and `POST /v1/system/auto-updates` on the helper; risks and how to turn it off in `docs/AUTOMATIC_SECURITY_UPDATES.md` (eight languages).
- **The backup rotates itself and can copy elsewhere:** `backup_data.sh --keep N` keeps the N newest archives (and their checksums) only after the new one is verified, and `--copy-to DIR` copies the archive to a mounted share or an external disk and checks the copy; both are off unless given, and a bad `--keep` is refused. Tests in `test_backup.sh`.
- **The packages of the maintenance helper are signed with the manifest of the firmware, and the helper trusts two keys at most:** `armor-<component>-<version>.tgz.sig2` holds the signature, by the key of the releases, of `armor-fw/1|<component>|package|<version>|<sha256>` (the manifest of the firmware images with `package` where the board goes, which no node has, so a firmware signature never passes as a package one); `package_component.py` writes and publishes it next to the older `.sig`, and `--sign-existing --upload` adds both. The helper refuses a release with no valid `.sig2`; the older `.sig` counts only when `ARMOR_MAINT_SIGNATURE=either` is written in its `armor.maint.env` (default `manifest`). For a change of key it also trusts a second public key, `ARMOR_MAINT_NEXT_KEY` (64 hexadecimal digits, from the file only, never more than two keys), and its overview reports `signature_mode` and `trusted_fingerprints`. Tests with throwaway keys; the signed-packages page (eight languages) describes it.
- **One numbering for the ports, also in Docker:** the server listens on 18080, Studio is published on 18081 and the plain listener of the broker is 18883 (they were 8080, 8088 and 1883), the same numbers the CM5 installer and the firewall script use; `scripts/ports.json` is the copy of the registry of ARMOR-COMMON they are checked against (`scripts/test_ports.py`), `armor_doctor.py` warns about an environment file or a listener that still names an old number, `check-required-env.sh` prints a note for every address on an old port, and `docs/DEPLOYMENT_BOUNDARY.md` has the steps to migrate an existing Docker installation.
- **An upgrade that does not come up goes back:** `install_cm5.sh --apply` first checks that the disk has room (300 MB by default, `ARMOR_MIN_FREE_MB` changes the figure) and remembers the release that was running; if the new one does not answer its health check, `current` is put back on the previous release, the services are restarted on it and the installer says so (a first install has nothing to go back to). Tests in `test_install_rollback.sh`. Not yet tried on a real CM5.
- **`deploy_cm5.sh` refuses odd words and cleans up after itself:** the host, the account, the public address and the SSH port are checked before anything is built or sent, since they are pasted into the remote command; the temporary folder and the archive on the CM5 are removed also when the install fails (an `EXIT` trap on the remote side). Four new refusals tested in `test_env_and_restore.sh`.
- **`check-required-env.sh --remote`:** besides the usual checks it refuses what is not acceptable when the installation is reached from the Internet: an origin that is not https, an insecure cookie, a server that does not trust the proxy, a disarm that does not require the PIN, a broker published on every address or on a public one, and a short or common administrator password; with tests.
- **A published version is never replaced with other content:** `package_component.py --publish` on a release that already exists reads the hashes of its assets, skips the ones it already has with the same content, uploads only the new ones (the signature, for instance) and refuses, telling to raise the version, when an asset of that name is there with another hash or with no hash to compare. It no longer uploads over an existing asset with `--clobber`; 3 new tests.
- **Firewall page:** it now says that, with `--clients`, a machine of the field network that speaks HTTP to the server (HTTP ingestion of readings, a wall panel placed there) is refused, and how to let it in.

## [0.7.0] - One source for the broker rules of the server, a trial of the new server before an update, a converter to the dynamic security file of the broker, and the writes the broker dropped silently opened only on request

- **The compose file has an optional `bench` profile with simulated nodes:** `docker compose --profile bench up -d --build` adds a `simulator` service (the image of ARMOR-SIMULATOR, as hardened as the others: read only, no capabilities, an unprivileged user, no published port, only the core network) that starts once the server is healthy and delivers the data of 1 to 8 nodes (`ARMOR_SIM_*` in `.env.example`) for demonstrations and for end-to-end runs of Studio and the apps without hardware. A plain `docker compose up` does not start it. Tests in `scripts/test_compose_bench.py`; the image has not been built on a real Docker host yet (listed in `docs/BENCH_TESTS.md`).
- **The server's rules in the broker's access list have one source:** the block of `armor-server` is the file `scripts/armor_server.acl`; `install_cm5.sh` writes it (and adds the lines a machine installed before lacks, from the same file), `generate_secrets.sh` builds `secrets/mqtt.acl` with it, the release package and `deploy_cm5.sh` carry it, and `scripts/test_acl_single_source.py` fails when `mosquitto/acl.example` differs from it, when the installer carries a copy of its own, when the server publishes or listens to a topic no rule covers (or only an opt-in line does) and when a rule grants something the server never uses. The unused `topic write armor/node/+/command` of the example is gone; the installer never wrote it.
- **Two opt-in broker lines the server needs for features that were silently dropped:** `mqtt_identity.sh battery-write NODE on|off` gives a solar gateway node a read, and the server a write, on `armor/solar/NODE/maintenance/command` (the order to write to a battery), and `mqtt_identity.sh alarm-state-relay on|off` gives the server `topic write armor/alarm/+/state` (the signed copy of a panel's state). Both are off in every install, idempotent, keep the previous list and are undone by `off` (and, for the battery line, by removing the node); tests in `test_mqtt_identity.sh`.
- **A new server can be tried before it replaces the running one:** with `ARMOR_MAINT_STAGING=on` in `armor.maint.env` (off by default) the maintenance helper (0.1.6) starts the server of the new release folder on a free port of the loopback, over plain http, with an empty data folder and without the broker or the TLS files, as the server's account, and switches `current` and restarts only if `/healthz` answers within `ARMOR_MAINT_STAGING_WAIT_S` seconds (5 to 120, 30 by default). If it does not, the running server is not touched or restarted, the useless folder is removed and the update ends with `staging_failed`. The update shows a `try it before switching` step for the server. Tests in `test_maintenance_agent.py`.
- **The identities of the broker can move to the dynamic-security plugin of Mosquitto 2:** `scripts/armor_dynsec.py convert` writes the plugin's `dynamic-security.json` from the broker's password and ACL files (the `$7$` password hashes are carried over, one role per identity, default access denied, an administrator for `mosquitto_ctrl` whose generated password goes only to a private file and is never printed), `check` proves the converted file allows exactly what the ACL allows and `conf` prints the two lines for `mosquitto.conf`. It does not touch a running broker and the installer still uses the files. Tests in `scripts/test_armor_dynsec.py`.
- **An "armor doctor" that checks an installation without printing a secret:** `scripts/armor_doctor.py [--prefix DIR]` reads `etc/armor*.env` and says, read only, whether every file can be read only by its owners, every secret is long enough (`--min-token-length`, 24 by default), no secret is repeated between files, the token of the network node is the one derived from the ingest token and its node id, the port of the broker in `armor.mqtt.env` is one that `mosquitto.conf` listens on, and the disk has room (`--min-free-mb`). It prints `ARMOR_DOCTOR=PASS` or `FAIL`, takes `--json` and `--strict` (a warning also fails), and never prints a value or its length. Tests in `scripts/test_armor_doctor.py`.

## [0.6.9] - The lights of Project status following the evidence of the manifest and the download progress and dependency check of an update in the documentation

- **The lights of Project status follow the evidence of the manifest:** the manifest says how far the repository has been shown to work (`evidence`: `host-test`, `simulator`, `bench` or `field`) and the validator fails when a light is above what that evidence and the maturity allow (`tools/status_lights.py`), so a green that never ran on real hardware cannot come back.
- **The documentation covers the download progress and the dependency check of an update:** the README (eight languages) says the log of a system update shows `downloading: N%` every ten percent and that an update runs `npm ci` only when the lock file's account of the dependencies changed.

## [0.6.8] - Download progress in the log of a system update and the universal README

- **The log of a system update shows the download moving:** besides the bar of the step, the log says `downloading: N%` every ten percent, so a slow link (a Wi-Fi connection) does not look like a stuck update.
- **The README follows the universal layout in the eight languages:** a threat and defence table, every script with its options, the ports and variables, the tests by part, troubleshooting, the Architecture picture drawn from `docs/architecture.json` and the Repository Structure drawn from `docs/structure.json`.
- **The layout of the README is checked in the CI:** the validator runs the shared `tools/universal_readme_check.py` and lists, as a warning, what differs from the universal layout of the README.
- **The Overview of the README keeps its bullets apart:** two bullets that ran together are separate again, in the eight languages.
- **An update does not install the dependencies again just because the project has a new version:** the maintenance helper compared the whole `package-lock.json`, whose own version changes in every release, so each update of the server ran `npm ci`. It now compares what the lock says about the dependencies, without the version of the project.
- **The pictures of the README come from shared tools:** `tools/make_architecture.py` draws `images/architecture.svg` from `docs/architecture.json` and `tools/make_structure.py` draws the Repository Structure (the text tree and the animated picture) from `docs/structure.json`; both measure every text, and `--check` fails when a picture, its description or the code it points to disagree. They are vendored from ARMOR-COMMON like the shared CI checks.

## [0.6.7] - A guide to the HTTPS of the house and the pairing of the phones and hTTPS for the phones, checked and pairable

- **The components this repository packages and updates are checked against the registry of the family:** a test (`scripts/test_registry.py`) fails when the packager or the maintenance agent names other programs, or other repositories for them, than `ARMOR-COMMON/registry/repositories.json` does.
- **A guide to the HTTPS of the house and the pairing of the phones** (`docs/HTTPS_PAIRING.md`, in the eight languages): the default profile (Caddy's own authority), the steps from the name to the check and to the pairing in Studio and in the app, what the pin is, the renewal and the test on the machine before the app stops accepting plain http.
- **HTTPS for the phones, checked and pairable:** the maintenance agent answers `GET /v1/tls/ca` with the pin of the root certificate of Caddy's own authority (the setting `ARMOR_TLS_CA_FILE`, else the usual places of a Caddy from the package or from its container volume; only the public certificate is read), and `scripts/armor_tls_check.sh HOST [PORT] [ROOT]` checks the HTTPS the way a phone meets it (answers, chain valid for the name, more than 14 days left, the authority's pin) and prints the `armor-pin:` text, with a test against a throwaway authority.
- **A node adopted again gets a new broker password in one step:** `mqtt_identity.sh rotate ROLE NAME` writes a new hash over the old one and does not touch the ACL (an identity that was never made is refused), and the admin agent takes `"rotate": true` on `POST /v1/mqtt/accounts`, so the old password works until the new one is written and nothing is removed on the way.
- **The maintenance helper makes room on a nearly full disk:** besides keeping the six newest copies it sets aside, it removes the oldest ones, down to the newest, while the free space is under `ARMOR_MAINT_MIN_FREE_MB` (500 by default, 0 turns it off; written in its settings file). The copy in use is never removed.
- The repository has a security policy, a code of conduct, a contributing guide and a support file.
- The banner follows the animated style of the ecosystem banners, with the name, the kind and the technologies of the project.
## [0.6.6] - Broker rules for the radar events

- **The broker rules cover the radar events:** the node publishes its perimeter events on `armor/radar/<node>/events` and only the server's identity reads them; `acl.example` and `scripts/mqtt_identity.sh` give every new radar, solar, electrical, alarm and panel node the lines it needs, and `scripts/test_mqtt_identity.sh` checks them.
- `install_cm5.sh` installs the new rules together with the identities.
- **The broker rule for the panel policy:** the server's identity may write `armor/alarm/+/policy` (the security policy it keeps for the alarm panels), exactly as it writes `.../zigbee`; an alarm node reads only its own `armor/alarm/<node>/policy`. An alarm node made before this gets its line with `mqtt_identity.sh alarm-policy <node>` (once, the previous rules are kept as `acl.before-alarm-policy`). `acl.example`, `install_cm5.sh` (new and existing installs), `mqtt_identity.sh` and its test carry the rule.
- **The admin agent can lock the broker rules and the .env files:** the new setting `ARMOR_ADMIN_SENSITIVE` is `open` (default, as before, with a warning at start-up), `second_token` (a second, different secret in the header `X-Armor-Admin-Sensitive-Token` is also needed to write `mosquitto.acl`, the `.env` files and the broker accounts) or `read_only` (those writes are refused). A wrong value stops the agent instead of opening it. `GET /v1/status` on the agent reports the mode, which the server passes on to Studio (`GET /api/v1/admin/status`, `sensitive_writes`) together with the second secret of each change; see `docs/DEPLOYMENT_BOUNDARY.md`. Four new tests in `test_admin_agent.py`.

## [0.6.5] - The broker keeps the life state of the nodes

- Documented that the node's last will and its "online" message on `armor/health/<node>` are retained and are covered by the rule `mqtt_identity.sh` already writes for every kind of node; no new line is needed.

## [0.6.4] - Broker rules for controlling the nodes

- The broker's rules for controlling the nodes from Studio: only the server's identity can publish an order (`armor/control/+/command`, which covers `armor/control/all/command`) and it reads the answers (`armor/control/+/result`); no node block has a write on an order topic, so no node can command another and a stolen node password can not restart the others.
- `mqtt_identity.sh add node|hmi-node|solar-node|electrical-node|alarm-node` gives each new node three lines: it reads `armor/control/<node>/command` and `armor/control/all/command` and writes `armor/control/<node>/result`. The network watcher and the plain devices get none.
- `mqtt_identity.sh node-control <role> <node>` adds the same three lines to a node installed before (idempotent, the previous rules are kept as `acl.before-control`); `install_cm5.sh` writes the server's two lines on a new install and adds them once to an existing one.
- The planned-maintenance signal: each node may also WRITE its own `armor/control/<node>/maintenance` (retained) and nothing else on that leaf, and the server READS `armor/control/+/maintenance`; `add`, `node-control` (now four lines), `install_cm5.sh` and `acl.example` carry the rules, and the test checks that no node reaches another node's maintenance topic.
- `test_mqtt_identity.sh` checks every kind of node, that nothing but the server can publish an order, the upgrade and its refusals, and that removing a node takes its rules with it. `acl.example` and the deployment notes describe the rules.

## [0.6.3] - The installer no longer stops silently on a first install

- `install_cm5.sh` ended with exit code 2 and no message on a machine that had no `armor.network-node.env` yet (a first install without `--network-node-id`): the missing file made a pipeline fail under `pipefail`. It is now a first install like any other.
- New tests: the installer's checks and plan (`test_install_plan.sh`), the settings check, the refusals of `generate_secrets.sh`, the edges of the backup and restore, the packager's signing and publishing, the admin agent's request checks and the maintenance agent's rollbacks and the helper-scripts update.
- `build-test` now runs the Python tests of the helpers and every shell test on Linux, macOS and WSL (it says so when it cannot, on Windows).

## [0.6.2] - The maintenance helper updates the server dependencies again

- Installing the dependencies of a server update failed when they had changed, because the unit hides the home of root and npm had nowhere to write; npm now gets its own home and cache inside the helper's data folder.
- When npm fails, the last lines of its error now appear in the update log instead of only 'npm_failed'.
- The helper reports version 0.1.5.
- A test guards the home and cache given to npm.

## [0.6.1] - Health reports in the broker's rules

- The broker's rules let every kind of node write its own armor/health/<node> and the server read armor/health/#: mqtt_identity.sh add writes the line, install_cm5.sh adds the read line once to an existing server, and acl.example shows both.
- mqtt_identity.sh health-report <role> <node> adds the line to a node installed earlier (idempotent; the previous rules are kept as acl.before-health). test_mqtt_identity.sh checks every kind of node, the upgrade and its refusals.

## [0.6.0] - An optional encrypted door to the broker (MQTT over TLS)

- armor_mqtt_tls.sh makes the installation's own certificate authority (its key stays on the machine, mode 0600, never in a repository), a broker certificate for the machine's names and addresses and a second Mosquitto listener on 8883 with TLS next to the plain one, which it does not touch. It is idempotent and has plan, setup, status, export-ca, server-tls on and off (the server of the machine) and remove (files are put aside, never deleted).
- install_cm5.sh makes the broker read a conf.d folder, so the extra listener survives an install, and leaves alone a server that was moved to mqtts. The script travels in the devops package and the maintenance helper updates it with the others.
- New guide docs/MQTT_TLS.md in the eight languages. 101 tests with real OpenSSL, including TLS handshakes; also run against a real Mosquitto 2.0 on a computer. Not run on the CM5.

## [0.5.9] - The maintenance helper installs only packages signed with the key of the releases

- **Maintenance helper 0.1.4:** every package must come with a .sig, the Ed25519 signature of armor-pkg/1|component|version|sha256 made with the key of the releases, and the helper verifies it before it unpacks anything. A missing or invalid signature is refused (missing_signature, bad_signature) and nothing on the machine changes. The prefix differs from the firmware one, so a firmware signature can never pass as a package signature.
- The check is pure Python (RFC 8032), so the machine needs neither OpenSSL nor an extra module. The public key is a constant in the helper, and a test compares it with the one the firmware trusts.
- The only way round it is ARMOR_MAINT_ALLOW_UNSIGNED=1 in the machine armor.maint.env, read from that file at every install and never from the HTTP API or the process environment; each use writes a WARNING and the overview reports unsigned_allowed.
- **package_component.py** writes the .sig next to the .tgz and the .sha256 when the signer and the key are there (--sign makes it mandatory and fails without them), refuses a key the helper does not trust, refuses to publish an unsigned package, and --sign-existing (with --upload) signs a package that is already published.
- New guide docs/SIGNED_PACKAGES.md in the eight languages. 9 more tests: valid signature, tampered package, missing signature, wrong key, garbage, override only from the file, RFC 8032 vector, key equal to the firmware one, and the signing plumbing.

## [0.5.8] - An update can no longer remove the release it has just made

- **Maintenance helper 0.1.3:** when it cleaned up old releases it ordered them by modification time, but a new release folder is a copy of the previous one and keeps its old time, so with seven folders the one just made looked the oldest and was deleted, leaving the `current` link pointing to nothing (Studio stopped answering). Releases are now ordered by name, and the one in use and the one just made are never removed.

## [0.5.7] - A VPN and a dynamic DNS name that Studio can set up, and a maintenance agent that does it

- **`armor_wireguard.sh`:** a WireGuard VPN into the house in a few commands (`setup`, `add-peer`, `show`, `remove-peer`, `list`, `status`, `remove`): keys made on the machine and kept under `etc/wireguard` (0700), the server file written for the peers that exist, a device configuration (with a QR code when `qrencode` is installed), a preshared key per device, the VPN network written to `ARMOR_VPN_NETWORKS` so the server counts the phone as at home, optional routing to the nodes of the house, and `plan` to see everything before anything is written. 39 tests with a stand-in for `wg`.
- **`armor_ddns.sh`:** keeps a name pointing at the house when the provider changes the public address - DuckDNS, Cloudflare (the record is found and updated, the token only needs `DNS: Edit` on one zone) or any https address to call - checks every five minutes with a timer, calls the provider only when the address changed, refuses an address no name can reach (private, loopback or shared by the provider between many houses) saying why, and never puts a token on a command line. 41 tests with a stand-in for `curl`.
- **The maintenance agent (0.1.2) offers both to Studio and the phone:** `/v1/remote` and the routes under it report the state (never a key or a token), set up the VPN, add and show and remove devices, and set up, update and stop the dynamic DNS name; every value is checked again and handed over as a list of arguments, never through a shell. 1 more test file, `test_remote_access.py`.
- The two scripts travel in the `devops` package and the installer puts them in `bin/` with `--with-maintenance`; the maintenance agent updates them with the rest.

## [0.5.6] - A real certificate for a name on the Internet, and a step-by-step guide to using the server from outside the house

- **The TLS profile can ask for a real certificate:** with `ARMOR_TLS_ISSUER` set to an e-mail address Caddy asks Let's Encrypt for the certificate of `ARMOR_TLS_HOST` and renews it by itself (the local authority stays the default); the port of the console is `ARMOR_TLS_PORT` (443 for the Internet) and port 80 for the authority's check is `ARMOR_TLS_HTTP_PORT`.
- **A guide, `docs/REMOTE_ACCESS.md`, in the eight languages** (also `_spa`, `_deu`, `_fra`, `_ita`, `_jpn`, `_zho`, `_por`): one door only and a name instead of an address, a VPN or HTTPS, a fixed or a changing public address, what to forward in the router and what never, the settings of the server, Studio and the phone, and how to check it from mobile data.

## [0.5.5] - The settings for using the server from outside the house reach the container

- The Compose file passes `ARMOR_LOCAL_NETWORKS`, `ARMOR_VPN_NETWORKS`, `ARMOR_TOTP_REQUIRED`, `ARMOR_REMOTE_POLICY`, `ARMOR_REMOTE_SESSION_TTL_MS`, `ARMOR_REMOTE_IDLE_MS` and `ARMOR_ELEVATION_MS` from `.env` (empty is the server's own default), and `.env.example` explains them.

## [0.5.4] - The network watcher and the voice gateway get installed, and the broker rules fit what the programs do

- **`--with-network` installs the network watcher** (`armor-network`, with `--network-node-id`, default `house-1`): its own unit with a short list of capabilities, its own folder, and its own token derived from the ingest token the way the server does, in a file that holds nothing else. The unit used to be written by hand and the update of "network" from Studio rolled back every time because the unit did not exist.
- **The voice gateway comes with what it needs to carry a turn:** the server it asks and the token for it, a file for the speech programs (`armor.voice.engines`, commented examples; none is installed) and 256 MB instead of 64, which the speech programs share.
- **Broker:** `mqtt_identity.sh add hmi-node ID` (the touch panel may say it is alive and where its page is, not send radar tracks) and `ha-discovery on|off [PREFIX]` (the line the server needs for Home Assistant to find its entities; without it the broker dropped them in silence). The server's block no longer holds the line for `armor/node/+/command`, which nobody sends or reads.
- **The units hide their command lines from other users** (`ProtectProc=invisible`), because a camera's address with its password is on the command line of the program that takes a picture.
- **The firewall that undoes itself (`--rollback-after`) undoes the boot unit too**; the machine is not restarted while something is being installed (the helper answers 409); the set-aside releases keep only the six newest; the broker image of the secrets generator is the pinned one; the release packages are no longer files of the repository (they are assets of the GitHub releases).
- Tests: the identity test covers the panel and the discovery line, the helper's test covers the restart.

## [0.5.3] - Redeploys that keep the bench working, and a Compose setup that passes its settings on

- **`deploy_cm5.sh` sends the whole release:** the maintenance helper, the firewall script and the manifest were missing, so redeploying a bench that had the helper failed halfway (after the build, before anything was switched) and the helper never learned this repository's version. It also forwards `--with-maintenance`, `--server-port`, `--studio-port`, `--mqtt-port` and `--bind`, and the installer checks that every file it needs is there before it changes anything.
- **`--bind` works:** the health check, the server's broker URL and the observation service use the address the services really listen on (the loopback when they listen everywhere), and the AI service uses `https` when the server does.
- **The maintenance helper's health check follows the install** (port, address, `https` with the bench's own certificate), so an update of the server is no longer rolled back as *unhealthy* on an install with TLS or other ports.
- **The broker keeps its port** across redeploys when `--mqtt-port` is not repeated, and the server's URL follows it.
- **ACL:** `mqtt_identity.sh` removes a line only from the block of its own identity (turning the relays of a node off no longer takes the same line from a device with the same name); the example ACL has the Zigbee zone topics.
- **Old copies are pruned per component and by time** (the newest six of each `maint-<component>-*`); what the installer set aside is never touched.
- A bad `Content-Length` is refused with 400 by both agents. The installer no longer leaves its restrictive `umask` on for the rest of the run.
- **Compose:** the server container receives the settings the `.env` documents (disarm PIN, alert options, alarm commands, switching, Home Assistant, Telegram, ntfy, trusted proxy), the cookie follows `https` by itself, the TLS overlay really stops publishing the plain broker port, HSTS is short by default (`ARMOR_TLS_HSTS`) and Studio's port can be published for the clients' network (`ARMOR_STUDIO_BIND`). Scripts are executable in the repository and a missing variable no longer ends the environment check silently.
- Documents and manifest say what is true (the bench's packages, the units to remove, four volumes and the CA key, the real technologies and maturity). Tests: one more for the ACL case and one for the pruning.

## [0.5.2] - The broker lets the alarm panel read its Zigbee zones

- The alarm node's identity may read armor/alarm/<node>/zigbee, the Zigbee zones the server tells it, and nothing else without the explicit alarm-commands switch.
- The server's identity may write armor/alarm/+/zigbee, on a new install and when upgrading one.
- The identity test covers the new read line and that the node has no other read.

## [0.5.1] - Mosquitto over TLS, a pinned broker image and a quieter maintenance unit

- A Mosquitto configuration and a compose file for TLS are included.
- The broker image is pinned to a version instead of following the latest one.

## [0.5.0] - A system upgrade can install a kernel

- **The maintenance unit no longer sets `ProtectKernelModules`:** it made `/lib/modules` read-only, so a kernel package could not be installed from Studio (the upgrade failed halfway and left `raspi-firmware` half-configured). The memory limit of the unit is 1 GB, which the initramfs build needs.
- A test keeps the unit free of sandbox options that make the system read-only.

## [0.4.9] - The list of the last operations can be emptied; the maintenance unit keeps its capabilities

- **armor_maintenance_agent.py 0.1.1:** `POST /v1/history/clear` empties the list of the last operations (the file keeps the last 200, the view shows 60).
- **install_cm5.sh:** the maintenance unit no longer sets `User=root` and `Group=root`: with the sandbox options that drops CAP_SETUID and apt could not switch to its own user.
- **System upgrade modes:** `full` (apt-get full-upgrade, for what a plain upgrade keeps back) and `repair` (dpkg --configure -a, then apt-get -f install); the overview of the system lists the packages kept back and the ones left half-installed (`kept_back`, `broken`).
- Tests for all of it.

## [0.4.8] - The maintenance helper: updates from GitHub, the system's updates and the root console

- **armor_maintenance_agent.py:** a second helper, apart from the admin agent (which keeps its closed list, no network and a read-only system): it compares what is installed on the machine with the newest release of each program on GitHub (server, Studio, the network watcher, the observation service, the voice gateway and the helper scripts) and installs one or all of them.
- Every installation downloads the package of the release, checks its SHA-256 against the hash the release publishes (a release without a hash is not installed), refuses archives with files outside their folder, keeps a copy of what it replaces, puts the new one in, restarts the service, asks whether it works and puts the old one back if it does not.
- The server and Studio are put in a new release folder made from the current one with hard links (it costs nothing), `current` points to it once it is ready, and the previous one stays for a rollback; the dependencies are installed again only when their lock file changed.
- The operating system: the list of what can be upgraded, the upgrade with the progress apt reports, whether it needs a reboot, and the reboot.
- A root console, off unless ARMOR_MAINT_CONSOLE=1 is set on purpose: one command at a time, a time limit, the folder remembered, the output bounded and followed, and a way to stop it.
- Everything that changes the machine runs one at a time, as a job with steps, a percentage and a log that can be followed; the last operations are kept.
- `package_component.py` packs each program the way the helper installs it and publishes it as the release of its repository, with the hash next to it, and refuses a release title that talks about the process.
- `install_cm5.sh --with-maintenance` installs the helper with its own unit, socket and token; `test_maintenance_agent.sh` runs its tests (updates, hash, rollback, apt progress, console, socket).
- Versions of four components are understood by the comparison (0.8.0 is 0.8.0.0).

## [0.4.7] - Pinned proxy image

- The proxy image is pinned to caddy:2.9, and build leftovers are ignored by git.

## [0.4.6] - The Docker deployment reaches the nodes; the broker's rules know the alarm nodes

- **The nodes can reach the broker in the Docker deployment:** the broker is on the edge network as well as the core one and publishes its port (`ARMOR_MQTT_BIND`, loopback by default; the address of the field network's interface for the nodes). The server is on the edge network too, so it reaches Telegram, the webhook, the cameras of the LAN, the releases of GitHub for the nodes' updates and the router it inspects (the core network alone was internal and none of that could work). `docs/DEPLOYMENT_BOUNDARY.md` says so.
- **`mosquitto/acl.example` is up to date:** the server reads `armor/alarm/#`, and there are blocks for solar nodes, for the relays of electrical and alarm nodes, and the note that a disarm from the server asks for a PIN.
- **`mqtt_identity.sh alarm-relays NODE on|off`** (like `electrical-relays`): the siren relay and the others of an alarm node are devices of the device layer and were mute to the broker. Tested. The admin agent can create an `alarm-node` account (Studio could not before).

## [0.4.5] - The identity of an alarm node and the switch for its commands

- **`mqtt_identity.sh add alarm-node ID`:** the identity of an ARMOR-NODE-ALARM node, which writes `armor/alarm/ID/state` and `armor/alarm/ID/result` and nothing else and reads nothing.
- **`mqtt_identity.sh alarm-commands ID on|off`:** the only thing that lets the server arm and disarm an alarm node: the node may read its command topic and the server may write it. Off by default and for that node only; idempotent; the previous ACL is kept as `acl.before-alarm-commands`. Removing the node takes the server's line with it.
- **The server's identity** now reads `armor/alarm/#` on a new install and, once, on an existing one.
- **Tests:** `test_mqtt_identity.sh` covers the alarm node's own topics, the two lines, a second `on`, a node that does not exist, a bad state, a bad id, `off` and `remove`.
- **`mosquitto/acl.example` describes the alarm nodes** (their own topics, and the two lines that must both exist for the server to arm or disarm a panel, with the three independent switches) **and Home Assistant** (read access to what the nodes publish and to its discovery topics, and the server's right to write them).

## [0.4.4] - The relays of an electrical node can be made reachable from the broker

- **`mqtt_identity.sh electrical-relays ID on|off`:** the only thing that lets an electrical node write its relays' states and read their commands (`topic readwrite armor/device/<node>/#` in the node's own block), so the relays can be devices of the house that the server switches. Off by default and not part of any install; idempotent, it keeps the previous list as `acl.before-relays`, and `off` takes only that line away from the node's own block (before 0.5.3 it took it from every block that had it). The node also needs `remote.relays` on in its panel, and Studio a device with the connection *ARMOR node* and the name `<node>/<relay>`. Tested in `test_mqtt_identity.sh`: nothing is reachable before the `on`, one node's `on` reaches no other node, twice writes the line once, a bad node or state changes nothing, and `off` leaves the node's other topics and the server's rules alone.

## [0.4.3] - The administration agent can pause and resume a service

- `armor_admin_agent.py`: two new actions, `pause` (`systemctl kill --signal=SIGSTOP --kill-whom=main`) and `resume` (`SIGCONT`), which freeze a program and let it go on without losing anything; the server and Studio are refused (`cannot_pause`), since a paused console could not be used to resume itself. The list of services says which are `paused`. The voice service's description says fifteen commands. Tests cover both actions and the refusal.

## [0.4.2] - The bench deployment can install the daily backup

- `deploy_cm5.sh --with-backup` passes the option on (it did not exist there) and now carries `backup_data.sh` and `restore_data.sh` in the release: the installer failed with `cannot stat backup_data.sh` as soon as the backup was asked for through the deployment script. Run on the CM5 bench: the timer is armed for every day and a first encrypted, checksummed copy of the data was made and listed.
- The code of the voice and observation services is now left readable by everyone (`u=rwX,go=rX`) after it is copied: an archive made on Windows can arrive with mode 600 and the services, which run as their own user, could not import their own package (`No module named armor_voice_ai.service`).

## [0.4.1] - A second install keeps the HTTPS it found

- `install_cm5.sh` used to rewrite the network settings with `http://` addresses and check the health of the services over plain HTTP, so running it again on an installation that already served HTTPS dropped the certificate lines and then failed its own check. It now keeps `TLS_CERT_PATH`, `TLS_KEY_PATH` and `ARMOR_COOKIE_SECURE` when they are there, writes the `https://` addresses and checks the health over HTTPS (the certificate is not verified against the loopback address). The observation service still asks the server over `http://127.0.0.1`: on an HTTPS installation it has to be pointed at the certificate's host name by hand.
- The voice option's help says fifteen commands instead of four.

## [0.4.0] - The observation service on the bench

- **`install_cm5.sh --with-ai`** (and `deploy_cm5.sh --with-ai`, which carries the package): installs ARMOR-SERVER-AI as the unit `armor-server-ai`, as the service user with the same hardening as the others, its code belonging to root. One token, made once and kept in `armor.ai.env`, shared by the unit and the server (which loads it and opens only the four `/api/v1/ai` routes with it). An install that has it keeps it; the admin agent lists the unit.

## [0.3.9] - The voice gateway on the bench

- **`install_cm5.sh --with-voice`** (and `deploy_cm5.sh --with-voice`, which carries the package): installs ARMOR-VOICE-AI as the unit `armor-voice`, on `127.0.0.1:18090` only, running as the service user with the same hardening as the others; its code belongs to root. Two secrets in two files, made once and kept: `armor.voice.env` (the token the server uses to ask it, which the server unit loads together with `ARMOR_VOICE_URL`) and `armor.voice.secret` (the key that signs the confirmations, which only the gateway loads). An install that has it keeps it. The admin agent lists the unit, so Studio can start, stop and restart it.

## [0.3.8] - deploy_cm5.sh can install the admin agent

- **Real bug found when installing it on the bench:** the deployment archive did not carry `armor_admin_agent.py`, so `--with-admin` stopped with *cannot stat* after copying the release. The archive now includes it.

- **`deploy_cm5.sh --with-admin`** is passed on to the installer, so the admin agent can be installed from the computer that has the source in the same step as a release. Once installed the installer remembers it and keeps it in later deployments; the unit is enabled and starts at every boot.

## [0.3.7] - An admin agent, so Studio can restart services and add MQTT accounts

- **`scripts/armor_admin_agent.py` and `install_cm5.sh --with-admin`:** the server runs as an unprivileged user with no sudo, on purpose; this small separate program, as root, is the only privileged part. It listens on a Unix socket that only the group `armor` can open (and wants a token from a file only root and that group read) and can do only a closed list of things: start, stop, restart or reload the A.R.M.O.R. units; read and write five settings files at fixed paths (size limit, format check, a copy of the old file kept); and make or remove broker accounts by running `mqtt_identity.sh`. Its own files belong to root and cannot be changed by the service user. `scripts/test_admin_agent.sh` tests it with a temporary prefix and stand-ins for systemctl and the identity script.

## [0.3.6] - mqtt_identity.sh's own fix did not fix the real owner

- **`passwd`/`acl` ended up `root:root` the first time anyone added or removed an identity, crashing the broker in a restart loop:** `mosquitto_passwd`/the script's own ACL edits create a new file and do not preserve the previous owner, so each operation's own `chown` was the only thing keeping it readable by the `armor` user the service runs as. That chown set `armor:armor` - `mosquitto_passwd` itself warns this is wrong ("File owner is not root. Future versions will refuse to load this file") and the broker still starts today only because current versions tolerate it. Found on a real test bench: 300+ silent restarts, nobody noticed until MQTT was reported as "not active". Both files are now `root:armor 0640` everywhere they are touched (install_cm5.sh's first install, and all four places mqtt_identity.sh rewrites them), matching what mosquitto_passwd itself expects.

## [0.3.5] - A backup existed, but nothing ever ran it

- **`install_cm5.sh --with-backup`:** `scripts/backup_data.sh` (encrypted, self-verifying) had no schedule behind it - without a cron job or systemd timer set up by hand, a test bench had no actual backup happening at all. The flag now installs the script under `/opt/armor/bin`, generates its own random passphrase file (kept across upgrades, like the other secrets), and enables a daily `armor-backup.timer` (random delay up to 30 minutes, catches up if the machine was off at the scheduled time). Off by default, kept on upgrade once enabled, same pattern as `--with-mqtt`.

## [0.3.4]

- A GitHub Actions CI baseline (`.github/workflows/ci.yml`): validates the manifest, the version, CHANGELOG.md's heading, the seven README translations' structure and its own local Markdown links, then runs this project's real build/test through `tools/armor_project_tool.py build-test .` (vendored from ARMOR-COMMON, alongside `tools/armor_ci_validate.py` and `tools/_armor_readme_parity.py`, which do the manifest/docs checking).

## [0.3.3] - The network nodes

- `mqtt_identity.sh add network-node ID`: the identity of an ARMOR-NETWORK node, which writes `armor/network/ID/state` and nothing else and reads nothing; `remove` knows it. The broker's rules for the server (`install_cm5.sh`, on a new install and, once, on an existing one, and `mosquitto/acl.example`) let it read `armor/network/#`. `scripts/test_mqtt_identity.sh` checks the identity and its removal.

## [0.3.2] - The switch of an electrical node is not reachable until it is turned on

- `mqtt_identity.sh add electrical-node ID` now gives the node `armor/electrical/ID/state` and `.../result` (not the whole `ID/#`) and it still reads nothing.
- **`mqtt_identity.sh electrical-switching ID on|off`:** the only thing that writes the two lines that make a node's switch reachable, the node may read `armor/electrical/ID/command` and the server may write it; without both the broker itself refuses a command, whatever the server says. Idempotent, keeps `acl.before-switching`, and `off` takes both away. It is in no install.
- **A fix:** `remove` did not know `electrical-node-*` identities, so one could never be removed; it does now, and takes the server's command line for that node with it.
- `scripts/test_mqtt_identity.sh` (in `check_all.sh`) runs the script against a stand-in broker directory: nothing is reachable by default, `on` reaches only that node, is idempotent, `off` and `remove` take it all away, and bad input changes nothing.

## [0.3.1] - The server may read the electrical nodes

- **A fix found in review:** the broker's ACL for `armor-server` (written by `install_cm5.sh` on a new install and added, once, on an existing one) lets it read `armor/electrical/#` next to `armor/solar/#`. Without it the broker refused the server's subscription to the electrical nodes' messages, so nothing an electrical node published would have reached Studio. `mosquitto/acl.example` now shows the server's rules for the info, solar and electrical topics too.

## [0.3.0] - A host firewall for the core machine

- **`scripts/firewall_core.sh`** turns the network design into rules for the machine that runs the server, the broker and Studio: the broker's port is reachable only from the **field** network (`--field`, required) and from the machine itself, and, when `--clients` is given, the server's and Studio's ports only from the **clients'** network. The rules live in one table of their own (`inet armor_core`) that mentions only A.R.M.O.R.'s ports and has an *accept* policy: SSH, another project's ports and everything else are left as they were. The ports are the ones `install_cm5.sh` uses and can be changed.
- **A mistake cannot shut you out:** `apply --rollback-after 120` removes the rules again after that many seconds unless `confirm` is run; `apply --persist` loads them at every boot; `revert` removes the table and the boot unit; `print` and `check` change nothing. Networks, ports and names are validated (IPv4 only, no shell text gets through).
- **`scripts/test_firewall.sh`** (36 checks): the rules printed for the standard case, without clients, with other ports and a trusted interface and several networks; that no rule sets a drop policy or mentions another port; and every refusal (a missing field network, a bad network, a bad port, two services on one port, a tampered interface name, an unknown option). `nft -c` also checks the syntax when nft is installed (it is not on the development machine, so that step was skipped).
- **Not done:** loading the rules on the CM5 (Monday's bench), and the VLANs themselves, which are the router's and the switch's job. The rules act on the machine's input, so they cover services installed natively (`install_cm5.sh`); a port that Docker publishes is forwarded, not input, and stays on loopback behind Caddy as `docker-compose.yml` has it.
- `mqtt_identity.sh add electrical-node ID`: the identity of an ARMOR-NODE-ELECTRICAL node, which writes `armor/electrical/ID/#` and nothing else and reads nothing.

## [0.2.9] - An identity for the solar nodes

- `mqtt_identity.sh add solar-node <id>` makes the broker identity of an ARMOR-NODE-SOLAR node (`solar-node-<id>`): it may write `armor/solar/<id>/#` and nothing else, and it reads nothing. `remove` knows the new kind.

## [0.2.8] - A plainer rule for the install prefix

- `install_cm5.sh` accepts as `--prefix` only one directory directly under `/opt` (before it refused a list of names), and still refuses an existing directory that is not an A.R.M.O.R. install. The usage lines in the scripts and the bench guide use placeholders for the account and key names.

## [0.2.7] - The server may read the nodes' information and the solar topic

- The broker's access list for the server (`install_cm5.sh`, and `mqtt_identity.sh` when it makes one) lets it read `armor/node/+/info` (it could not, so a node's panel address never arrived over MQTT) and `armor/solar/#`; an installation made earlier gets both on the next run.

## [0.2.6] - Broker access for the node's panel information and pins

- `mqtt_identity.sh add node` now also lets a node write `armor/node/<id>/info` (where its panel is) next to its telemetry and health. `mqtt_identity.sh upgrade-node <id>` adds that and `armor/device/<id>/#` (the pins the node lends to the server) to a node created earlier, idempotently, keeping the previous ACL as `acl.before-upgrade`. The ACL example shows both.

## [0.2.5] - Another way in: a public address behind a router

- `install_cm5.sh --also-reach http://PUBLIC:2601=http://PUBLIC:2600` (repeatable) adds a second Studio address and server address to the ones the browser is allowed to use: the server's list of allowed origins and Studio's policy get both. The pairs are remembered in `armor.reach` and kept by the next installs; `--forget-reach` drops them. The address is checked before anything is written.
- `deploy_cm5.sh` passes `--also-reach` and `--forget-reach` on, and has `--port` (the SSH port, for a router that forwards a public port to it) and `--public-host` (the address the browser uses, when it is not the one the deploy connects to; before, both were the same).
- The bench guide says how to reach the installation from the Internet, and that this is plain HTTP: the password crosses the Internet in clear unless the TLS profile or a VPN is in front.

## [0.2.4] - MQTT access for devices

- The broker's rules let the server listen on and command the topics under `armor/device/`; an install made before devices existed gets the rule added on the next `install_cm5.sh --with-mqtt` run.
- `scripts/mqtt_identity.sh add device NAME` gives one smart device access to its own topics only (`armor/device/NAME/#`); `add bridge NAME` gives a bridge (Zigbee2MQTT with `base_topic` set to `armor/device`, a Shelly gateway) all of `armor/device/#`. `remove` accepts both.

## [0.2.3] - FFmpeg on the bench and a Compose that was run

- The installer points the server at FFmpeg when it is installed. `scripts/test_compose.sh` builds and runs the Compose topology (broker, server, Studio and the TLS profile) with 12 checks; it found and fixed three faults.

## [0.2.2] - A.R.M.O.R.'s own MQTT broker on the bench

- **Compose run for real** (Docker Engine in WSL, `scripts/test_compose.sh`, 12 checks) and three faults fixed that a YAML check could not see: the broker could not start with every capability dropped (it needs `CHOWN`, `SETUID`, `SETGID` to drop to its own user), it could not read its password and ACL files (they are now world-readable on purpose: a salted hash and an access list), and Caddy could not even execute with all capabilities dropped (it needs `NET_BIND_SERVICE`). The TLS certificate is now issued for `ARMOR_TLS_HOST` because a hostless site cannot answer a request by IP address.
- `install_cm5.sh --with-mqtt` runs Mosquitto as a third systemd unit (`armor-mosquitto`) on its own port (18883), with its own passwords and ACL, never the system broker and never the standard port 1883 that other software may use. An upgrade keeps an existing broker.
- `scripts/mqtt_identity.sh` adds or removes a field-node or alarm-consumer identity with the least privilege each needs, printing the generated password once.
- The installer points the server at FFmpeg when it is installed (live video, captures and recordings; the server unit gets more memory then) and says so when it is not.
- Verified on a real CM5: anonymous connections are refused, a node's telemetry reaches the server over MQTT and raises an alert, and the alarm is delivered to a consumer on `armor/server/alert`.

## [0.2.1] - Backup, restore and TLS

- `scripts/backup_data.sh` and `restore_data.sh`: AES-256 encrypted, verified and checksummed backups of the server data; restore never overwrites existing data. `scripts/test_backup.sh` covers the round trip, a wrong passphrase, a damaged archive and restoring over existing data.
- Compose: optional `tls` profile (Caddy with a local certificate authority), alarm variables for the server, and an ACL rule for `armor/server/alert`.
- [BACKUP_AND_TLS](docs/BACKUP_AND_TLS.md) documents what is worth backing up, that the camera key is not in the data directory, and how to enable TLS.
- Corrected the README: the Compose topology is written but has not been validated with Docker here (none is installed on the development PC) nor run.

## [0.2.0]

- Isolated CM5 test bench: deploy and install scripts with their own user, directory, ports and limits.
- Hardened Compose topology with an authenticated broker, secrets generation and required-env check.

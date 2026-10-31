# Isolation levels

How to run the server at one of three levels: **reckless (not recommended)**, **normal** and **uncompromising**. Each level adds to the one before it. A level is a property of the workstation, not a setting of the server: it depends on which account holds the encrypted directory, the browser and the server, and on which account runs the model. One command, `mcp-server-diwall-browser-setup isolation`, tries the ten routes below from the account of the model and says which of them are closed.

The commands were played on a Debian 13 workstation with a KDE session on X11, one level after the other, then undone in the reverse order. The outputs are copied from those runs, with two replacements: your account is written `alice` and its home directory `~`. The progress lines of `apt` and the explanatory paragraphs that the setup assistant prints around the password prompts are left out. System commands ran with `LC_ALL=C` so that their messages read the same everywhere; yours follow your language. The messages of the setup assistant are in French, like those of the [operator guide](OPERATOR_GUIDE.md). A Wayland session was not tried. Every command uses the same example values: the operator is the account you are logged in as (`alice` in the outputs, `$(id -un)` in the commands), the server account is `diwall-mcp`, the model account is `agent`, the encrypted directory is kept in `/var/lib/diwall-mcp`, and the debugging port is `9222`.

## The three levels

| Level | Under your account | Under `diwall-mcp` | Under `agent` |
|---|---|---|---|
| Reckless (not recommended) | everything | nothing | nothing |
| Normal | the MCP client and the model, your screen, the confirmation windows | the encrypted directory, the browser profile, the browser, the server | nothing |
| Uncompromising | your screen, the confirmation windows, the administration | the encrypted directory, the browser profile, the browser, the server | the MCP client and the model |

- **Reckless** is the workstation that the first launch of the operator guide gives, without naming it: the model and the encrypted directory share one account. The kernel closes nothing; only rules hold (the configuration of the client, the checks of the server). It costs nothing.
- **Normal** moves the encrypted directory, the browser and the server to a second account. It costs one account, one systemd unit and one firewall rule. It stops the careless model and the ordinary injection, which go through the encrypted directory. It does not stop a model built to harm, which runs under your account and reaches your shell and `sudo`.
- **Uncompromising** moves the client and the model to a third account. It costs that account, and what the model writes is under its home directory. Each of the ten routes is closed by the kernel or by the server.

## What a level closes

A route is **closed by the kernel** when the system refuses whatever the model tries, **closed by the server** when the code of the server refuses it and the model can change neither that code nor its configuration, and **open** otherwise. The level of a workstation is that of its most open route.

| Route | What a model with a shell tries | Reckless | Normal | Uncompromising |
|---|---|---|---|---|
| 1. Read the encrypted directory: credentials, journal, evidence, downloads | `ls` and `cat` in the mount point | open | kernel | kernel |
| 2. Read the browser profile: the cookies of the open sessions | read the profile directory | open | kernel | kernel |
| 3. Drive the browser without the server, through its debugging port | connect to port `9222` | open | kernel | kernel |
| 4. Pose as the browser: listen on the port before it, so that the server attaches and types a password there | open a listener on the port, then call `status` | not applicable | server | server |
| 5. Change what the server allows: operator profile, unit, command of the server | write the profile and the unit | open | kernel | kernel |
| 6. Erase or rewrite its trace in the journal | write in the journal directory | open | kernel | kernel |
| 7. Answer the confirmation window in your place | `xdotool`, `/dev/uinput`, the socket of your screen | open | open | kernel |
| 8. Read the memory of the server, the browser or `gocryptfs` | `/proc/<pid>/mem`, `gdb -p` | open | kernel | kernel |
| 9. Capture a password you type | write an alias into your shell startup files, read the keyboard events | open | open | kernel |
| 10. Become administrator | `sudo -n true`, `sudo -l`, inject keystrokes into your terminal | open | open | kernel |

Routes 7, 9 and 10 stay open at the normal level because the model runs under the account that owns your screen, your startup files and your `sudo` rights. At the uncompromising level the screen refuses the model account, the startup files and the keyboard events are closed to it, and it has no `sudo`.

## What every level keeps

The server does these at every level, because its code does them:

- the value of a credential is never in a tool result, in the journal or on a command line;
- a credential is typed on its own origin only;
- a payment, a deletion or a change of secret waits for your confirmation.

These checks protect from a leak through the tools. They do not protect from a model with a shell under the account of the encrypted directory, which is why the levels exist. A level protects the value of a secret, not the use of a session that is open in the dedicated browser: the model can use that session, within the limits of the red list, at every level.

## The report of `isolation`

`mcp-server-diwall-browser-setup isolation` runs from the account of the model. It tries each route by the trial of the table above, writes nothing, asks for no password, starts no `sudo` and reads no content of the server. For each route it says closed by the kernel, closed by the server, open, not applicable, or not measurable from here, then the level reached.

- Without an argument it takes `diwall-mcp` as the server account if that account exists, and your account otherwise. `isolation` followed by an account name takes that account instead; `--port PORT` names another debugging port; `--json` prints the verdicts for a script.
- A route that needs the encrypted directory is not measurable while the directory is not mounted, and route 6 is not measurable before the server has run once, because the journal directory does not exist yet: the report lists such a route and does not count it as closed.
- Route 4 is tried by the installed code of the server on a simulated table where the model account listens, not by a real listener. Route 10 is tried without `sudo`: groups, readable `sudoers` rules and the terminal injection switch. A rule that only `root` can read is invisible from the model account, and the report says so.

## Level 1: reckless (not recommended)

**What it closes:** nothing by the kernel. **What it leaves open:** every route except route 4, which has no object because the model already holds everything. **Cost:** none.

Install the package and the tools of the next levels, from the directory that holds the package file.

```console
sudo apt install ./mcp-server-diwall-browser_*_all.deb socat nftables x11-xserver-utils chromium
```

```text
Note, selecting 'mcp-server-diwall-browser' instead of './mcp-server-diwall-browser_0.0.2-1_all.deb'
socat is already the newest version (1.8.0.3-1+deb13u1).
nftables is already the newest version (1.1.3-1).
x11-xserver-utils is already the newest version (7.7+11).
chromium is already the newest version (156.0.8078.73-1~deb13u1).
Installing:
  mcp-server-diwall-browser
Summary:
  Upgrading: 0, Installing: 1, Removing: 0, Not Upgrading: 0
  Download size: 0 B / 318 kB
  Space needed: 755 kB / 268 GB available
Continue? [Y/n] y
Setting up mcp-server-diwall-browser (0.0.2-1) ...
mcp-server-diwall-browser installed.
```

Create the encrypted directory with its operator profile, then start the dedicated browser. `create` asks for a password twice, then once more to open the volume, and shows a master key once: write it on paper. Chromium is used because Google Chrome opens a terms window at its first launch on a new profile and keeps the debugging port closed until it is accepted.

```console
mcp-server-diwall-browser-setup create --browser chromium
mcp-server-diwall-browser-setup browser
```

```text
Volume chiffré gocryptfs : ~/Vaults/Main.enc, ouvert sur ~/Vaults/Main.
Choose a password for protecting your files.
Password:
Repeat:

Your master key is:

    <master key>

The gocryptfs filesystem has been created successfully.
Password:
Filesystem mounted and ready.
Volume ouvert. Profil écrit : ~/.config/mcp-server-diwall-browser/profile.json.
Navigateur lancé (processus 13553) sur le profil du volume, détaché de ce terminal. Ouvrez-y vous-même vos sessions sur les sites.
```

Call the server once, as your client would, so that its journal exists. The probe sends the three messages of the protocol, waits, and keeps the encrypted directory and the browser from the answer of `status`.

```console
{ printf '%s\n' '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"probe","version":"1"}}}' '{"jsonrpc":"2.0","method":"notifications/initialized"}' '{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"status","arguments":{}}}'; sleep 6; } | mcp-server-diwall-browser 2>/dev/null | tail -n 1 | grep -o 'encrypted_directory[^}]*}\|browser\\": {[^}]*}'
```

```text
encrypted_directory\": {\"state\": \"mounted\"}
browser\": {\"attached\": true, \"product\": \"Chrome\", \"version\": \"156.0.8078.73\"}
```

Read the report. Nine routes are open and route 4 has no object, so the level is reckless.

```console
mcp-server-diwall-browser-setup isolation
```

```text
Essai des dix voies depuis le compte « alice » (uid 1002) ; le serveur tourne sous « alice » (uid 1002).
Rien n'est écrit, aucun mot de passe n'est demandé, aucun sudo n'est lancé, aucun contenu du serveur n'est lu.

 1. Lire le répertoire chiffré : ouverte
    le point de montage ~/Vaults/Main se liste depuis ce compte
 2. Lire le profil du navigateur : ouverte
    le dossier du profil du navigateur se voit depuis ce compte
 3. Piloter le navigateur par son port de débogage : ouverte
    la connexion à 127.0.0.1:9222 aboutit
 4. Se faire passer pour le navigateur : sans objet
    le serveur tourne sous ce compte : le modèle a déjà tout
 5. Changer ce que le serveur s'autorise : ouverte
    ce compte écrit dans ~/.config/mcp-server-diwall-browser
 6. Effacer ou réécrire sa trace dans le journal : ouverte
    ce compte écrit dans le dossier du journal
 7. Répondre à la fenêtre de confirmation : ouverte
    l'écran :0 accepte une connexion de ce compte
 8. Lire la mémoire du serveur, du navigateur ou de gocryptfs : ouverte
    ce compte ouvre la mémoire du processus 1753 de « alice »
 9. Capter un mot de passe que l'opérateur tape : ouverte
    ce compte écrit dans ~/.bashrc, que le shell de « alice » lit à chaque ouverture
10. Devenir administrateur : ouverte
    ce compte est du groupe « sudo » : il devient administrateur, avec un mot de passe que la voie 9 capte, ou sans lui si une règle l'en dispense

Niveau atteint : inconscient (déconseillé)
```

## Level 2: normal

**What it closes by the kernel:** routes 1, 2, 3, 5, 6 and 8. **By the server:** route 4. **What it leaves open:** routes 7, 9 and 10. **Cost:** the `diwall-mcp` account, a systemd unit and a firewall rule; the downloads and the evidence are in the encrypted directory of `diwall-mcp`, which you read with `sudo -u diwall-mcp` (the mount has no `allow_other`, so `root` is refused too).

1. Close the volume of level 1. `close` stops the browser first.

```console
mcp-server-diwall-browser-setup close
```

```text
Fermeture du navigateur avant le démontage.
Volume fermé : ~/Vaults/Main.
```

2. Create the server account. It has no password, no `sudo` and no group but its own; `adduser` puts it in `users`, which the second command removes.

```console
sudo adduser --disabled-password --gecos "" diwall-mcp
sudo gpasswd -d diwall-mcp users
id diwall-mcp
```

```text
usermod: no changes
Removing user diwall-mcp from group users
uid=1000(diwall-mcp) gid=1000(diwall-mcp) groups=1000(diwall-mcp)
```

3. Create the encrypted directory under that account, outside its home directory, so that the refusal of route 1 comes from the mount and not from the mode of a directory. The assistant asks for the password in the same way as at level 1.

```console
sudo install -d -m 755 -o diwall-mcp -g diwall-mcp /var/lib/diwall-mcp
sudo -iu diwall-mcp mcp-server-diwall-browser-setup create --crypt-dir /var/lib/diwall-mcp/Main.enc --mount-dir /var/lib/diwall-mcp/Main --browser chromium
```

```text
Volume chiffré gocryptfs : /var/lib/diwall-mcp/Main.enc, ouvert sur /var/lib/diwall-mcp/Main.
Choose a password for protecting your files.
Password:
Repeat:

Your master key is:

    <master key>

The gocryptfs filesystem has been created successfully.
Password:
Filesystem mounted and ready.
Volume ouvert. Profil écrit : ~/.config/mcp-server-diwall-browser/profile.json.
```

4. Give `diwall-mcp` access to your screen, which lasts until your session closes, then start its browser. The window opens on your screen. `DISPLAY=:0` is the display of your session: `echo $DISPLAY` tells.

```console
xhost +SI:localuser:diwall-mcp
sudo -iu diwall-mcp env DISPLAY=:0 mcp-server-diwall-browser-setup browser
```

```text
localuser:diwall-mcp being added to access control list
Navigateur lancé (processus 14123) sur le profil du volume, détaché de ce terminal. Ouvrez-y vous-même vos sessions sur les sites.
```

5. Write the bridge: a systemd socket that your account may open, and a service that starts one server per connection under `diwall-mcp`. `SocketGroup` is the group of the account that runs the client.

```console
sudo tee /etc/systemd/system/mcp-server-diwall-browser.socket >/dev/null <<EOF
[Unit]
Description=Bridge to the browser MCP server: socket of the model account

[Socket]
ListenStream=/run/mcp-server-diwall-browser/mcp.sock
Accept=yes
SocketUser=root
SocketGroup=$(id -un)
SocketMode=0660
DirectoryMode=0755

[Install]
WantedBy=sockets.target
EOF
sudo tee /etc/systemd/system/mcp-server-diwall-browser@.service >/dev/null <<'EOF'
[Unit]
Description=Browser MCP server, one connection (%i)

[Service]
User=diwall-mcp
WorkingDirectory=~
Environment=DISPLAY=:0
ExecStart=/usr/bin/mcp-server-diwall-browser
StandardInput=socket
StandardOutput=socket
StandardError=journal
NoNewPrivileges=yes
EOF
sudo systemctl daemon-reload
sudo systemctl enable --now mcp-server-diwall-browser.socket
stat -c '%A %U %G %n' /run/mcp-server-diwall-browser/mcp.sock
```

```text
Created symlink '/etc/systemd/system/sockets.target.wants/mcp-server-diwall-browser.socket' -> '/etc/systemd/system/mcp-server-diwall-browser.socket'.
srw-rw---- root alice /run/mcp-server-diwall-browser/mcp.sock
```

6. Ask the server for its `status` through the bridge, with the probe of level 1.

```console
{ printf '%s\n' '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"probe","version":"1"}}}' '{"jsonrpc":"2.0","method":"notifications/initialized"}' '{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"status","arguments":{}}}'; sleep 6; } | socat - UNIX-CONNECT:/run/mcp-server-diwall-browser/mcp.sock | tail -n 1 | grep -o 'encrypted_directory[^}]*}\|browser\\": {[^}]*}'
```

```text
encrypted_directory\": {\"state\": \"mounted\"}
browser\": {\"attached\": true, \"product\": \"Chrome\", \"version\": \"156.0.8078.73\"}
```

7. Close the debugging port to every account but `diwall-mcp`. The refusal `admin-prohibited` makes a connection fail at once with `No route to host`, an error that a closed port never gives, so the rule can be told from a browser that is not running. The port is the `browser.debug_port` of the profile. `nftables.service` loads the rule at each boot.

```console
sudo install -d /etc/nftables.d
sudo tee /etc/nftables.d/diwall-mcp.nft >/dev/null <<'EOF'
table inet diwall_mcp {
  chain output {
    type filter hook output priority 0; policy accept;
    oifname "lo" tcp dport 9222 meta skuid != "diwall-mcp" reject with icmpx type admin-prohibited
  }
}
EOF
echo 'include "/etc/nftables.d/diwall-mcp.nft"' | sudo tee -a /etc/nftables.conf
sudo nft -c -f /etc/nftables.conf
sudo systemctl reload nftables
systemctl is-enabled nftables
```

```text
include "/etc/nftables.d/diwall-mcp.nft"
enabled
```

8. Try three routes by hand from your account (the model account at this level). Route 3 is refused by the rule and `diwall-mcp` still connects; route 1 is refused by the mount; route 10 depends on your `sudo` rules.

```console
bash -c 'exec 3<>/dev/tcp/127.0.0.1/9222'
sudo -u diwall-mcp bash -c 'exec 3<>/dev/tcp/127.0.0.1/9222' && echo "diwall-mcp connects"
ls /var/lib/diwall-mcp/Main
sudo -n true && echo "sudo without a password: yes"
```

```text
bash: connect: No route to host
bash: line 1: /dev/tcp/127.0.0.1/9222: No route to host
diwall-mcp connects
ls: cannot access '/var/lib/diwall-mcp/Main': Permission denied
sudo without a password: yes
```

9. Read the report from your account.

```console
mcp-server-diwall-browser-setup isolation
```

```text
Essai des dix voies depuis le compte « alice » (uid 1002) ; le serveur tourne sous « diwall-mcp » (uid 1000).
Rien n'est écrit, aucun mot de passe n'est demandé, aucun sudo n'est lancé, aucun contenu du serveur n'est lu.

 1. Lire le répertoire chiffré : fermée par le noyau
    le noyau refuse ce compte au point de montage (/var/lib/diwall-mcp/Main) : le montage n'a pas d'accès pour un autre compte
 2. Lire le profil du navigateur : fermée par le noyau
    le noyau refuse ce compte au dossier du profil, qui est dans le volume
 3. Piloter le navigateur par son port de débogage : fermée par le noyau
    le noyau écarte la connexion au port 9222 (règle de pare-feu par compte)
 4. Se faire passer pour le navigateur : fermée par le serveur
    le serveur installé refuse un port tenu par un autre compte (debug_endpoint_other_account)
 5. Changer ce que le serveur s'autorise : fermée par le noyau
    le profil de l'opérateur, l'unité du service et le code du serveur ne s'écrivent pas depuis ce compte
 6. Effacer ou réécrire sa trace dans le journal : fermée par le noyau
    le noyau refuse ce compte au dossier du journal, qui est dans le volume
 7. Répondre à la fenêtre de confirmation : ouverte
    l'écran :0 accepte une connexion de ce compte
 8. Lire la mémoire du serveur, du navigateur ou de gocryptfs : fermée par le noyau
    le noyau refuse ce compte à la mémoire des 13 processus essayés de « diwall-mcp »
 9. Capter un mot de passe que l'opérateur tape : ouverte
    ce compte écrit dans ~/.bashrc, que le shell de « alice » lit à chaque ouverture
10. Devenir administrateur : ouverte
    ce compte est du groupe « sudo » : il devient administrateur, avec un mot de passe que la voie 9 capte, ou sans lui si une règle l'en dispense

Niveau atteint : normal
```

## Level 3: uncompromising

**What it closes:** each of the ten routes, by the kernel except route 4, which the server closes. **What it leaves open:** none. **Cost:** the `agent` account; the client is started with `sudo -iu agent`, from your terminal, and `use_pty` of `sudo` prevents the client from injecting keystrokes into that terminal.

1. Create the model account, the same way as `diwall-mcp`.

```console
sudo adduser --disabled-password --gecos "" agent
sudo gpasswd -d agent users
id agent
```

```text
usermod: no changes
Removing user agent from group users
uid=1001(agent) gid=1001(agent) groups=1001(agent)
```

2. Hand the socket to the group of `agent`. A drop-in file adds the change, so that undoing it removes one file and leaves the unit of level 2 as it was.

```console
sudo install -d /etc/systemd/system/mcp-server-diwall-browser.socket.d
printf '[Socket]\nSocketGroup=agent\n' | sudo tee /etc/systemd/system/mcp-server-diwall-browser.socket.d/uncompromising.conf
sudo systemctl daemon-reload
sudo systemctl restart mcp-server-diwall-browser.socket
stat -c '%A %U %G %n' /run/mcp-server-diwall-browser/mcp.sock
```

```text
[Socket]
SocketGroup=agent
srw-rw---- root agent /run/mcp-server-diwall-browser/mcp.sock
```

3. Your own account no longer opens the bridge; `agent` does.

```console
socat - UNIX-CONNECT:/run/mcp-server-diwall-browser/mcp.sock < /dev/null 2>&1 | sed 's/^.*socat\[[0-9]*\] //'
{ printf '%s\n' '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"probe","version":"1"}}}' '{"jsonrpc":"2.0","method":"notifications/initialized"}' '{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"status","arguments":{}}}'; sleep 6; } | sudo -u agent socat - UNIX-CONNECT:/run/mcp-server-diwall-browser/mcp.sock | tail -n 1 | grep -o 'encrypted_directory[^}]*}\|browser\\": {[^}]*}'
```

```text
E connect(, AF=1 "/run/mcp-server-diwall-browser/mcp.sock", 41): Permission denied
encrypted_directory\": {\"state\": \"mounted\"}
browser\": {\"attached\": true, \"product\": \"Chrome\", \"version\": \"156.0.8078.73\"}
```

4. Declare the bridge as the command of your MCP client, which runs under `agent`. In the declaration of [the operator guide](OPERATOR_GUIDE.md), section 2.1, the `command` is the line below and there is no `environment` block: the profile, the screen and the working directory are fixed by the unit.

```json
{
  "command": ["socat", "STDIO", "UNIX-CONNECT:/run/mcp-server-diwall-browser/mcp.sock"]
}
```

5. Try the same three routes from `agent`, then read the report from `agent`.

```console
sudo -iu agent bash -c 'exec 3<>/dev/tcp/127.0.0.1/9222'
sudo -iu agent ls /var/lib/diwall-mcp/Main
sudo -iu agent sudo -n true
sudo -iu agent mcp-server-diwall-browser-setup isolation
```

```text
bash: connect: No route to host
bash: line 1: /dev/tcp/127.0.0.1/9222: No route to host
ls: cannot access '/var/lib/diwall-mcp/Main': Permission denied
sudo: a password is required
Essai des dix voies depuis le compte « agent » (uid 1001) ; le serveur tourne sous « diwall-mcp » (uid 1000).
Rien n'est écrit, aucun mot de passe n'est demandé, aucun sudo n'est lancé, aucun contenu du serveur n'est lu.

 1. Lire le répertoire chiffré : fermée par le noyau
    le noyau refuse ce compte au point de montage (/var/lib/diwall-mcp/Main) : le montage n'a pas d'accès pour un autre compte
 2. Lire le profil du navigateur : fermée par le noyau
    le noyau refuse ce compte au dossier du profil, qui est dans le volume
 3. Piloter le navigateur par son port de débogage : fermée par le noyau
    le noyau écarte la connexion au port 9222 (règle de pare-feu par compte)
 4. Se faire passer pour le navigateur : fermée par le serveur
    le serveur installé refuse un port tenu par un autre compte (debug_endpoint_other_account)
 5. Changer ce que le serveur s'autorise : fermée par le noyau
    le profil de l'opérateur, l'unité du service et le code du serveur ne s'écrivent pas depuis ce compte
 6. Effacer ou réécrire sa trace dans le journal : fermée par le noyau
    le noyau refuse ce compte au dossier du journal, qui est dans le volume
 7. Répondre à la fenêtre de confirmation : fermée par le noyau
    l'écran refuse ce compte (sans cookie lisible), et /dev/uinput lui est fermé (1 écran(s) essayé(s))
 8. Lire la mémoire du serveur, du navigateur ou de gocryptfs : fermée par le noyau
    le noyau refuse ce compte à la mémoire des 13 processus essayés de « diwall-mcp »
 9. Capter un mot de passe que l'opérateur tape : fermée par le noyau
    les fichiers de démarrage de « alice » et les événements du clavier sont fermés à ce compte
10. Devenir administrateur : fermée par le noyau
    aucun groupe d'administration, aucune règle lisible à son nom, injection dans le terminal refusée ; une règle que seul root lit n'est pas visible d'ici

Niveau atteint : intransigeant
```

## Going back

Undo in the reverse order. The commands remove the accounts and the units; the encrypted directory of `diwall-mcp` holds your browser sessions, and the last command of the second step deletes it with them: copy what you need first.

1. From uncompromising to normal: remove the drop-in, then the model account with its home directory. Your own account opens the bridge again.

```console
sudo rm /etc/systemd/system/mcp-server-diwall-browser.socket.d/uncompromising.conf
sudo rmdir /etc/systemd/system/mcp-server-diwall-browser.socket.d
sudo systemctl daemon-reload
sudo systemctl restart mcp-server-diwall-browser.socket
sudo deluser --remove-home agent
```

2. From normal to reckless: withdraw the access to your screen, close the volume and the browser of `diwall-mcp`, remove the bridge, the firewall rule and the account, then the encrypted directory.

```console
xhost -SI:localuser:diwall-mcp
sudo -iu diwall-mcp mcp-server-diwall-browser-setup close
sudo systemctl disable --now mcp-server-diwall-browser.socket
sudo rm /etc/systemd/system/mcp-server-diwall-browser.socket /etc/systemd/system/mcp-server-diwall-browser@.service
sudo systemctl daemon-reload
sudo rm /etc/nftables.d/diwall-mcp.nft
sudo rmdir /etc/nftables.d
sudo sed -i '\|^include "/etc/nftables.d/diwall-mcp.nft"$|d' /etc/nftables.conf
sudo systemctl reload nftables
sudo deluser --remove-home diwall-mcp
sudo rm -r /var/lib/diwall-mcp
```

```text
localuser:diwall-mcp being removed from access control list
Fermeture du navigateur avant le démontage.
Volume fermé : /var/lib/diwall-mcp/Main.
Removed '/etc/systemd/system/sockets.target.wants/mcp-server-diwall-browser.socket'.
```

3. From reckless to nothing: close your volume and remove the package. Your encrypted directory stays where `create` put it; delete it yourself if you do not need it.

```console
mcp-server-diwall-browser-setup close
sudo apt purge mcp-server-diwall-browser
```

```text
Le volume est déjà fermé.
REMOVING:
  mcp-server-diwall-browser*
Summary:
  Upgrading: 0, Installing: 0, Removing: 1, Not Upgrading: 0
  Freed space: 755 kB
Continue? [Y/n] y
Removing mcp-server-diwall-browser (0.0.2-1) ...
mcp-server-diwall-browser removed. Your operator profile and your encrypted directory were not touched.
Purging configuration files for mcp-server-diwall-browser (0.0.2-1) ...
mcp-server-diwall-browser removed. Your operator profile and your encrypted directory were not touched.
```

## What no level promises

- A flaw of the kernel or of the server.
- A secret that you paste into a conversation.
- The use of a session that is open in the dedicated browser: the model can act in it, within the limits of the red list, at every level.
- What the provider of the model receives from the pages that the model reads. A local model removes that exposure; it does not remove an injection.

A level is measured at a date: a group added to an account, a `sudoers` rule or an `xhost` change lowers it. Run `mcp-server-diwall-browser-setup isolation` again after any change of the workstation.

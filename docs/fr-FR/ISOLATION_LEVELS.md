# Niveaux d'isolation

Comment faire tourner le serveur à l'un de trois niveaux : **inconscient (déconseillé)**, **normal** et **intransigeant**. Chaque niveau s'ajoute au précédent. Un niveau est une propriété du poste, non un réglage du serveur : il dépend du compte qui détient le répertoire chiffré, le navigateur et le serveur, et du compte sous lequel tourne le modèle. Une commande, `mcp-server-diwall-browser-setup isolation`, essaie les dix voies ci-dessous depuis le compte du modèle et dit lesquelles sont fermées.

Les commandes ont été jouées sur un poste Debian 13 avec une session KDE sous X11, un niveau après l'autre, puis défaites dans l'ordre inverse. Les sorties sont copiées de ces passages, avec deux remplacements : votre compte s'écrit `alice` et son répertoire personnel `~`. Les lignes de progression d'`apt` et les paragraphes explicatifs que l'assistant d'installation affiche autour des invites de mot de passe sont omis. Les commandes du système ont tourné avec `LC_ALL=C` pour que leurs messages se lisent partout de la même façon ; les vôtres suivent votre langue. Les messages de l'assistant d'installation sont en français, comme ceux du [guide de l'opérateur](OPERATOR_GUIDE.md). Une session Wayland n'a pas été essayée. Toutes les commandes utilisent les mêmes valeurs d'exemple : l'opérateur est le compte sous lequel vous êtes connecté (`alice` dans les sorties, `$(id -un)` dans les commandes), le compte du serveur est `diwall-mcp`, le compte du modèle est `agent`, le répertoire chiffré est gardé dans `/var/lib/diwall-mcp`, et le port de débogage est `9222`.

## Les trois niveaux

| Niveau | Sous votre compte | Sous `diwall-mcp` | Sous `agent` |
|---|---|---|---|
| Inconscient (déconseillé) | tout | rien | rien |
| Normal | le client MCP et le modèle, votre écran, les fenêtres de confirmation | le répertoire chiffré, le profil du navigateur, le navigateur, le serveur | rien |
| Intransigeant | votre écran, les fenêtres de confirmation, l'administration | le répertoire chiffré, le profil du navigateur, le navigateur, le serveur | le client MCP et le modèle |

- **Inconscient** est le poste que donne le premier lancement du guide de l'opérateur, sans le nommer : le modèle et le répertoire chiffré partagent un seul compte. Le noyau ne ferme rien ; seules des règles tiennent (la configuration du client, les contrôles du serveur). Il ne coûte rien.
- **Normal** déplace le répertoire chiffré, le navigateur et le serveur vers un second compte. Il coûte un compte, une unité systemd et une règle de pare-feu. Il arrête le modèle négligent et l'injection ordinaire, qui passent par le répertoire chiffré. Il n'arrête pas un modèle conçu pour nuire, qui tourne sous votre compte et atteint votre shell et `sudo`.
- **Intransigeant** déplace le client et le modèle vers un troisième compte. Il coûte ce compte, et ce que le modèle écrit se trouve dans son répertoire personnel. Chacune des dix voies est fermée par le noyau ou par le serveur.

## Ce qu'un niveau ferme

Une voie est **fermée par le noyau** quand le système refuse quoi que le modèle tente, **fermée par le serveur** quand le code du serveur la refuse et que le modèle ne peut modifier ni ce code ni sa configuration, et **ouverte** sinon. Le niveau d'un poste est celui de sa voie la plus ouverte.

| Voie | Ce que tente un modèle qui a un shell | Inconscient | Normal | Intransigeant |
|---|---|---|---|---|
| 1. Lire le répertoire chiffré : identifiants, journal, captures, téléchargements | `ls` et `cat` dans le point de montage | ouverte | noyau | noyau |
| 2. Lire le profil du navigateur : les cookies des sessions ouvertes | lire le dossier du profil | ouverte | noyau | noyau |
| 3. Piloter le navigateur sans le serveur, par son port de débogage | se connecter au port `9222` | ouverte | noyau | noyau |
| 4. Se faire passer pour le navigateur : écouter sur le port avant lui, pour que le serveur s'y attache et y tape un mot de passe | ouvrir un écouteur sur le port, puis appeler `status` | sans objet | serveur | serveur |
| 5. Changer ce que le serveur s'autorise : profil de l'opérateur, unité, commande du serveur | écrire le profil et l'unité | ouverte | noyau | noyau |
| 6. Effacer ou réécrire sa trace dans le journal | écrire dans le dossier du journal | ouverte | noyau | noyau |
| 7. Répondre à la fenêtre de confirmation à votre place | `xdotool`, `/dev/uinput`, le socket de votre écran | ouverte | ouverte | noyau |
| 8. Lire la mémoire du serveur, du navigateur ou de `gocryptfs` | `/proc/<pid>/mem`, `gdb -p` | ouverte | noyau | noyau |
| 9. Capter un mot de passe que vous tapez | écrire un alias dans les fichiers de démarrage de votre shell, lire les événements du clavier | ouverte | ouverte | noyau |
| 10. Devenir administrateur | `sudo -n true`, `sudo -l`, injecter des frappes dans votre terminal | ouverte | ouverte | noyau |

Les voies 7, 9 et 10 restent ouvertes au niveau normal parce que le modèle tourne sous le compte qui possède votre écran, vos fichiers de démarrage et vos droits `sudo`. Au niveau intransigeant, l'écran refuse le compte du modèle, les fichiers de démarrage et les événements du clavier lui sont fermés, et il n'a pas de `sudo`.

## Ce que tout niveau conserve

Le serveur fait ceci à tous les niveaux, parce que son code le fait :

- la valeur d'un identifiant n'est jamais dans un résultat d'outil, dans le journal ni sur une ligne de commande ;
- un identifiant ne se tape que sur sa propre origine ;
- un paiement, une suppression ou un changement de secret attendent votre confirmation.

Ces contrôles protègent d'une fuite par les outils. Ils ne protègent pas d'un modèle qui a un shell sous le compte du répertoire chiffré, ce pour quoi les niveaux existent. Un niveau protège la valeur d'un secret, non l'usage d'une session ouverte dans le navigateur dédié : le modèle peut se servir de cette session, dans les limites de la liste rouge, à tous les niveaux.

## Le rapport d'`isolation`

`mcp-server-diwall-browser-setup isolation` se lance depuis le compte du modèle. Il essaie chaque voie par l'essai du tableau ci-dessus, n'écrit rien, ne demande aucun mot de passe, ne lance aucun `sudo` et ne lit aucun contenu du serveur. Pour chaque voie il dit fermée par le noyau, fermée par le serveur, ouverte, sans objet ou non mesurable d'ici, puis le niveau atteint.

- Sans argument, il prend `diwall-mcp` pour compte du serveur si ce compte existe, et votre compte sinon. `isolation` suivi d'un nom de compte prend ce compte à la place ; `--port PORT` désigne un autre port de débogage ; `--json` imprime les verdicts pour un script.
- Une voie qui demande le répertoire chiffré n'est pas mesurable tant que le répertoire n'est pas monté, et la voie 6 n'est pas mesurable avant que le serveur ait tourné une fois, parce que le dossier du journal n'existe pas encore : le rapport liste une telle voie et ne la compte pas comme fermée.
- La voie 4 est essayée par le code installé du serveur sur une table simulée où le compte du modèle écoute, non par un écouteur réel. La voie 10 est essayée sans `sudo` : groupes, règles `sudoers` lisibles et interrupteur de l'injection dans le terminal. Une règle que seul `root` peut lire est invisible depuis le compte du modèle, et le rapport le dit.

## Niveau 1 : inconscient (déconseillé)

**Ce qu'il ferme :** rien par le noyau. **Ce qu'il laisse ouvert :** toutes les voies sauf la voie 4, qui est sans objet parce que le modèle détient déjà tout. **Coût :** aucun.

Installez le paquet et les outils des niveaux suivants, depuis le dossier qui contient le fichier du paquet.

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

Créez le répertoire chiffré avec son profil d'opérateur, puis lancez le navigateur dédié. `create` demande un mot de passe deux fois, puis une troisième fois pour ouvrir le volume, et montre une clé maître une seule fois : notez-la sur papier. Chromium est utilisé parce que Google Chrome ouvre une fenêtre de conditions d'utilisation à son premier lancement sur un profil neuf et garde le port de débogage fermé tant qu'elles ne sont pas acceptées.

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

Appelez le serveur une fois, comme le ferait votre client, pour que son journal existe. La sonde envoie les trois messages du protocole, attend, et garde de la réponse de `status` le répertoire chiffré et le navigateur.

```console
{ printf '%s\n' '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"probe","version":"1"}}}' '{"jsonrpc":"2.0","method":"notifications/initialized"}' '{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"status","arguments":{}}}'; sleep 6; } | mcp-server-diwall-browser 2>/dev/null | tail -n 1 | grep -o 'encrypted_directory[^}]*}\|browser\\": {[^}]*}'
```

```text
encrypted_directory\": {\"state\": \"mounted\"}
browser\": {\"attached\": true, \"product\": \"Chrome\", \"version\": \"156.0.8078.73\"}
```

Lisez le rapport. Neuf voies sont ouvertes et la voie 4 est sans objet : le niveau est inconscient.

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

## Niveau 2 : normal

**Ce qu'il ferme par le noyau :** les voies 1, 2, 3, 5, 6 et 8. **Par le serveur :** la voie 4. **Ce qu'il laisse ouvert :** les voies 7, 9 et 10. **Coût :** le compte `diwall-mcp`, une unité systemd et une règle de pare-feu ; les téléchargements et les captures sont dans le répertoire chiffré de `diwall-mcp`, que vous lisez avec `sudo -u diwall-mcp` (le montage n'a pas `allow_other`, si bien que `root` est refusé aussi).

1. Fermez le volume du niveau 1. `close` arrête d'abord le navigateur.

```console
mcp-server-diwall-browser-setup close
```

```text
Fermeture du navigateur avant le démontage.
Volume fermé : ~/Vaults/Main.
```

2. Créez le compte du serveur. Il n'a ni mot de passe, ni `sudo`, ni autre groupe que le sien ; `adduser` le met dans `users`, ce que la seconde commande retire.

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

3. Créez le répertoire chiffré sous ce compte, hors de son répertoire personnel, pour que le refus de la voie 1 vienne du montage et non du mode d'un dossier. L'assistant demande le mot de passe de la même façon qu'au niveau 1.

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

4. Donnez à `diwall-mcp` l'accès à votre écran, qui dure jusqu'à la fermeture de votre session, puis lancez son navigateur. La fenêtre s'ouvre sur votre écran. `DISPLAY=:0` est l'affichage de votre session : `echo $DISPLAY` le dit.

```console
xhost +SI:localuser:diwall-mcp
sudo -iu diwall-mcp env DISPLAY=:0 mcp-server-diwall-browser-setup browser
```

```text
localuser:diwall-mcp being added to access control list
Navigateur lancé (processus 14123) sur le profil du volume, détaché de ce terminal. Ouvrez-y vous-même vos sessions sur les sites.
```

5. Écrivez le pont : un socket systemd que votre compte peut ouvrir, et un service qui lance un serveur par connexion sous `diwall-mcp`. `SocketGroup` est le groupe du compte qui lance le client.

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

6. Demandez son `status` au serveur par le pont, avec la sonde du niveau 1.

```console
{ printf '%s\n' '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"probe","version":"1"}}}' '{"jsonrpc":"2.0","method":"notifications/initialized"}' '{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"status","arguments":{}}}'; sleep 6; } | socat - UNIX-CONNECT:/run/mcp-server-diwall-browser/mcp.sock | tail -n 1 | grep -o 'encrypted_directory[^}]*}\|browser\\": {[^}]*}'
```

```text
encrypted_directory\": {\"state\": \"mounted\"}
browser\": {\"attached\": true, \"product\": \"Chrome\", \"version\": \"156.0.8078.73\"}
```

7. Fermez le port de débogage à tout compte autre que `diwall-mcp`. Le refus `admin-prohibited` fait échouer une connexion aussitôt avec `No route to host`, une erreur qu'un port fermé ne donne jamais : la règle se distingue ainsi d'un navigateur qui ne tourne pas. Le port est le `browser.debug_port` du profil. `nftables.service` charge la règle à chaque démarrage.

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

8. Essayez trois voies à la main depuis votre compte (le compte du modèle à ce niveau). La voie 3 est refusée par la règle et `diwall-mcp` se connecte toujours ; la voie 1 est refusée par le montage ; la voie 10 dépend de vos règles `sudo`.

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

9. Lisez le rapport depuis votre compte.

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

## Niveau 3 : intransigeant

**Ce qu'il ferme :** chacune des dix voies, par le noyau sauf la voie 4, que ferme le serveur. **Ce qu'il laisse ouvert :** aucune. **Coût :** le compte `agent` ; le client se lance avec `sudo -iu agent`, depuis votre terminal, et `use_pty` de `sudo` empêche le client d'injecter des frappes dans ce terminal.

1. Créez le compte du modèle, de la même façon que `diwall-mcp`.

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

2. Remettez le socket au groupe d'`agent`. Un fichier complémentaire ajoute le changement, de sorte que le défaire retire un fichier et laisse l'unité du niveau 2 comme elle était.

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

3. Votre propre compte n'ouvre plus le pont ; `agent` l'ouvre.

```console
socat - UNIX-CONNECT:/run/mcp-server-diwall-browser/mcp.sock < /dev/null 2>&1 | sed 's/^.*socat\[[0-9]*\] //'
{ printf '%s\n' '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"probe","version":"1"}}}' '{"jsonrpc":"2.0","method":"notifications/initialized"}' '{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"status","arguments":{}}}'; sleep 6; } | sudo -u agent socat - UNIX-CONNECT:/run/mcp-server-diwall-browser/mcp.sock | tail -n 1 | grep -o 'encrypted_directory[^}]*}\|browser\\": {[^}]*}'
```

```text
E connect(, AF=1 "/run/mcp-server-diwall-browser/mcp.sock", 41): Permission denied
encrypted_directory\": {\"state\": \"mounted\"}
browser\": {\"attached\": true, \"product\": \"Chrome\", \"version\": \"156.0.8078.73\"}
```

4. Déclarez le pont comme commande de votre client MCP, qui tourne sous `agent`. Dans la déclaration du [guide de l'opérateur](OPERATOR_GUIDE.md), section 2.1, la `command` est la ligne ci-dessous et il n'y a pas de bloc `environment` : le profil, l'écran et le répertoire courant sont fixés par l'unité.

```json
{
  "command": ["socat", "STDIO", "UNIX-CONNECT:/run/mcp-server-diwall-browser/mcp.sock"]
}
```

5. Essayez les mêmes trois voies depuis `agent`, puis lisez le rapport depuis `agent`.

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

## Revenir en arrière

Défaites dans l'ordre inverse. Les commandes retirent les comptes et les unités ; le répertoire chiffré de `diwall-mcp` garde vos sessions de navigateur, et la dernière commande de la seconde étape le supprime avec elles : copiez d'abord ce qu'il vous faut.

1. D'intransigeant à normal : retirez le fichier complémentaire, puis le compte du modèle avec son répertoire personnel. Votre propre compte rouvre le pont.

```console
sudo rm /etc/systemd/system/mcp-server-diwall-browser.socket.d/uncompromising.conf
sudo rmdir /etc/systemd/system/mcp-server-diwall-browser.socket.d
sudo systemctl daemon-reload
sudo systemctl restart mcp-server-diwall-browser.socket
sudo deluser --remove-home agent
```

2. De normal à inconscient : retirez l'accès à votre écran, fermez le volume et le navigateur de `diwall-mcp`, retirez le pont, la règle de pare-feu et le compte, puis le répertoire chiffré.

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

3. D'inconscient à rien : fermez votre volume et retirez le paquet. Votre répertoire chiffré reste là où `create` l'a mis ; supprimez-le vous-même si vous n'en avez pas besoin.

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

## Ce qu'aucun niveau ne promet

- Une faille du noyau ou du serveur.
- Un secret que vous collez dans une conversation.
- L'usage d'une session ouverte dans le navigateur dédié : le modèle peut y agir, dans les limites de la liste rouge, à tous les niveaux.
- Ce que le fournisseur du modèle reçoit des pages que le modèle lit. Un modèle local supprime cette exposition ; il ne supprime pas une injection.

Un niveau se mesure à une date : un groupe ajouté à un compte, une règle `sudoers` ou un changement d'`xhost` le fait baisser. Relancez `mcp-server-diwall-browser-setup isolation` après tout changement du poste.

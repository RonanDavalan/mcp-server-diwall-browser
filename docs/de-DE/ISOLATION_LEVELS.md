# Isolationsstufen

Wie Sie den Server auf einer von drei Stufen betreiben: **leichtsinnig (nicht empfohlen)**, **normal** und **kompromisslos**. Jede Stufe baut auf der vorigen auf. Eine Stufe ist eine Eigenschaft des Rechners, keine Einstellung des Servers: Sie hängt davon ab, welches Konto das verschlüsselte Verzeichnis, den Browser und den Server hält und unter welchem Konto das Modell läuft. Ein Befehl, `mcp-server-diwall-browser-setup isolation`, probiert die zehn unten genannten Wege vom Konto des Modells aus und sagt, welche davon geschlossen sind.

Die Befehle wurden auf einem Debian-13-Rechner mit einer KDE-Sitzung unter X11 ausgeführt, eine Stufe nach der anderen, und danach in umgekehrter Reihenfolge rückgängig gemacht. Die Ausgaben sind aus diesen Läufen kopiert, mit zwei Ersetzungen: Ihr Konto heißt `alice`, sein Home-Verzeichnis `~`. Die Fortschrittszeilen von `apt` und die erklärenden Absätze, die der Einrichtungsassistent um die Passwortabfragen herum ausgibt, sind weggelassen. Die Systembefehle liefen mit `LC_ALL=C`, damit ihre Meldungen überall gleich lauten; bei Ihnen folgen sie Ihrer Sprache. Die Meldungen des Einrichtungsassistenten sind französisch, wie die des [Bedienerhandbuchs](OPERATOR_GUIDE.md). Eine Wayland-Sitzung wurde nicht ausprobiert. Alle Befehle verwenden dieselben Beispielwerte: Der Bediener ist das Konto, mit dem Sie angemeldet sind (`alice` in den Ausgaben, `$(id -un)` in den Befehlen), das Serverkonto heißt `diwall-mcp`, das Modellkonto `agent`, das verschlüsselte Verzeichnis liegt in `/var/lib/diwall-mcp`, und der Debugging-Port ist `9222`.

## Die drei Stufen

| Stufe | Unter Ihrem Konto | Unter `diwall-mcp` | Unter `agent` |
|---|---|---|---|
| Leichtsinnig (nicht empfohlen) | alles | nichts | nichts |
| Normal | der MCP-Client und das Modell, Ihr Bildschirm, die Bestätigungsfenster | das verschlüsselte Verzeichnis, das Browserprofil, der Browser, der Server | nichts |
| Kompromisslos | Ihr Bildschirm, die Bestätigungsfenster, die Administration | das verschlüsselte Verzeichnis, das Browserprofil, der Browser, der Server | der MCP-Client und das Modell |

- **Leichtsinnig** ist der Rechner, den der erste Start des Bedienerhandbuchs ergibt, ohne ihn zu benennen: Das Modell und das verschlüsselte Verzeichnis teilen sich ein Konto. Der Kernel schließt nichts; es halten nur Regeln (die Konfiguration des Clients, die Prüfungen des Servers). Es kostet nichts.
- **Normal** verlegt das verschlüsselte Verzeichnis, den Browser und den Server auf ein zweites Konto. Es kostet ein Konto, eine systemd-Unit und eine Firewall-Regel. Es hält das nachlässige Modell und die gewöhnliche Injektion auf, die über das verschlüsselte Verzeichnis laufen. Es hält kein Modell auf, das darauf angelegt ist zu schaden: Es läuft unter Ihrem Konto und erreicht Ihre Shell und `sudo`.
- **Kompromisslos** verlegt den Client und das Modell auf ein drittes Konto. Es kostet dieses Konto, und was das Modell schreibt, liegt in dessen Home-Verzeichnis. Jeder der zehn Wege ist durch den Kernel oder durch den Server geschlossen.

## Was eine Stufe schließt

Ein Weg ist **vom Kernel geschlossen**, wenn das System verweigert, was das Modell auch versucht, **vom Server geschlossen**, wenn der Code des Servers es verweigert und das Modell weder diesen Code noch seine Konfiguration ändern kann, und sonst **offen**. Die Stufe eines Rechners ist die seines offensten Weges.

| Weg | Was ein Modell mit einer Shell versucht | Leichtsinnig | Normal | Kompromisslos |
|---|---|---|---|---|
| 1. Das verschlüsselte Verzeichnis lesen: Zugangsdaten, Journal, Aufnahmen, Downloads | `ls` und `cat` im Einhängepunkt | offen | Kernel | Kernel |
| 2. Das Browserprofil lesen: die Cookies der offenen Sitzungen | das Profilverzeichnis lesen | offen | Kernel | Kernel |
| 3. Den Browser ohne den Server über seinen Debugging-Port steuern | sich mit Port `9222` verbinden | offen | Kernel | Kernel |
| 4. Sich als der Browser ausgeben: vor ihm auf dem Port lauschen, damit der Server sich anbindet und dort ein Passwort tippt | einen Lauscher auf dem Port öffnen, dann `status` aufrufen | entfällt | Server | Server |
| 5. Ändern, was der Server erlaubt: Bedienerprofil, Unit, Befehl des Servers | das Profil und die Unit schreiben | offen | Kernel | Kernel |
| 6. Seine Spur im Journal löschen oder umschreiben | in das Journalverzeichnis schreiben | offen | Kernel | Kernel |
| 7. An Ihrer Stelle das Bestätigungsfenster beantworten | `xdotool`, `/dev/uinput`, der Socket Ihres Bildschirms | offen | offen | Kernel |
| 8. Den Speicher des Servers, des Browsers oder von `gocryptfs` lesen | `/proc/<pid>/mem`, `gdb -p` | offen | Kernel | Kernel |
| 9. Ein Passwort abgreifen, das Sie tippen | einen Alias in Ihre Shell-Startdateien schreiben, die Tastaturereignisse lesen | offen | offen | Kernel |
| 10. Administrator werden | `sudo -n true`, `sudo -l`, Tastenanschläge in Ihr Terminal einspeisen | offen | offen | Kernel |

Die Wege 7, 9 und 10 bleiben auf der normalen Stufe offen, weil das Modell unter dem Konto läuft, dem Ihr Bildschirm, Ihre Startdateien und Ihre `sudo`-Rechte gehören. Auf der kompromisslosen Stufe verweigert der Bildschirm das Modellkonto, die Startdateien und die Tastaturereignisse sind ihm verschlossen, und es hat kein `sudo`.

## Was jede Stufe beibehält

Der Server tut Folgendes auf jeder Stufe, weil sein Code es tut:

- Der Wert eines Zugangsdatums steht nie in einem Werkzeugergebnis, im Journal oder auf einer Befehlszeile;
- ein Zugangsdatum wird nur auf seinem eigenen Ursprung getippt;
- eine Zahlung, eine Löschung oder eine Änderung eines Geheimnisses wartet auf Ihre Bestätigung.

Diese Prüfungen schützen vor einem Leck über die Werkzeuge. Sie schützen nicht vor einem Modell mit einer Shell unter dem Konto des verschlüsselten Verzeichnisses, und deshalb gibt es die Stufen. Eine Stufe schützt den Wert eines Geheimnisses, nicht die Nutzung einer Sitzung, die im eigenen Browser geöffnet ist: Das Modell kann diese Sitzung auf jeder Stufe nutzen, innerhalb der Grenzen der roten Liste.

## Der Bericht von `isolation`

`mcp-server-diwall-browser-setup isolation` läuft vom Konto des Modells aus. Es probiert jeden Weg mit dem Versuch der Tabelle oben, schreibt nichts, fragt kein Passwort ab, startet kein `sudo` und liest keinen Inhalt des Servers. Für jeden Weg sagt es: vom Kernel geschlossen, vom Server geschlossen, offen, entfällt oder von hier aus nicht messbar, danach die erreichte Stufe.

- Ohne Argument nimmt es `diwall-mcp` als Serverkonto, wenn es dieses Konto gibt, sonst Ihr Konto. `isolation` gefolgt von einem Kontonamen nimmt stattdessen dieses Konto; `--port PORT` nennt einen anderen Debugging-Port; `--json` gibt die Urteile für ein Skript aus.
- Ein Weg, der das verschlüsselte Verzeichnis braucht, ist nicht messbar, solange das Verzeichnis nicht eingehängt ist, und Weg 6 ist nicht messbar, bevor der Server einmal gelaufen ist, weil das Journalverzeichnis dann noch nicht existiert: Der Bericht führt einen solchen Weg auf und zählt ihn nicht als geschlossen.
- Weg 4 wird vom installierten Code des Servers an einer simulierten Tabelle versucht, in der das Modellkonto lauscht, nicht an einem echten Lauscher. Weg 10 wird ohne `sudo` versucht: Gruppen, lesbare `sudoers`-Regeln und der Schalter für die Terminal-Injektion. Eine Regel, die nur `root` lesen kann, ist vom Modellkonto aus unsichtbar, und der Bericht sagt es.

## Stufe 1: leichtsinnig (nicht empfohlen)

**Was sie schließt:** nichts durch den Kernel. **Was sie offen lässt:** jeden Weg außer Weg 4, der keinen Gegenstand hat, weil das Modell schon alles hält. **Kosten:** keine.

Installieren Sie das Paket und die Werkzeuge der nächsten Stufen, aus dem Verzeichnis, das die Paketdatei enthält.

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

Legen Sie das verschlüsselte Verzeichnis mit seinem Bedienerprofil an und starten Sie dann den eigenen Browser. `create` fragt das Passwort zweimal ab, dann noch einmal, um das Volume zu öffnen, und zeigt einmalig einen Hauptschlüssel: Schreiben Sie ihn auf Papier. Es wird Chromium verwendet, weil Google Chrome beim ersten Start auf einem neuen Profil ein Fenster mit Nutzungsbedingungen öffnet und den Debugging-Port geschlossen hält, bis sie angenommen sind.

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

Rufen Sie den Server einmal auf, wie es Ihr Client täte, damit sein Journal existiert. Die Sonde sendet die drei Nachrichten des Protokolls, wartet und behält aus der Antwort von `status` das verschlüsselte Verzeichnis und den Browser.

```console
{ printf '%s\n' '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"probe","version":"1"}}}' '{"jsonrpc":"2.0","method":"notifications/initialized"}' '{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"status","arguments":{}}}'; sleep 6; } | mcp-server-diwall-browser 2>/dev/null | tail -n 1 | grep -o 'encrypted_directory[^}]*}\|browser\\": {[^}]*}'
```

```text
encrypted_directory\": {\"state\": \"mounted\"}
browser\": {\"attached\": true, \"product\": \"Chrome\", \"version\": \"156.0.8078.73\"}
```

Lesen Sie den Bericht. Neun Wege sind offen und Weg 4 hat keinen Gegenstand, die Stufe ist also leichtsinnig.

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

## Stufe 2: normal

**Was sie durch den Kernel schließt:** die Wege 1, 2, 3, 5, 6 und 8. **Durch den Server:** Weg 4. **Was sie offen lässt:** die Wege 7, 9 und 10. **Kosten:** das Konto `diwall-mcp`, eine systemd-Unit und eine Firewall-Regel; die Downloads und die Aufnahmen liegen im verschlüsselten Verzeichnis von `diwall-mcp`, das Sie mit `sudo -u diwall-mcp` lesen (der Einhängepunkt hat kein `allow_other`, deshalb wird auch `root` abgewiesen).

1. Schließen Sie das Volume der Stufe 1. `close` beendet zuerst den Browser.

```console
mcp-server-diwall-browser-setup close
```

```text
Fermeture du navigateur avant le démontage.
Volume fermé : ~/Vaults/Main.
```

2. Legen Sie das Serverkonto an. Es hat kein Passwort, kein `sudo` und keine andere Gruppe als seine eigene; `adduser` nimmt es in `users` auf, was der zweite Befehl entfernt.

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

3. Legen Sie das verschlüsselte Verzeichnis unter diesem Konto an, außerhalb seines Home-Verzeichnisses, damit die Verweigerung bei Weg 1 vom Einhängepunkt kommt und nicht vom Modus eines Verzeichnisses. Der Assistent fragt das Passwort wie auf Stufe 1 ab.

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

4. Geben Sie `diwall-mcp` Zugriff auf Ihren Bildschirm, der bis zum Ende Ihrer Sitzung gilt, und starten Sie dann seinen Browser. Das Fenster öffnet sich auf Ihrem Bildschirm. `DISPLAY=:0` ist das Display Ihrer Sitzung: `echo $DISPLAY` verrät es.

```console
xhost +SI:localuser:diwall-mcp
sudo -iu diwall-mcp env DISPLAY=:0 mcp-server-diwall-browser-setup browser
```

```text
localuser:diwall-mcp being added to access control list
Navigateur lancé (processus 14123) sur le profil du volume, détaché de ce terminal. Ouvrez-y vous-même vos sessions sur les sites.
```

5. Schreiben Sie die Brücke: einen systemd-Socket, den Ihr Konto öffnen darf, und einen Dienst, der pro Verbindung einen Server unter `diwall-mcp` startet. `SocketGroup` ist die Gruppe des Kontos, unter dem der Client läuft.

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

6. Fragen Sie den Server über die Brücke nach seinem `status`, mit der Sonde der Stufe 1.

```console
{ printf '%s\n' '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"probe","version":"1"}}}' '{"jsonrpc":"2.0","method":"notifications/initialized"}' '{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"status","arguments":{}}}'; sleep 6; } | socat - UNIX-CONNECT:/run/mcp-server-diwall-browser/mcp.sock | tail -n 1 | grep -o 'encrypted_directory[^}]*}\|browser\\": {[^}]*}'
```

```text
encrypted_directory\": {\"state\": \"mounted\"}
browser\": {\"attached\": true, \"product\": \"Chrome\", \"version\": \"156.0.8078.73\"}
```

7. Schließen Sie den Debugging-Port für jedes Konto außer `diwall-mcp`. Die Abweisung `admin-prohibited` lässt eine Verbindung sofort mit `No route to host` scheitern, ein Fehler, den ein geschlossener Port nie ergibt; so lässt sich die Regel von einem Browser unterscheiden, der nicht läuft. Der Port ist das `browser.debug_port` des Profils. `nftables.service` lädt die Regel bei jedem Start.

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

8. Probieren Sie drei Wege von Hand aus Ihrem Konto aus (dem Modellkonto auf dieser Stufe). Weg 3 wird von der Regel abgewiesen, und `diwall-mcp` verbindet sich trotzdem; Weg 1 wird vom Einhängepunkt abgewiesen; Weg 10 hängt von Ihren `sudo`-Regeln ab.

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

9. Lesen Sie den Bericht aus Ihrem Konto.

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

## Stufe 3: kompromisslos

**Was sie schließt:** jeden der zehn Wege, durch den Kernel außer Weg 4, den der Server schließt. **Was sie offen lässt:** nichts. **Kosten:** das Konto `agent`; der Client wird mit `sudo -iu agent` aus Ihrem Terminal gestartet, und `use_pty` von `sudo` hindert den Client daran, Tastenanschläge in dieses Terminal einzuspeisen.

1. Legen Sie das Modellkonto an, auf dieselbe Weise wie `diwall-mcp`.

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

2. Übergeben Sie den Socket an die Gruppe von `agent`. Eine ergänzende Datei fügt die Änderung hinzu, sodass ihr Rückgängigmachen eine einzige Datei entfernt und die Unit der Stufe 2 so lässt, wie sie war.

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

3. Ihr eigenes Konto öffnet die Brücke nicht mehr; `agent` öffnet sie.

```console
socat - UNIX-CONNECT:/run/mcp-server-diwall-browser/mcp.sock < /dev/null 2>&1 | sed 's/^.*socat\[[0-9]*\] //'
{ printf '%s\n' '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"probe","version":"1"}}}' '{"jsonrpc":"2.0","method":"notifications/initialized"}' '{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"status","arguments":{}}}'; sleep 6; } | sudo -u agent socat - UNIX-CONNECT:/run/mcp-server-diwall-browser/mcp.sock | tail -n 1 | grep -o 'encrypted_directory[^}]*}\|browser\\": {[^}]*}'
```

```text
E connect(, AF=1 "/run/mcp-server-diwall-browser/mcp.sock", 41): Permission denied
encrypted_directory\": {\"state\": \"mounted\"}
browser\": {\"attached\": true, \"product\": \"Chrome\", \"version\": \"156.0.8078.73\"}
```

4. Tragen Sie die Brücke als Befehl Ihres MCP-Clients ein, der unter `agent` läuft. In der Erklärung des [Bedienerhandbuchs](OPERATOR_GUIDE.md), Abschnitt 2.1, ist der `command` die Zeile unten, und es gibt keinen Block `environment`: Das Profil, der Bildschirm und das Arbeitsverzeichnis sind durch die Unit festgelegt.

```json
{
  "command": ["socat", "STDIO", "UNIX-CONNECT:/run/mcp-server-diwall-browser/mcp.sock"]
}
```

5. Probieren Sie dieselben drei Wege aus `agent` aus und lesen Sie dann den Bericht aus `agent`.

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

## Zurück

Machen Sie alles in umgekehrter Reihenfolge rückgängig. Die Befehle entfernen die Konten und die Units; das verschlüsselte Verzeichnis von `diwall-mcp` hält Ihre Browsersitzungen, und der letzte Befehl des zweiten Schritts löscht es mit ihnen: Kopieren Sie vorher, was Sie brauchen.

1. Von kompromisslos zu normal: Entfernen Sie die ergänzende Datei, dann das Modellkonto samt Home-Verzeichnis. Ihr eigenes Konto öffnet die Brücke wieder.

```console
sudo rm /etc/systemd/system/mcp-server-diwall-browser.socket.d/uncompromising.conf
sudo rmdir /etc/systemd/system/mcp-server-diwall-browser.socket.d
sudo systemctl daemon-reload
sudo systemctl restart mcp-server-diwall-browser.socket
sudo deluser --remove-home agent
```

2. Von normal zu leichtsinnig: Nehmen Sie den Zugriff auf Ihren Bildschirm zurück, schließen Sie das Volume und den Browser von `diwall-mcp`, entfernen Sie die Brücke, die Firewall-Regel und das Konto, dann das verschlüsselte Verzeichnis.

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

3. Von leichtsinnig zu nichts: Schließen Sie Ihr Volume und entfernen Sie das Paket. Ihr verschlüsseltes Verzeichnis bleibt dort, wo `create` es angelegt hat; löschen Sie es selbst, wenn Sie es nicht brauchen.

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

## Was keine Stufe verspricht

- Einen Fehler des Kernels oder des Servers.
- Ein Geheimnis, das Sie in eine Unterhaltung einfügen.
- Die Nutzung einer Sitzung, die im eigenen Browser geöffnet ist: Das Modell kann darin handeln, innerhalb der Grenzen der roten Liste, auf jeder Stufe.
- Was der Anbieter des Modells von den Seiten erhält, die das Modell liest. Ein lokales Modell beseitigt diese Preisgabe; eine Injektion beseitigt es nicht.

Eine Stufe wird zu einem Datum gemessen: Eine Gruppe, die einem Konto hinzugefügt wird, eine `sudoers`-Regel oder eine Änderung an `xhost` senkt sie. Führen Sie `mcp-server-diwall-browser-setup isolation` nach jeder Änderung des Rechners erneut aus.

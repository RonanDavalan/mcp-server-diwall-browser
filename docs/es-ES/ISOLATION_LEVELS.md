# Niveles de aislamiento

Cómo hacer funcionar el servidor en uno de tres niveles: **imprudente (desaconsejado)**, **normal** e **intransigente**. Cada nivel se suma al anterior. Un nivel es una propiedad del equipo, no un ajuste del servidor: depende de qué cuenta guarda el directorio cifrado, el navegador y el servidor, y de bajo qué cuenta funciona el modelo. Un comando, `mcp-server-diwall-browser-setup isolation`, prueba las diez vías de más abajo desde la cuenta del modelo y dice cuáles están cerradas.

Los comandos se ejecutaron en un equipo con Debian 13 y una sesión KDE sobre X11, un nivel tras otro, y luego se deshicieron en orden inverso. Las salidas están copiadas de esas ejecuciones, con dos sustituciones: su cuenta se escribe `alice` y su directorio personal `~`. Las líneas de progreso de `apt` y los párrafos explicativos que el asistente de instalación muestra alrededor de las peticiones de contraseña se han omitido. Los comandos del sistema se ejecutaron con `LC_ALL=C` para que sus mensajes se lean igual en todas partes; los suyos siguen su idioma. Los mensajes del asistente de instalación están en francés, como los de la [guía del operador](OPERATOR_GUIDE.md). No se probó una sesión Wayland. Todos los comandos usan los mismos valores de ejemplo: el operador es la cuenta con la que usted ha iniciado sesión (`alice` en las salidas, `$(id -un)` en los comandos), la cuenta del servidor es `diwall-mcp`, la cuenta del modelo es `agent`, el directorio cifrado se guarda en `/var/lib/diwall-mcp` y el puerto de depuración es `9222`.

## Los tres niveles

| Nivel | Bajo su cuenta | Bajo `diwall-mcp` | Bajo `agent` |
|---|---|---|---|
| Imprudente (desaconsejado) | todo | nada | nada |
| Normal | el cliente MCP y el modelo, su pantalla, las ventanas de confirmación | el directorio cifrado, el perfil del navegador, el navegador, el servidor | nada |
| Intransigente | su pantalla, las ventanas de confirmación, la administración | el directorio cifrado, el perfil del navegador, el navegador, el servidor | el cliente MCP y el modelo |

- **Imprudente** es el equipo que da el primer arranque de la guía del operador, sin nombrarlo: el modelo y el directorio cifrado comparten una sola cuenta. El núcleo no cierra nada; solo se sostienen reglas (la configuración del cliente, las comprobaciones del servidor). No cuesta nada.
- **Normal** traslada el directorio cifrado, el navegador y el servidor a una segunda cuenta. Cuesta una cuenta, una unidad de systemd y una regla de cortafuegos. Detiene al modelo descuidado y la inyección corriente, que pasan por el directorio cifrado. No detiene a un modelo concebido para hacer daño, que funciona bajo su cuenta y llega a su shell y a `sudo`.
- **Intransigente** traslada el cliente y el modelo a una tercera cuenta. Cuesta esa cuenta, y lo que el modelo escribe queda en su directorio personal. Cada una de las diez vías está cerrada por el núcleo o por el servidor.

## Lo que cierra un nivel

Una vía está **cerrada por el núcleo** cuando el sistema rechaza lo que el modelo intente, **cerrada por el servidor** cuando el código del servidor la rechaza y el modelo no puede cambiar ni ese código ni su configuración, y **abierta** en cualquier otro caso. El nivel de un equipo es el de su vía más abierta.

| Vía | Lo que intenta un modelo con un shell | Imprudente | Normal | Intransigente |
|---|---|---|---|---|
| 1. Leer el directorio cifrado: credenciales, diario, capturas, descargas | `ls` y `cat` en el punto de montaje | abierta | núcleo | núcleo |
| 2. Leer el perfil del navegador: las cookies de las sesiones abiertas | leer el directorio del perfil | abierta | núcleo | núcleo |
| 3. Dirigir el navegador sin el servidor, por su puerto de depuración | conectarse al puerto `9222` | abierta | núcleo | núcleo |
| 4. Hacerse pasar por el navegador: escuchar en el puerto antes que él, para que el servidor se conecte y escriba allí una contraseña | abrir un oyente en el puerto y luego llamar a `status` | sin objeto | servidor | servidor |
| 5. Cambiar lo que el servidor permite: perfil del operador, unidad, comando del servidor | escribir el perfil y la unidad | abierta | núcleo | núcleo |
| 6. Borrar o reescribir su rastro en el diario | escribir en el directorio del diario | abierta | núcleo | núcleo |
| 7. Responder a la ventana de confirmación en su lugar | `xdotool`, `/dev/uinput`, el socket de su pantalla | abierta | abierta | núcleo |
| 8. Leer la memoria del servidor, del navegador o de `gocryptfs` | `/proc/<pid>/mem`, `gdb -p` | abierta | núcleo | núcleo |
| 9. Capturar una contraseña que usted escribe | escribir un alias en los archivos de arranque de su shell, leer los eventos del teclado | abierta | abierta | núcleo |
| 10. Convertirse en administrador | `sudo -n true`, `sudo -l`, inyectar pulsaciones en su terminal | abierta | abierta | núcleo |

Las vías 7, 9 y 10 siguen abiertas en el nivel normal porque el modelo funciona bajo la cuenta que posee su pantalla, sus archivos de arranque y sus derechos de `sudo`. En el nivel intransigente la pantalla rechaza la cuenta del modelo, los archivos de arranque y los eventos del teclado le están cerrados, y no tiene `sudo`.

## Lo que mantiene todo nivel

El servidor hace esto en todos los niveles, porque su código lo hace:

- el valor de una credencial no está nunca en un resultado de herramienta, en el diario ni en una línea de comandos;
- una credencial solo se escribe en su propio origen;
- un pago, una eliminación o un cambio de secreto esperan su confirmación.

Estas comprobaciones protegen de una fuga por las herramientas. No protegen de un modelo con un shell bajo la cuenta del directorio cifrado, y por eso existen los niveles. Un nivel protege el valor de un secreto, no el uso de una sesión abierta en el navegador dedicado: el modelo puede usar esa sesión, dentro de los límites de la lista roja, en todos los niveles.

## El informe de `isolation`

`mcp-server-diwall-browser-setup isolation` se ejecuta desde la cuenta del modelo. Prueba cada vía con el ensayo de la tabla de arriba, no escribe nada, no pide ninguna contraseña, no lanza ningún `sudo` y no lee ningún contenido del servidor. Para cada vía dice cerrada por el núcleo, cerrada por el servidor, abierta, sin objeto o no medible desde aquí, y luego el nivel alcanzado.

- Sin argumento toma `diwall-mcp` como cuenta del servidor si esa cuenta existe, y su cuenta en caso contrario. `isolation` seguido de un nombre de cuenta toma esa cuenta en su lugar; `--port PORT` nombra otro puerto de depuración; `--json` imprime los veredictos para un script.
- Una vía que necesita el directorio cifrado no es medible mientras el directorio no esté montado, y la vía 6 no es medible antes de que el servidor haya funcionado una vez, porque el directorio del diario aún no existe: el informe enumera esa vía y no la cuenta como cerrada.
- La vía 4 la prueba el código instalado del servidor sobre una tabla simulada en la que escucha la cuenta del modelo, no con un oyente real. La vía 10 se prueba sin `sudo`: grupos, reglas de `sudoers` legibles y el interruptor de la inyección en el terminal. Una regla que solo `root` puede leer es invisible desde la cuenta del modelo, y el informe lo dice.

## Nivel 1: imprudente (desaconsejado)

**Lo que cierra:** nada por el núcleo. **Lo que deja abierto:** todas las vías salvo la vía 4, que no tiene objeto porque el modelo ya lo posee todo. **Coste:** ninguno.

Instale el paquete y las herramientas de los niveles siguientes, desde el directorio que contiene el archivo del paquete.

```console
sudo apt install ./mcp-server-diwall-browser_*_all.deb socat nftables x11-xserver-utils chromium
```

```text
Note, selecting 'mcp-server-diwall-browser' instead of './mcp-server-diwall-browser_0.0.1-1_all.deb'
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
Setting up mcp-server-diwall-browser (0.0.1-1) ...
mcp-server-diwall-browser installed.
```

Cree el directorio cifrado con su perfil del operador y luego inicie el navegador dedicado. `create` pide la contraseña dos veces, luego una vez más para abrir el volumen, y muestra una clave maestra una sola vez: anótela en papel. Se usa Chromium porque Google Chrome abre, en su primer arranque con un perfil nuevo, una ventana de condiciones de uso y mantiene cerrado el puerto de depuración hasta que se aceptan.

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

Llame al servidor una vez, como lo haría su cliente, para que exista su diario. La sonda envía los tres mensajes del protocolo, espera, y conserva de la respuesta de `status` el directorio cifrado y el navegador.

```console
{ printf '%s\n' '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"probe","version":"1"}}}' '{"jsonrpc":"2.0","method":"notifications/initialized"}' '{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"status","arguments":{}}}'; sleep 6; } | mcp-server-diwall-browser 2>/dev/null | tail -n 1 | grep -o 'encrypted_directory[^}]*}\|browser\\": {[^}]*}'
```

```text
encrypted_directory\": {\"state\": \"mounted\"}
browser\": {\"attached\": true, \"product\": \"Chrome\", \"version\": \"156.0.8078.73\"}
```

Lea el informe. Nueve vías están abiertas y la vía 4 no tiene objeto, así que el nivel es imprudente.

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

## Nivel 2: normal

**Lo que cierra por el núcleo:** las vías 1, 2, 3, 5, 6 y 8. **Por el servidor:** la vía 4. **Lo que deja abierto:** las vías 7, 9 y 10. **Coste:** la cuenta `diwall-mcp`, una unidad de systemd y una regla de cortafuegos; las descargas y las capturas están en el directorio cifrado de `diwall-mcp`, que usted lee con `sudo -u diwall-mcp` (el montaje no tiene `allow_other`, de modo que también se rechaza a `root`).

1. Cierre el volumen del nivel 1. `close` detiene primero el navegador.

```console
mcp-server-diwall-browser-setup close
```

```text
Fermeture du navigateur avant le démontage.
Volume fermé : ~/Vaults/Main.
```

2. Cree la cuenta del servidor. No tiene contraseña, ni `sudo`, ni más grupo que el suyo; `adduser` la pone en `users`, y el segundo comando la saca de él.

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

3. Cree el directorio cifrado bajo esa cuenta, fuera de su directorio personal, para que el rechazo de la vía 1 venga del montaje y no del modo de un directorio. El asistente pide la contraseña igual que en el nivel 1.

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

4. Dé a `diwall-mcp` acceso a su pantalla, que dura hasta que se cierre su sesión, y luego inicie su navegador. La ventana se abre en su pantalla. `DISPLAY=:0` es la pantalla de su sesión: `echo $DISPLAY` se lo dice.

```console
xhost +SI:localuser:diwall-mcp
sudo -iu diwall-mcp env DISPLAY=:0 mcp-server-diwall-browser-setup browser
```

```text
localuser:diwall-mcp being added to access control list
Navigateur lancé (processus 14123) sur le profil du volume, détaché de ce terminal. Ouvrez-y vous-même vos sessions sur les sites.
```

5. Escriba el puente: un socket de systemd que su cuenta puede abrir y un servicio que inicia un servidor por conexión bajo `diwall-mcp`. `SocketGroup` es el grupo de la cuenta que ejecuta el cliente.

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

6. Pida al servidor su `status` a través del puente, con la sonda del nivel 1.

```console
{ printf '%s\n' '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"probe","version":"1"}}}' '{"jsonrpc":"2.0","method":"notifications/initialized"}' '{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"status","arguments":{}}}'; sleep 6; } | socat - UNIX-CONNECT:/run/mcp-server-diwall-browser/mcp.sock | tail -n 1 | grep -o 'encrypted_directory[^}]*}\|browser\\": {[^}]*}'
```

```text
encrypted_directory\": {\"state\": \"mounted\"}
browser\": {\"attached\": true, \"product\": \"Chrome\", \"version\": \"156.0.8078.73\"}
```

7. Cierre el puerto de depuración a toda cuenta salvo `diwall-mcp`. El rechazo `admin-prohibited` hace que una conexión falle de inmediato con `No route to host`, un error que un puerto cerrado nunca da, de modo que la regla se distingue de un navegador que no está en marcha. El puerto es el `browser.debug_port` del perfil. `nftables.service` carga la regla en cada arranque.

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

8. Pruebe tres vías a mano desde su cuenta (la cuenta del modelo en este nivel). La vía 3 la rechaza la regla y `diwall-mcp` sigue conectándose; la vía 1 la rechaza el montaje; la vía 10 depende de sus reglas de `sudo`.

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

9. Lea el informe desde su cuenta.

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

## Nivel 3: intransigente

**Lo que cierra:** cada una de las diez vías, por el núcleo salvo la vía 4, que cierra el servidor. **Lo que deja abierto:** nada. **Coste:** la cuenta `agent`; el cliente se inicia con `sudo -iu agent`, desde su terminal, y `use_pty` de `sudo` impide que el cliente inyecte pulsaciones en ese terminal.

1. Cree la cuenta del modelo, del mismo modo que `diwall-mcp`.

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

2. Entregue el socket al grupo de `agent`. Un archivo complementario añade el cambio, de modo que deshacerlo quita un solo archivo y deja la unidad del nivel 2 como estaba.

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

3. Su propia cuenta ya no abre el puente; `agent` sí.

```console
socat - UNIX-CONNECT:/run/mcp-server-diwall-browser/mcp.sock < /dev/null 2>&1 | sed 's/^.*socat\[[0-9]*\] //'
{ printf '%s\n' '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"probe","version":"1"}}}' '{"jsonrpc":"2.0","method":"notifications/initialized"}' '{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"status","arguments":{}}}'; sleep 6; } | sudo -u agent socat - UNIX-CONNECT:/run/mcp-server-diwall-browser/mcp.sock | tail -n 1 | grep -o 'encrypted_directory[^}]*}\|browser\\": {[^}]*}'
```

```text
E connect(, AF=1 "/run/mcp-server-diwall-browser/mcp.sock", 41): Permission denied
encrypted_directory\": {\"state\": \"mounted\"}
browser\": {\"attached\": true, \"product\": \"Chrome\", \"version\": \"156.0.8078.73\"}
```

4. Declare el puente como comando de su cliente MCP, que funciona bajo `agent`. En la declaración de la [guía del operador](OPERATOR_GUIDE.md), sección 2.1, el `command` es la línea de abajo y no hay bloque `environment`: el perfil, la pantalla y el directorio de trabajo los fija la unidad.

```json
{
  "command": ["socat", "STDIO", "UNIX-CONNECT:/run/mcp-server-diwall-browser/mcp.sock"]
}
```

5. Pruebe las mismas tres vías desde `agent` y luego lea el informe desde `agent`.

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

## Deshacer

Deshaga todo en orden inverso. Los comandos quitan las cuentas y las unidades; el directorio cifrado de `diwall-mcp` guarda sus sesiones de navegador, y el último comando del segundo paso lo elimina con ellas: copie antes lo que necesite.

1. De intransigente a normal: quite el archivo complementario y luego la cuenta del modelo con su directorio personal. Su propia cuenta vuelve a abrir el puente.

```console
sudo rm /etc/systemd/system/mcp-server-diwall-browser.socket.d/uncompromising.conf
sudo rmdir /etc/systemd/system/mcp-server-diwall-browser.socket.d
sudo systemctl daemon-reload
sudo systemctl restart mcp-server-diwall-browser.socket
sudo deluser --remove-home agent
```

2. De normal a imprudente: retire el acceso a su pantalla, cierre el volumen y el navegador de `diwall-mcp`, quite el puente, la regla del cortafuegos y la cuenta, y luego el directorio cifrado.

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

3. De imprudente a nada: cierre su volumen y quite el paquete. Su directorio cifrado queda donde lo puso `create`; elimínelo usted mismo si no lo necesita.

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
Removing mcp-server-diwall-browser (0.0.1-1) ...
mcp-server-diwall-browser removed. Your operator profile and your encrypted directory were not touched.
Purging configuration files for mcp-server-diwall-browser (0.0.1-1) ...
mcp-server-diwall-browser removed. Your operator profile and your encrypted directory were not touched.
```

## Lo que ningún nivel promete

- Un fallo del núcleo o del servidor.
- Un secreto que usted pega en una conversación.
- El uso de una sesión abierta en el navegador dedicado: el modelo puede actuar en ella, dentro de los límites de la lista roja, en todos los niveles.
- Lo que el proveedor del modelo recibe de las páginas que el modelo lee. Un modelo local elimina esa exposición; no elimina una inyección.

Un nivel se mide en una fecha: un grupo añadido a una cuenta, una regla de `sudoers` o un cambio de `xhost` lo rebajan. Vuelva a ejecutar `mcp-server-diwall-browser-setup isolation` tras cualquier cambio del equipo.

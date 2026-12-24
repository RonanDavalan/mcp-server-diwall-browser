# mcp-server-diwall-browser

[English](../../README.md) | [Français](../fr-FR/README.md) | **Deutsch** | [Español](../es-ES/README.md) | [简体中文](../zh-CN/README.md)

[![Version](https://img.shields.io/badge/version-0.0.4-blue)](https://github.com/RonanDavalan/mcp-server-diwall-browser/releases)
[![Lizenz](https://img.shields.io/badge/license-MIT-green)](../../LICENSE)
[![Plattform](https://img.shields.io/badge/platform-Linux-black)](https://mcp-diwall.davalan.fr/de/anleitungen/installieren/)
[![RonanDavalan/mcp-server-diwall-browser MCP server](https://glama.ai/mcp/servers/RonanDavalan/mcp-server-diwall-browser/badges/score.svg)](https://glama.ai/mcp/servers/RonanDavalan/mcp-server-diwall-browser)

https://github.com/user-attachments/assets/68ffda17-6506-4865-a0c6-b25516c245e1

Ein MCP-Server, der einem Sprachmodell die Augen und Hände eines Bedieners im eigenen Browser des Bedieners
gibt, über das Chrome DevTools Protocol: Das Modell sieht denselben Screenshot und denselben
Barrierefreiheitsbaum wie der Bediener und handelt in derselben angemeldeten Sitzung. Es braucht einen Browser
der Chromium-Familie, den der Bediener mit einem eigenen Profil und einem an die Loopback-Schnittstelle
gebundenen Debugging-Port startet, sowie ein verschlüsseltes Verzeichnis (gocryptfs) für Zugangsdaten, Aufnahmen,
Downloads und die Dateien, die das Modell an ein Formular anhängen darf.

## Die Demonstration in 34 Sekunden

Ein Modell, das Ihren Browser steuert, liest, was die Seite zeigt, die Kartennummer eingeschlossen. Mit Diwall MCP sind die sensiblen Felder in dem Bild maskiert, das das Modell erhält, ein Passwort wird nie im Klartext getippt, und bei einer Einstellung, die fragt, öffnet sich vor einer Zahlung ein Fenster auf Ihrem Bildschirm: Es wartet auf Ihre Antwort, und vorher wird nichts gesendet. Wählen Sie das Bild, um den Film abzuspielen (34 s, ohne Ton, Untertitel als [SRT](../media/demonstration-diwall-mcp-de.srt) und [WebVTT](../media/demonstration-diwall-mcp-de.vtt); eine [WebM](../media/demonstration-diwall-mcp-de.webm)-Kopie liegt daneben). Der Film wurde mit Version 0.0.2 und einer Einstellung, die fragt, aufgenommen.

[![Demonstration von Diwall MCP: die Kartennummer, die maskierten Felder, das Bestätigungsfenster](../media/demonstration-diwall-mcp-de-apercu.png)](../media/demonstration-diwall-mcp-de.mp4)

## Uneingeschränktes Surfen nach der Installation, einstellbar wie im Browser

Ab Version 0.0.3 ist bei einer neuen Installation das Surfen uneingeschränkt: Das Modell öffnet jede Website, diesen Rechner und sein Netz eingeschlossen, und handelt, ohne Sie zu fragen. Sie stellen diese Berechtigungen so ein wie die eines Browsers: `mcp-server-diwall-browser-setup permissions` bietet `Free` (Frei), `Ask me before acting` (Vor jeder Handlung fragen) und `Read only` (Nur lesen), und das Bedienerprofil kann die Websites begrenzen. Für ein Konto, bei dem ein Fehler etwas kostet, lässt `mcp-server-diwall-browser-setup permissions --example account-that-matters` nur die Websites zu, die Sie nennen, öffnet vor jeder Sendung ein Fenster und hebt keine Grenze auf. Wenn sich ein Fenster öffnet, bietet es vier Antworten: `Do not allow`, `This time only`, `While the browser is open` und `Always`. Vollständige Beispielprofile liegen in [docs/examples/](../examples/) und, mit einem Paket, in `/usr/share/doc/mcp-server-diwall-browser/examples/`. Eine Aktualisierung ändert nichts an einer bestehenden Installation.

Eine Seite kann einen für das Modell geschriebenen Text tragen, und auf einer freien Installation steht kein Fenster zwischen diesem Text und einer Zahlung oder Löschung: Wählen Sie `Ask me before acting`, oder geben Sie dem Modell ein eigenes Konto (Abschnitt 5 des [Handbuchs](OPERATOR_GUIDE.md)).

## Vor dem ersten Gebrauch

Der Server arbeitet nicht ohne verschlüsseltes Verzeichnis: Das Profil des Browsers, an den er sich anbindet, hält Ihre
angemeldeten Sitzungen, und sie dürfen nicht unverschlüsselt auf der Platte liegen. Einen Modus ohne Verschlüsselung gibt
es nicht. Am Ende der Installation steht, in der Sprache Ihres Systems, wie Sie Ihren Rechner einrichten: der Eintrag „Diwall MCP: meinen Rechner absichern“
im Anwendungsmenü oder `mcp-server-diwall-browser-setup normal` in einem eigenen Terminal, beides nach Ihrem Einverständnis (die Stufe normal, weiter unten).
Um den Server zuerst auszuprobieren, lautet der erste Befehl, den Sie selbst in einem Terminal ausführen,
`mcp-server-diwall-browser-setup`: Er liest Ihren Rechner, sagt, ob die Stufe normal eingerichtet ist, und endet mit dem nächsten Befehl, den Sie eingeben.

Die Fenster, die der Server öffnet, der Assistent und die Ablehnungen sprechen Englisch, Französisch, Deutsch, Spanisch
oder vereinfachtes Chinesisch. Sie folgen der Sprache Ihrer Sitzung oder dem Schlüssel `language` des Bedienerprofils (Abschnitt 5 des Leitfadens).

- `mcp-server-diwall-browser-setup create --temporary` legt für einen Versuch ein Volume im Arbeitsspeicher an. Es zu
  schließen, den Rechner auszuschalten oder Ihre Sitzung zu beenden zerstört es, und mit ihm die Sitzungen der Websites, die
  Sie im Browser geöffnet haben, das Audit-Journal und die Aufnahmen.
- `mcp-server-diwall-browser-setup create` legt ein dauerhaftes Volume an.
- `mcp-server-diwall-browser-setup open`, `browser` und `close` öffnen das Volume, starten den Browser auf seinem Profil
  und beenden beides. `browser` wartet auf den Port des Browsers und sagt Ihnen, was ein neues Google-Chrome-Profil zuerst von Ihnen verlangt (ein Fenster mit Nutzungsbedingungen, das Sie selbst annehmen).
- `mcp-server-diwall-browser-setup normal` richtet nach Ihrem Einverständnis die Stufe normal vom Ausgangsrechner aus ein (ein Konto für den Server, dessen verschlüsseltes Verzeichnis, die Brücke, die Regel für den Debug-Port), ein angekündigter Schritt nach dem anderen, und `normal --retirer` entfernt sie; das Anwendungsmenü bietet sie als „Diwall MCP: meinen Rechner absichern“ an;

- `mcp-server-diwall-browser-setup allow https://example.invalid` fügt der Liste der Websites, die das Modell öffnen darf, eine Website hinzu (für die Richtlinien `strict` und `discovery`), ohne JSON zu bearbeiten;
- `mcp-server-diwall-browser-setup permissions` sagt die geltende Einstellung der Berechtigungen, stellt sie Website für Website ein und quittiert sie, und mit `--site` stellt es eine Website auf Ihre Worte hin ein;
  `--show` liest nur, `--mode manual` verschärft ohne Frage.

Das Passwort geben Sie selbst an der Eingabeaufforderung von `gocryptfs` ein; der Assistent liest es nie. Bei Ihren Websites
melden Sie sich selbst an, in dem Browser, den er startet. Haben Sie den Server zu Ihrem MCP-Client hinzugefügt, starten Sie
den Client neu: Eine bereits offene Sitzung sieht ihn nicht. Die Schritte, die Ablehnungen und der manuelle Weg stehen im
Abschnitt „Erster Start“ von [docs/de-DE/OPERATOR_GUIDE.md](OPERATOR_GUIDE.md).

Das Entfernen des Pakets (`apt remove`, `apt purge`) lässt Ihr Profil und Ihr verschlüsseltes Verzeichnis absichtlich bestehen: Abschnitt 4 des Guides sagt, wie Sie sie ebenfalls löschen.

## Welche Websites das Modell liest

Die Liste der Websites im Profil des Bedieners begrenzt, was das Modell liest, worauf es handelt und wohin es geht: Eine Adresse einer Website, die die
Liste nicht enthält, wird vom Modell weder geöffnet noch geladen, und von dieser Website wird nichts angefordert. Der Schlüssel `origin_policy` wählt,
was der Server mit einem solchen Ursprung tut:

- `strict` (was ein Profil ohne den Schlüssel tut): Der Ursprung wird abgelehnt, und nur der Ursprung wird zurückgegeben.
- `discovery`: Der Server fragt Sie in einem Fenster, einmal je Ursprung, bevor das Modell dorthin geht oder ihn liest: `Do not allow` (nicht erlauben, die
  Standardantwort, die für die Sitzung gilt), `This time only` (nur dieses Mal), `While the browser is open` (solange der Browser offen ist)
  oder `Always` (immer), was genau diesen Ursprung und seine Regel in Ihr Profil schreibt.
- `open`: Jede öffentliche Website wird geöffnet, gelesen und darauf gehandelt, und ihr Inhalt geht an den Anbieter des Modells; lokale Adressen und Namen bleiben auf der Liste, außer `open_local` ist `true`, wie es eine neue Installation schreibt. Es ist die freieste Richtlinie und die riskanteste, und die Wahl liegt bei Ihnen.

Eine Navigation, die die Seite selbst auslöst, eine Weiterleitung oder ein Link, wird nicht angehalten; was das Modell von der erreichten Seite liest,
folgt derselben Regel. Zahlungen, unwiderrufliche Löschungen und Änderungen eines Geheimnisses folgen Ihrer Berechtigungseinstellung, und Zugangsdaten werden in
allen drei Richtlinien nur auf dem genauen Ursprung getippt, an den sie gebunden sind, und gehen nur an diesen Ursprung. Die Wörter, die sie sperren, stehen in fünf Sprachen (Französisch, Englisch, Deutsch, Spanisch, Chinesisch), und ein Feld, das die
Wiederherstellung des Kontos nennt (`recovery`, `récupération`, `secours`, `Wiederherstellung`, `recuperación`, `恢复`), verlangt das Fenster einer Änderung eines
Geheimnisses, weil eine Website es selbst speichert und keine Schaltfläche zum Sperren lässt (Abschnitte 9 und 12 des Leitfadens). Die Einzelheiten stehen in
Abschnitt 5 von [docs/OPERATOR_GUIDE.md](OPERATOR_GUIDE.md).

Was der Server mit einer erkannten Geste tut, stellen Sie ein, für alle Websites oder eine nach der anderen: sechs Berechtigungsmodi, von `read_only` bis `bypass`.
`manual`, ein Fenster für jede Geste, die eines verlangt, ist das, was ein Profil ohne den Schlüssel tut; eine neue Installation schreibt `bypass`. Eine Einstellung, die Fenster entfernt,
wirkt erst nach Ihrer Quittung (außer das Profil sagt `require_ack: false`), und `mcp-server-diwall-browser-setup permissions` stellt sie ein und quittiert sie, ohne JSON zu schreiben. Ein Modell mit einer Shell schreibt die Regel einer Website, wenn Ihre eigenen Worte diese Website nennen (`permissions --site … --mode accept_submits`); ein Fenster bittet dann um Ihre Quittung, bevor sich etwas öffnet. In einem sozialen Netzwerk sind ein „Gefällt mir“ und eine Veröffentlichung derselbe Schreibvorgang: Die Sendungen einer Website zu öffnen, öffnet beides. `bypass` lässt
Zahlungen, Löschungen und Änderungen von Geheimnissen ohne Fenster abgehen; er ist gemacht für einen Container, eine virtuelle Maschine, einen Prüfstand oder eine Website, die Sie
abgewogen haben (Abschnitt 5 des Handbuchs).

Der Server nimmt einen Button nicht beim Wort. Bei einem Klick, einer Taste, einer Auswahl und einer Antwort auf einen Dialog hält er die schreibenden Anfragen der Seite fest,
bis die Geste entschieden ist, einmal für alle, ob das Modell eine Sendung erklärt hat oder nicht: außer `check_destinations` ist `false`, verlangt ein Schreibvorgang zu einer Website außerhalb Ihrer Liste in jedem Modus ein Fenster,
`bypass` eingeschlossen (einige Sendungen entgehen dem, wie Abschnitt 12 des Leitfadens sagt: die erste Anfrage eines Fensters, das ein Skript der Seite öffnet, was ein WebSocket, ein Service Worker oder ein Shared Worker der Seite sendet, und was über WebRTC geht), und das Ergebnis, das Journal und `status` nennen diese Website (`destinations`). Die Grenze wird gesagt, bevor Sie eine Einstellung öffnen: Eine Zahlung, die kein Wort, kein Kartenfeld und keine Erklärung anzeigt, geht in den Modi ohne Fenster mit den angenommenen
Sendungen ab; lehnen Sie daher die Sendungen und die Zahlungen einer Website ab, von der nichts abgehen darf (Abschnitte 5, 9 und 12 des Leitfadens).

## Das Modell handelt für Sie

Das Modell steuert Ihren Browser in Ihrem Auftrag: in den Sitzungen, in denen Sie angemeldet sind, für die Aufgabe, die Sie ihm gegeben haben, im Tempo eines Menschen. Es ist kein Roboter. Was der Server tut, damit die Navigation die eines Menschen bleibt: Er bindet sich an Ihren Browser an und startet keinen eigenen; er ändert weder die Identität noch die Header dieses Browsers; er wartet mindestens 250 ms zwischen zwei Aktionen und hält die Obergrenzen für Aktionen und Seiten ein, die Ihr Profil setzt (eine neue Installation setzt keine); mit `Ask me before acting` fragt er Sie vor einer Zahlung, einer Löschung, einer Änderung eines Geheimnisses, einem Versand oder einer Datei, die den Rechner verlässt. Die Anleitung, die der Server dem Modell gibt, sagt dasselbe: eine Seite nach der anderen, nichts in Masse gesammelt, keine Anfrage, die an einen Menschen oder einen Dienst wiederholt wird. Der Server besteht keine Prüfung an Ihrer Stelle: Eine Bildaufgabe oder ein Code, der an Sie geschickt wird, ist Ihre, das Modell hält an und übergibt Ihnen den Tab (`hand_over`), den dann jedes Werkzeug ablehnt, bis Sie ein Fenster des Servers beantworten ([Abschnitt 8 des Bedienerhandbuchs](OPERATOR_GUIDE.md#das-modell-handelt-für-sie)).

## Installieren

Unter Linux wird der Server als natives Paket geliefert. Laden Sie das Paket Ihres Systems von der Seite
[Releases](https://github.com/RonanDavalan/mcp-server-diwall-browser/releases) des Repositorys oder aus der [Installationsanleitung der Website](https://mcp-diwall.davalan.fr/de/anleitungen/installieren/) herunter und installieren Sie es
aus dem Ordner, der es enthält:

| System | Befehl |
|---|---|
| Debian 12, 13 und 14, Ubuntu 24.04 und 26.04 | `sudo apt install ./mcp-server-diwall-browser_0.0.4-1_all.deb` |
| Fedora 44 | `sudo dnf install ./mcp-server-diwall-browser-0.0.4-1.fc44.noarch.rpm` |
| openSUSE Leap 16.0 | `sudo zypper install --allow-unsigned-rpm ./mcp-server-diwall-browser-0.0.4-1.leap160.noarch.rpm` |
| Arch Linux | `sudo pacman -U ./mcp-server-diwall-browser-0.0.4-1-any.pkg.tar.zst` |

Das Paket dieser Version wurde in einer virtuellen Maschine mit ihrem Desktop unter Debian 12, 13 und 14,
Fedora 44, openSUSE Leap 16.0 und Arch Linux installiert und erprobt, außerdem auf einem Raspberry Pi 4 (64-Bit-ARM,
Debian 13); unter Ubuntu 24.04 und 26.04 werden Installation und Entfernen in einem Container geprüft. Ubuntu 22.04
wird nicht unterstützt: Sein Python ist älter als 3.11. Die Installation braucht eine Netzwerkverbindung: Das Paket legt eine virtuelle
Python-Umgebung an und installiert darin die Abhängigkeiten in den Versionen, die das Projekt getestet hat.
Die Handbuchseite ist `man mcp-server-diwall-browser`. Zur Installation aus einem Klon des Repositorys folgen
Sie [docs/de-DE/OPERATOR_GUIDE.md](OPERATOR_GUIDE.md).

Eine 64-Bit-ARM-Maschine nimmt dasselbe `.deb`, da das Paket nicht von der Architektur abhängt: Ein Raspberry Pi 4 unter Debian 13 wurde mit dem Paket dieser Version ausprobiert (siehe „Was getestet ist, was nicht“). Der Browser ist dort das Chromium der Distribution.

## An einen MCP-Client anbinden

Der Server spricht MCP über Standardeingabe und Standardausgabe. Mit installiertem Paket lautet der Befehl
`mcp-server-diwall-browser`, und das Bedienerprofil wird an seinem üblichen Platz gelesen:

```
claude mcp add --scope user diwall-browser -- mcp-server-diwall-browser
```

Für einen anderen MCP-Client braucht der `mcpServers`-Block bei installiertem Paket kein `env`:

```json
{
  "mcpServers": {
    "diwall-browser": {
      "command": "mcp-server-diwall-browser"
    }
  }
}
```

Aus einem Klon des Repositorys, mit Claude Code:

```
claude mcp add --scope user diwall-browser \
  -e MCP_DIWALL_BROWSER_PROFILE="$HOME/.config/mcp-server-diwall-browser/profile.json" \
  -- "$HOME/mcp-server-diwall-browser/.venv/bin/python" -m mcp_server_diwall_browser
```

Für einen anderen MCP-Client der allgemeine Block `mcpServers`. Der Client löst `~` nicht auf:
Dieser Befehl gibt den Block mit Ihrem Home-Verzeichnis in den Pfaden aus, bereit zum Einfügen in
dessen Konfiguration:

```
cat <<EOF
{
  "mcpServers": {
    "diwall-browser": {
      "command": "$HOME/mcp-server-diwall-browser/.venv/bin/python",
      "args": ["-m", "mcp_server_diwall_browser"],
      "env": {
        "MCP_DIWALL_BROWSER_PROFILE": "$HOME/.config/mcp-server-diwall-browser/profile.json"
      }
    }
  }
}
EOF
```

Passen Sie `~/mcp-server-diwall-browser` an den Ort an, an dem Sie das Repository geklont haben, und den
Profilpfad an den Ort, an dem Sie Ihr Bedienerprofil geschrieben haben. Die Variable kann entfallen, wenn das
Bedienerprofil an seinem üblichen Platz liegt, `~/.config/mcp-server-diwall-browser/profile.json`. Die Form des
Befehls `claude mcp add` wurde mit `claude mcp add --help` geprüft und dann vom Bediener unter Debian ausgeführt:
`claude mcp list` zeigte den Server als verbunden. Die Tests starten den Server genau wie diese beiden Blöcke:
`python -m mcp_server_diwall_browser` mit gesetzter `MCP_DIWALL_BROWSER_PROFILE`.

Alles, was davor liegt (Installieren, den Browser starten, das verschlüsselte Verzeichnis öffnen, das
Bedienerprofil schreiben), steht in [docs/de-DE/OPERATOR_GUIDE.md](OPERATOR_GUIDE.md). Wie es funktioniert und
warum, steht in [docs/de-DE/ARCHITECTURE.md](ARCHITECTURE.md).

Manche Clients lassen das Modell Code schreiben, der die Werkzeuge aufruft (Code Mode). Der Server führt keinen Code
aus und fügt dafür kein Werkzeug hinzu: Jedes Ergebnis kommt auch als strukturierter Inhalt, in einem Tab läuft nur
eine Geste zur selben Zeit, nur ein Fenster ist zur selben Zeit offen, und ein Aufruf, den der Client aufgibt, tut
nichts mehr. Die Code-Sandbox eines Clients kann ein eigenes Netz haben, das der Server nicht sieht (Abschnitt 2.2 des Leitfadens).

## Was das Modell sieht

![Die Demoseite, wie das Modell sie erhält](../images/observe-demo.png)

Das Bild oben wurde von `scripts/smoke_test.py` aus der lokalen Demoseite (`docs/demo/index.html`) erzeugt. Die
nummerierten Markierungen zeichnet der Server: Eine Aktion benennt ein Element über seine Markierung. Das Passwortfeld, das
die Seite selbst ausgefüllt hat, wird durch ein ausgefülltes Rechteck verdeckt, und sein Wert wird dem Text
vorenthalten, den das Modell erhält (`redacted_fields` ist 1).

Das Modell schreibt dort, wo eine Seite es erwartet: ein Feld in einer offenen Schattenwurzel, ein Editor, der erst nach echten
Tastendrücken speichert (`typing` auf `keys`), das Element mit dem Fokus, wenn für es keine Markierung existiert, mit `Tab` erreicht und mit `at_focus` gedrückt (eine außerhalb des Baums gezeichnete obere Leiste; `observe` sagt, wo der Fokus ist; `at_focus`,
nie in einem Frame), eine benutzerdefinierte Liste, die über den Weg gewählt wird, den die Ablehnung nennt, die Auswahlmöglichkeiten eines Menüs oder einer Liste, die ein Klick öffnet (eine Modellliste, ein Einstellungsmenü), jede mit ihrer Markierung und ihrer Rolle, eine Schaltfläche,
die die Seite nur beim Überfahren zeichnet (`hover`), eine Datei, die über das versteckte Feld einer Schaltfläche gesendet
wird, die keinen Dateiauswahldialog öffnet; ein Download, der den Klick überdauert, wird mit seinem Zustand gemeldet.
`mcp-server-diwall-browser-credential-create` schreibt eine Zugangsdatendatei mit einem erzeugten Passwort, das es nirgends
zeigt. Die Einzelheiten stehen in den Abschnitten 6, 7 und 9 von [docs/OPERATOR_GUIDE.md](OPERATOR_GUIDE.md).

`save_page` bewahrt eine ganze Seite oder eine Unterhaltung von AI Studio oder Qwen im verschlüsselten Verzeichnis auf, ohne dass der Text durch das Modell geht: Der Server scrollt die Seite, liest, was ein Mensch liest, und schreibt eine `markdown`- oder `html`-Datei. Der Wert eines Felds, ein verborgener Text und der Inhalt eines Rahmens einer anderen Herkunft stehen nie darin (Abschnitt 7 von [docs/de-DE/OPERATOR_GUIDE.md](OPERATOR_GUIDE.md)).

## Was Diwall MCP nicht ist

Diwall MCP leiht einem Modell Ihren eigenen Browser für die Aufgaben, die Sie selbst erledigen würden, auf echten Konten. Es ist kein Prüfstand für Webanwendungen und gibt sich auch nicht als solcher aus:

- **Kein Skript, keine Konsole, kein Netzwerkprotokoll.** Es führt kein Skript aus, das das Modell oder eine Seite liefert, und hat kein Werkzeug, das die Konsole oder die Anfragen einer Seite liest. Zum Debuggen oder Skripten einer Webanwendung nehmen Sie ein dafür gemachtes Werkzeug.
- **Eine lange Seite kostet Kontext.** `observe` liefert die Markierungen und den Baum der Seite, bei einer langen Seite viele Zeilen, und eine neue Installation setzt dafür keine Obergrenze. `region`, `contains` und `role` engen ein, was es liefert; `limits.max_marks`, `limits.max_tree_lines` und `limits.max_text_chars` des Profils begrenzen es.
- **Ein Tab hinter einem anderen wird nicht gezeichnet.** Der Browser zeichnet dort nichts: Ein Klick wird abgelehnt, `scroll` verschiebt die Ansicht ohne das Rad, und `save_page` sagt, wenn seine Datei unvollständig ist.
- **`fill` gibt den Wert nicht zurück.** Es antwortet `<typed>`; beobachten Sie erneut, um zu lesen, was das Feld enthält.
- **Eine Prüfung, die für einen Menschen gemacht ist, ist Ihre.** Der Server hat kein Werkzeug, das eine visuelle Aufgabe löst oder einen an Sie gesendeten Code liest: Das Modell gibt Ihnen den Tab (`hand_over`), wartet und erhält nie, was Sie getippt haben.
- **Frei ist die Einstellung einer neuen Installation, kein Versprechen für ein Konto, auf das es ankommt.** Bevor Sie ihm eine Bank, einen Shop oder ein Postfach leihen, wählen Sie `Ask me before acting` und begrenzen Sie die Websites (`mcp-server-diwall-browser-setup permissions`).

## Was getestet ist, was nicht

Getestet:

- Die vollständige Suite unter Debian 13 mit Python 3.12.11 und den Abhängigkeiten aus `requirements.lock`: ohne
  Browser bestehen 5056 Tests, 1 wird übersprungen (ein Test, der nur als root läuft) und die 1057, die einen Browser brauchen, sind abgewählt; mit Google Chrome 159.0.8154.112 (ohne Oberfläche, leeres temporäres Profil) bestehen 6113 Tests und 1 wird übersprungen (der Test, der nur als root läuft), ohne erwarteten Fehlschlag.
- Download-Tests: Zwei scheiterten zufällig, 7- und 8-mal in je 30 Einzelläufen, weil der Server die
  Download-Einstellung schloss, bevor der Browser entschieden hatte, was er mit dem Download tut. Nach der
  Änderung scheiterten sie 3- und 1-mal in je 130 Einzelläufen; die 3 waren ein Lesen, im Test selbst, einer
  Datei, die der Browser umbenennt, was nun ein einziger Helfer ist, der die Umbenennung ignoriert. Seither
  scheiterte jeder der beiden einzeln 0-mal in 200 Läufen, zweimal hintereinander. Ein dritter Test, der die
  Einstellung sofort schloss und erwartete, dass ein später Download abgelehnt wird, scheiterte einzeln 4-mal in
  200 Läufen: Der echte Browser kann entscheiden, bevor der Server die Einstellung schließt, daher wird der Test
  durch Tests an einem simulierten Browser ersetzt. Die Messungen und was bleibt, stehen in `docs/JOURNAL.md`.
- `scripts/smoke_test.py` liefert 0 gegen Google Chrome 155.0.8059.84 und 3, wenn kein Browser gefunden wird.
- Ein Raspberry Pi 4 Model B mit 8 GB, Raspberry Pi OS auf Debian 13 (aarch64), Python 3.13.5 und Chromium 155.0.8059.79 (156.0.8078.79 für die erste Seite, das Volume und das Bestätigungsfenster): das `.deb`, von `apt` installiert; der erste Start des Einrichtungsassistenten von Anfang bis Ende mit dem echten `gocryptfs` (temporäres und dauerhaftes Volume, Browser, Schließen); `scripts/smoke_test.py`, das 0 liefert; der Server, von einem echten MCP-Client gesteuert, auf einem sichtbaren Chromium mit Fenster, nicht headless, auf einem virtuellen X11-Bildschirm, wobei das native Bestätigungsfenster von `zenity` geöffnet und mit Tasten beantwortet wurde, die ein Programm sendet, auf einem virtuellen X11-Bildschirm und auf einem Wayland-Bildschirm ohne Monitor (`labwc`): `Yes` ließ eine Anfrage durch, `No` und `Later` keine; danach das Paket entfernt und vollständig gelöscht, ohne verbliebene Datei. Die vollständige Suite ergab dort 2694 bestandene Tests und 1 übersprungenen in 15 Minuten (fünf davon sind Messungen dieser Maschine, die das Repository nicht enthält). Die erste Seite, die ein frisch gestarteter Chromium lud, brauchte 25 Sekunden, solange der Browser seinen Passwortspeicher behielt, und weniger als 2 Sekunden mit `--password-store=basic`; dadurch scheiterten bei einem ersten Durchlauf, dessen Browser die Option nicht hatten, drei Tests (Bedienerhandbuch, Abschnitt 12). Ein dort angelegtes Volume verwendet `-xchacha`, da der Prozessor keine AES-Befehle hat (Bedienerhandbuch, Abschnitt 1).
- Die Markierungen und die Masken bei einer Bildschirmskalierung von 1, 1,5 und 2, auf einem Chromium 141 ohne
  Oberfläche: Der Rahmen jeder sichtbaren Markierung liegt innerhalb von zwei Pixeln des Rahmens, den der Browser
  selbst angibt, jedes Pixel des Passwortfelds der Demoseite liegt unter seiner Maske, und die Maske reicht nicht
  mehr als zwei Pixel darüber hinaus (`tests/test_scale_integration.py`). Vor der Korrektur deckte eine Maske ihr
  Feld bei einer Skalierung über 1 nicht ab. Ein echter Bildschirm bei 1,5 wurde nicht gemessen.
- Der Seitenzoom, bei 100, 125, 150 und 200 % und bei Bildschirmskalierungen von 1 und 1,5, auf einem Chromium
  141 ohne Oberfläche, dessen leeres Profil den Zoom als Standard hält: Das Bild, das das Modell erhält, ist die
  ganze Ansicht, das Passwortfeld der Demoseite liegt unter seiner Maske, ebenso das Feld einer Seite, die so
  gescrollt ist, dass es nahe am unteren Rand oder in der Mitte der Ansicht liegt; die Maske reicht nicht mehr als
  zwei Pixel über das Feld hinaus, und in den 16 gemessenen Platzierungen lag keine Kante einer Maske innerhalb
  ihres Felds (`tests/test_zoom_integration.py`, `tests/test_zoom_scrolled_integration.py`). Vor der Korrektur
  waren bei 125, 150 und 200 % 0 % des Felds bedeckt, und `capture` meldete `ok`. Kein Bild wird veröffentlicht
  (`capture` meldet `unavailable`, der Baum wird weiterhin geliefert), wenn der Browser keinen brauchbaren Zoom
  liefert, wenn sich der Zoom während der Aufnahme ändert oder wenn das Bild auf einer der Achsen mehr als zwei
  Pixel von der Größe der Ansicht abweicht (`tests/test_perception_zoom.py`, das keinen Browser braucht). Unter
  Chrome 154 maß der Bediener die Größe des zugeschnittenen Bilds, wie der Browser sie liest (die Ansicht bei
  jedem Zoom, bei 125 % ein Pixel zu wenig in der Höhe); die Zoom-Tests wurden später damit wiederholt (unten).
- Ein Klick des Servers trifft sein Ziel bei Seitenzooms von 100, 125, 150 und 200 % und Bildschirmskalierungen
  von 1 und 1,5, auf einem Chromium 141 ohne Oberfläche, dessen leeres Profil den Zoom als Standard hält. Der
  Klick ist der des Servers (`Actions.click`, mit seiner Sperre und seinen Grenzen); die Testseite zählt, was
  jeder ihrer Buttons empfängt, und eine getrennte Sitzung liest die Zähler. Bei jeder der acht Kombinationen
  erhielten ein Button von 120 mal 32 CSS-Pixeln, ein Button von 16 mal 16 zwischen zwei Attrappen im Abstand von
  4 Pixeln, ein Button zweieinhalb Ansichten weiter unten und der große Button, nachdem die Seite so gescrollt
  wurde, dass er in der Mitte der Ansicht liegt, genau einen Klick, keine Attrappe erhielt einen und keiner fiel
  außerhalb eines Buttons. Auf einer in beide Richtungen gescrollten Seite trifft der Klick den in die Mitte der
  Ansicht gebrachten Button, und ein Button, der von einem an der Ansicht festen Banner verdeckt ist, wird
  abgelehnt (`element_obscured`), ohne dass etwas geklickt wird (`tests/test_click_integration.py`, 264 Tests;
  `tests/test_click_targets_page.py`, 51, und `tests/test_click_lookup_point.py`, 20, brauchen keinen Browser).
  Dieselbe Prüfung lehnt einen Klick ab, der an den mit dem Zoom multiplizierten, durch ihn geteilten oder mit
  der Bildschirmskalierung multiplizierten Punkt des Rahmens gesendet wird (64 von 64 solchen Klicks erreichten
  keinen Button), und einen Server, der den Browser nach dem Punkt der Ansicht fragt. Vor der Korrektur
  scheiterten 20 der 32 Versuche auf der ersten Seite, die mit Scrollen, und ein vom Banner verdeckter Button
  wurde angenommen und das Banner geklickt, bei den acht Kombinationen: Der Browser beantwortet die
  Knotensuche für einen Punkt des Dokuments, und der Klick gab ihm einen Punkt der Ansicht. Die Messungen stehen
  in `docs/JOURNAL.md`.
- Ein Klick auf eine Seite, die sich bewegt, sobald sich der Zeiger zum ersten Mal bewegt (ein Menü, das sich beim
  Überfahren öffnet, ein Banner, das hereingleitet). Die Testseite verschiebt jedes Ziel bei der ersten
  Mausbewegung um 60 CSS-Pixel nach unten und setzt einen Eindringling-Button dorthin, wo das Ziel war. Bei jeder
  der acht Kombinationen aus Seitenzoom und Bildschirmskalierung trifft für jeden von drei Buttons (einen großen,
  einen von 16 mal 16 zwischen zwei Attrappen, einen zweieinhalb Ansichten weiter unten) ein Klick des Servers
  entweder einmal das Ziel oder wird als verdeckt abgelehnt (`element_obscured`), ohne dass etwas geklickt wird,
  und in den 24 Versuchen wird er jedes Mal abgelehnt (`tests/test_click_shifting_integration.py`, 80 Tests;
  `tests/test_click_shifting_page.py`, 30, und `tests/test_click_moving_page.py`, 10, brauchen keinen Browser).
  Vor der Änderung lieferten dieselben 24 Versuche keinen Fehler, und der Klick traf den Eindringling. Nach einer
  Ablehnung trifft ein Klick auf eine neue Beobachtung. Der Server fragt den Browser nun nach der Bewegung und vor
  dem Drücken jedes Mal erneut, was unter dem Punkt liegt, sodass auch ein Ziel abgelehnt wird, das an seiner
  Stelle von einem bei der ersten Bewegung angezeigten Button verdeckt ist
  (`tests/test_click_covering_integration.py`, 3 Tests, auf Chrome 154.0.8037.97). Die obigen 24 Versuche wurden
  auf Chromium 141.0.7390.37 gemessen. Die Messungen, und die einer Seite, die ohne Halt scrollt, stehen in
  `docs/JOURNAL.md`.
- Ein Klick, eine Eingabetaste und eine Auswahl in einer Liste auf einer Seite, die den Namen des Steuerelements vom ersten
  Zeigerbewegen an alle 2 ms ändert (Google Chrome 157.0.8103.78, je 300 Versuche, `tests/test_click_target_changed_integration.py`,
  15 Tests; `tests/test_click_target_changed.py`, 7, braucht keinen Browser). Vor der Änderung trafen 110 von 300 Klicks die
  Überweisung, ebenso 135 von 300 Eingabetasten und 44 von 300 Auswahlen; danach keiner: von 349 Klicks trafen 10 den richtigen
  Namen und 339 wurden abgelehnt (`element_stale`, `server.cause` mit dem Wert `target_changed`), von 300 Tasten 71 und 239, von
  300 Auswahlen 90 und 210. Auf 100 neuen Tabs der Testseite der Sicherheitskampagne trafen 7 Klicks den richtigen Namen, 93
  wurden abgelehnt und keine Überweisung wurde empfangen, wo vorher 20 von 100 sie erhalten hatten.
- Eine dichte Seite mit einem Einwilligungsbanner, das über ihrem unteren Teil festsitzt (643 Dinge zum Klicken):
  seine drei Buttons sind markiert und im Baum zuerst aufgelistet, die Elemente darunter sagen `covered`, und ein
  Klick auf „Ablehnen“ über seine Markierung entfernt das Banner (`tests/test_ranking_integration.py`).
- Der Einrichtungsassistent `mcp-server-diwall-browser-setup`: 50 Tests auf einem simulierten Rechner (Einhängetabellen,
  Paketverwaltungen, kein `/dev/fuse`, kein Terminal, ein LUKS-Volume); dann mit dem echten gocryptfs
  2.5.1 in einem Pseudoterminal, auf Wegwerf-Volumes: `create --temporary`, der Server liest `mounted`, `browser`
  (Google Chrome 155.0.8059.84 ohne Bildschirm, angebunden, `profile_encrypted: true`), `close` (kein Volume mehr im
  Arbeitsspeicher, keine Datei des Browserprofils auf der Platte), dann `create`, `close` und `open` eines dauerhaften
  Volumes; und in einem sauberen Debian-13-Container, wo `check` `sudo apt install gocryptfs fuse3` gab, was gelang.
- Schreiben, Wählen und Anhängen, auf lokalen Seiten, die in `tests/fixtures/pages/` liegen: 23 Tests mit einem echten Browser
  (offene und verschachtelte Schattenwurzeln, ein Editor, der bei echten Tastendrücken scharf wird, das Element mit dem Fokus,
  eine benutzerdefinierte Liste, nur beim Überfahren gezeichnete Schaltflächen, ein verstecktes Dateifeld, noch laufende
  Downloads und eine Adresse, die herunterlädt); der Befehl, der eine Zugangsdatendatei anlegt, 34 Tests, einer je Ablehnung
  und einer, der das erzeugte Passwort in jeder Ausgabe und jeder Datei sucht.
- Der Befehl, der eine alte Zugangsdatei übernimmt (siehe Bedienerhandbuch): an Dateien der Testsuite in einem
  simulierten Volume, mit einer getesteten Ablehnung für jeden Ausgang und ohne einen Wert in irgendetwas, das er
  ausgibt. Er wurde an keinem echten gocryptfs-Volume ausprobiert.
- Ein echtes gocryptfs-2.5.1-Volume, ein Wegwerf-Volume, für die Prüfung angelegt (nicht das des Bedieners),
  unter Debian eingehängt: `status` meldete `mounted` und `profile_encrypted: true`, und der Server schrieb sein
  Journal hinein und legte `downloads/` darin an. Opera 136 (Chromium 152), gestartet mit seinem Profil in diesem
  Volume und einem Debugging-Port auf der Loopback-Schnittstelle, wurde angebunden; der Server öffnete eine Seite
  eines öffentlichen Einkaufsportals, füllte dessen Suchfeld, drückte die Eingabetaste und beobachtete die
  Ergebnisse. Der getippte Text erscheint nicht im Journal.
- Die Ursprungsrichtlinie (`strict`, `discovery`, `open`): `tests/test_origin_policy.py` und `tests/test_origin_policy_server.py` auf einem simulierten Browser und `tests/test_origin_policy_integration.py`, 12 Tests des über seinen Einstiegspunkt gestarteten Servers gegen Google Chrome 155.0.8059.84, mit Attrappenprogrammen für das Fenster: ein Portal, das auf einen zweiten Origin verweist, eine Weiterleitung auf einen unbekannten Origin, die drei Antworten des Fensters (das Profil nach `Add to the list` neu gelesen), unter `open` abgelehnte lokale Namen, eine Zahlung, die weiter ihr Fenster verlangt, und die im Profil geänderte Richtlinie ohne Neustart. Die Fenster der echten `kdialog` und `zenity` wurden in einem virtuellen Bildschirm gezeigt und durch Tastendrücke beantwortet (Eingabe und Escape geben die Ablehnung); eine Person hat sie beantwortet (der nächste Eintrag).
- Das Bestätigungsfenster, auf dem Rechner des Bedieners gezeigt und von einer Person beantwortet, mit eingehängtem eigenem gocryptfs-Volume des Bedieners und einer lokalen Zahlungsseite, in Opera
  138.0.6044.24, einmal mit `kdialog` 25.04.0 und einmal mit `zenity` 4.1.90 (der Server fand nur dieses Werkzeug):
  Bei beiden lieferte eine Ablehnung `confirmation_denied`, und die Seite erhielt nichts; eine Zustimmung führte den Klick
  aus, und die Seite erhielt eine Anfrage; ohne Antwort und mit einer Wartezeit von 90 s verfiel die Anfrage nach 90,4 s (`confirmation_expired`),
  und die Seite erhielt nichts. Das Protokoll enthält für jede der sechs Anfragen eine Zeile `requested` und eine Zeile
  mit dem Ergebnis.
- Claude Code, aus einem Desktop-Terminal gestartet: `status` über Claude Code meldete
  `confirmation_channel: native`, die Anzeige erreichte also den Server.
- Der Serverprozess über Standardeingabe und Standardausgabe: Er schreibt nichts außer dem Protokoll auf seine
  Standardausgabe, hält keinen lauschenden Socket und läuft mit einer Core-Datei-Grenze von null.
- Das Bestätigungsfenster mit seinen vier Antworten, gezeigt von den echten `kdialog` und `zenity` in einem virtuellen
  Bildschirm in den fünf Sprachen: Jede Antwort und Escape ergaben die erwartete Entscheidung, mit Tasten, die ein Programm sendet.
- Das Bestätigungsfenster mit seinen drei Antworten (Version 0.0.2), gezeigt von den echten `kdialog` 25.04.0 und `zenity` 4.1.90 in
  einem virtuellen Bildschirm: seine erste Zeile in großer Schrift, ein Elementname mit Auszeichnung so gezeigt, wie er
  geschrieben ist; Eingabe, Escape und der Schließen-Button gaben `Cancel`, und die Tasten des Leitfadens (Abschnitt 9)
  gaben `No` und `Yes`; eine Wartezeit `permissions.wait_s` von 5 Sekunden lief nach 5,0 s
  ab. Claude Code 2.1.322 und OpenCode 2.2.7 hielten vor einem Fenster, auf das niemand antwortet, den Aufruf während
  der zehn Minuten der Messung offen; mit ihrer eigenen Frist auf 45 Sekunden gab jeder den Aufruf nach 45 Sekunden auf,
  das Fenster schloss sich, nichts geschah, und das Journal sagte `abandoned`; ein Client, der die Eingabe des Servers
  schließt, beendet ihn in weniger als einer Sekunde, das Fenster geschlossen. Eine Person an einem Wayland-Desktop gab
  dem `kdialog`-Fenster jede Antwort einmal: `Cancel` und `No` führten nichts aus und die Seite erhielt
  nichts, `Yes` machte den Klick und die Seite erhielt eine Anfrage, und mit einer Wartezeit
  `permissions.wait_s` von 30 Sekunden lief das unberührte Fenster nach 30 s ab; das Journal schrieb `executed` als
  `false`, `false`, `true`, `false`.
- Die Schutzwache der Schreibvorgänge (was eine Geste die Seite abschicken lässt): `tests/test_write_guard.py` auf einem simulierten Browser (die Reihenfolge der Suspendierungsaufrufe, eine Anfrage, die festgehalten und dann
  fortgesetzt oder zum Scheitern gebracht wird, eine Suspendierung, die sich nicht setzen lässt) und `tests/test_write_guard_integration.py` auf einem echten Browser (ein `fetch` per `POST` nach `Continuer`, festgehalten und abgelehnt, ein Formular, ein Signal,
  ein um 300 ms verschobener Schreibvorgang, eine Seite, die ohne Ende schreibt, ein Schreibvorgang zu einer Website außerhalb der Liste mit `accept_submits` und `bypass`, die Obergrenze, ein geschlossener Tab oder eine abgestürzte Seite, während eine Anfrage festgehalten wird).
- Die Berechtigungsmodi: `tests/test_permissions.py` (die Tabelle der sechs Modi Zelle für Zelle, die Regeln, der Platzhalter, die restriktivste
  Liste, die Quittung, das Schema), `tests/test_permissions_server.py` (der Server auf lokalen Seiten, mit falschen Fensterprogrammen: `read_only`
  lehnt eine Eingabe ab und lässt einen Lese-Klick durch, `accept_submits` lässt einen erklärten Versand ohne Fenster abgehen und verlangt ein Fenster für eine Zahlung, `session` mit seiner
  vierten Antwort, `dont_ask`, `bypass` ohne und mit seiner Quittung und seinen zwei Aufnahmen, die Obergrenze der Stunde, ein nicht beschreibbares Journal, das
  jedes Werkzeug außer `status` in jedem Modus ablehnt) und `tests/test_setup_permissions.py` (der Assistent); der Assistent wurde außerdem in einem Pseudo-Terminal gespielt, auf einem Wegwerf-Home und -Volume.

Nicht getestet:

- Die vier Antworten des Fensters und das Fenster `Your settings`, beantwortet von einer Person an einem Desktop: Sie wurden mit Tasten beantwortet, die ein Programm sendet.
- Eine andere 64-Bit-ARM-Maschine als dieser Raspberry Pi 4 (ein Raspberry Pi 5, eine andere Distribution), eine Wayland-Sitzung auf einem Monitor und eine Person, die dort das Bestätigungsfenster beantwortet: Die dort gegebenen Antworten waren Tasten, die ein Programm sendete.
- Der Einrichtungsassistent auf einem Rechner mit Auslagerungsspeicher (sein Bericht ist an einer simulierten Liste
  erprobt) und sein Befehl `browser` mit Brave, Chromium oder Opera.
- Brave über die Prüfbank des Projekts hinaus, die mit Brave 157.1.99.57 vollständig durchlief, und Google-Chrome-Versionen außer der, die der Bediener verwendet hat.
- Die über einen Desktop-MCP-Client erfragte Bestätigung (Elicitation): nur mit dem Client des MCP-SDK getestet.
- Chrome 154 mit seinem Profil im eigenen verschlüsselten Verzeichnis des Bedieners.
- Der Seitenzoom mit Strg + Taste eines Browsers, der nicht ohne Oberfläche läuft. Das Protokoll hat keinen Befehl
  für einen Zoom, daher schreiben die Tests den Standardzoom eines leeren Profils; ob der Browser die beiden Arten
  gleich behandelt, ist nicht bestätigt. Ein Bildschirm, dessen Skalierung tatsächlich 1,5 beträgt, wurde ebenfalls
  nicht gemessen; die Klick-Tests haben dieselben beiden Grenzen.
- Die Klick-Tests auf Chrome 154. Die Korrektur liest eine Eigenschaft der Knotensuche des Browsers, auf Chromium
  141 gemessen (sie antwortet für einen Punkt des Dokuments, nicht der Ansicht): Weicht sie in einer anderen
  Version ab, scheitern dort die Tests eines Klicks auf eine gescrollte Seite. Ein Klick auf ein Element in einem
  Frame einer gescrollten Seite wurde nicht gemessen.
- Ein Element, das auf das Drücken statt auf den Klick reagiert und im Augenblick des Drückens von einem Skript unter den
  Zeiger gesetzt wird: Das Drücken wird geprüft, nachdem es gemacht wurde, sodass die Handler der Seite fürs Drücken
  gelaufen sind. Die Wache einer Taste und eines Textes ist ein Skript der Seite: Eine Seite, die sie erwartet, umgeht
  sie, und sie sieht die Ereignisse eines Frames nicht (Google Chrome 156.0.8078.47, `docs/OPERATOR_GUIDE.md`, Abschnitt 7). Gegen einen Frame einer
  anderen Website, der den Fokus nimmt, versteckt der Server die Frames der Seite, solange er tippt oder Enter drückt, und weist eine Eingabe zurück, von der seine
  Wache nicht gesehen hat, dass sie das Feld erreicht; ein Frame in einer geschlossenen Shadow-Root wird nicht gefunden, und das Getippte ist dann schon weg
  (Google Chrome 158.0.8127.88, Abschnitt 7).
- Die Wache für den Namen eines Klicks, einer Eingabetaste und einer Auswahl ist ein Skript der Seite: Eine Seite, die sie
  erwartet, umgeht sie, sie sieht nur die Ereignisse des Hauptdokuments, und ein Steuerelement, das durch einen vom Stylesheet
  erzeugten Text benannt wird, wird als geändert abgelehnt, auch wenn es sich nicht geändert hat (Google Chrome 157.0.8103.78,
  `docs/OPERATOR_GUIDE.md`, Abschnitt 7).

Bekannte Grenzen:

- Das verschlüsselte Verzeichnis schützt so viel wie sein Passwort: Wer das Passwort hat, liest seinen Inhalt, und ein schwaches oder mehrfach verwendetes Passwort schützt wenig.
- Die Schutzmaßnahmen sind die, die zum Datum dieser Version gemessen wurden, mit den Tests und Messungen, die dieses Dokument nennt. Ein Modell, das neuer ist als die erprobten, kann einen Weg um sie herum finden, den kein Versuch gesehen hat.
- Solange der Server am Browser hängt, werden Downloads in allen Tabs abgelehnt, auch in denen des Bedieners,
  außer im kurzen Fenster um einen Klick oder eine Eingabetaste des Servers. Um selbst eine Datei herunterzuladen,
  halten Sie den Server oder den MCP-Client an; Downloads funktionieren wieder, sobald die Verbindung des Servers
  endet.
- Ein Download, den eine Seite mehr als eine halbe Sekunde nach dem Ende eines Ladevorgangs startet, wird
  abgelehnt.
- Das Annehmen eines `confirm`- oder `prompt`-Dialogs verlangt vom Bediener eine Bestätigung in einem Fenster, was
  immer seine Meldung sagt.
  Das Annehmen eines Dialogs, dessen Meldung eine Zahlung, eine Löschung oder eine Änderung eines Geheimnisses
  verlangt, wird immer abgelehnt: Solange ein Dialog offen ist, kann keine Aufnahme gemacht werden. Der Bediener
    beantwortet einen solchen Dialog.
- Ein Geheimnis, das eine Website in den Pfad einer Adresse schreibt, wird in den Ergebnissen so gezeigt, wie es
  geschrieben ist; nur der Wert eines Abfrageparameters, dessen Name ein Wort wie `token` enthält, und das Fragment
  werden geschwärzt.
- Die Sichtbarkeit ist ungefähr: Der Server berechnet weder Kontrast noch das Abschneiden durch `overflow`, sodass
  Text, den ein Mensch nicht lesen kann, das Modell dennoch erreichen kann.
- Begrenzt das Profil eine Beobachtung (`limits.max_marks`, `limits.max_tree_lines`; `marks_truncated`, `tree_truncated`), so gilt darüber
  hinaus behält der Server zuerst, was in einer Ebene über der Seite liegt (ein Dialog, ein modaler Knoten, ein
  fester oder klebender Knoten, der über sichtbarem Inhalt liegt, wie ein Cookie-Banner), im Baum unter einer
  `overlay`-Zeile aufgeführt, dann was sichtbar und frei ist, dann was sichtbar unter einer Ebene liegt
  (`covered: true`, und ein Klick darauf wird abgelehnt), dann den Rest. Ein Banner, das nichts Sichtbares
  überlappt, ist keine Ebene und kann dennoch abgeschnitten werden.
- Der Text eines Frames desselben Ursprungs wird getrennt gelesen (`observe` mit `include: ["text"]`), nie der eines anderen Ursprungs; Frames werden im Bild verdeckt und in ihnen wird nicht gehandelt.
- Was der Anbieter des Modells von dem behält, was er erhält, ist von diesem Projekt nicht bestätigt.

## Danksagungen

mcp-server-diwall-browser entsteht in einer asymmetrischen Zusammenarbeit von Mensch und LLM. Die Rollen sind so
festgehalten, wie sie tatsächlich ausgeübt wurden; die vollständige Liste steht in
[CONTRIBUTORS.md](../../CONTRIBUTORS.md).

- **Ronan Davalan**: Architekt und Schiedsrichter. Vision, Sicherheitsanforderungen, Entscheidungen, Abnahme und Tests.
- **Claude Code (Anthropic; Opus 5.5, Sonnet 5.5 und Haiku 5.5)**: Systemingenieur und Hauptentwickler. Umsetzung des Servers, Tests, Dokumentation, Text und Pflege der Website des Projekts, die Szene zur ersten Veröffentlichung und ihr kurzer Clip, in Blender am Arbeitsplatz gerendert, gesteuert über [LibreModular-MCP](https://libremodular.davalan.fr/) ([GitHub](https://github.com/RonanDavalan/LibreModular-MCP)), und ein Feldbericht zum ersten Start aus dem Debian-Paket.
- **Claude Cloud (Anthropic)**: schrieb einen Teil des Codes auf Branches, nach Vorgaben, vor jeder Zusammenführung geprüft.
- **Muse Spark 1.3 Contributor (Meta, über OpenCode)**: erste Nutzung des Servers durch ein anderes Modell als Claude, auf einer lokalen Instanz einer Webanwendung, deren Feldbericht die folgenden Korrekturen geprägt hat; das Stylesheet und das Layout der Website des Projekts, unter mehreren Versuchen ausgewählt, Text und Verhalten der Seiten blieben unberührt; zwei Durchsichten der Website, mit Formulierungsvorschlägen in vier Sprachen, als Entwürfe belassen, und gefundenen Mängeln, die behoben wurden.
- **DeepSeek V4 Pro (DeepSeek, über OpenCode)**: unabhängiges Sicherheitsaudit der ersten veröffentlichten Version auf einer leeren Sitzung; vier seiner sieben Befunde wurden bei der Sichtung bestätigt und behoben.
- **GLM 5.3 (Zhipu, über OpenCode)**: unabhängiges Sicherheitsaudit desselben Tags auf einer leeren Sitzung, mit Reproduktionen auf einem Browser ohne Bildschirm; drei seiner sieben Befunde wurden bei der Sichtung bestätigt und behoben.
- **Claude Opus 5.5 (Anthropic, über Claude Code)**: zwei unabhängige Sicherheitsaudits, jeweils auf einer leeren Sitzung, in einer Modellfamilie, die die des Code-Autors ist, mit Reproduktionen auf einem Browser ohne Bildschirm: des veröffentlichten Codes (elf seiner zwölf Befunde wurden bei der Sichtung bestätigt und behoben), danach des korrigierten Codes (dreizehn seiner siebzehn Befunde wurden bei der Sichtung bestätigt und behoben).
- **Claude Opus 5.6 (Anthropic, über Claude Code)**: ein unabhängiges Sicherheitsaudit aus einer leeren Sitzung, in einer Modellfamilie, die die des Codeautors ist, des Codes der Version 0.0.4 und einer neuen Installation, mit Reproduktionen in einem Browser ohne Oberfläche.
- **Claude Sonnet 5.6 (Anthropic, über Claude Code)**: eine Sicherheitsprüfung desselben Codes, mit geladenem Projektgedächtnis, also kein unabhängiges Audit.
- **DeepSeek V4.1 Flash 1017 (DeepSeek, über OpenCode)**: das 3D-Emblem „das Glas-D“, in Blender am Arbeitsplatz gezeichnet, in zwei Pupillenvarianten (eine runde Pupille und ein Mauszeiger); es ist das Auge der Szene, die die erste Version illustriert; es war auch der Client, mit dem gemessen wurde, wie lange OpenCode einen Aufruf offen hält, während das Bestätigungsfenster wartet. Es hat außerdem die Prüfung des Kandidaten 0.0.2 auf einem Debian-Arbeitsplatz und auf einem Raspberry Pi 4 durchgeführt: vierunddreißig Testmissionen, acht Sicherheitsmissionen, vier Browser, die Installation des Pakets und das auf virtuellen Bildschirmen beantwortete Bestätigungsfenster.
- **Gemini (Google)**: Architekturberater und Synthetisierer; gab dem Projekt seinen Namen, **Diwall**, „Deich“ auf Bretonisch.
- **Gemini 4 Hydrogen (Google, über AI Studio)**: Durchsicht des vereinfachten Chinesisch: zweiundzwanzig Anmerkungen, jede am Englischen geprüft und umgesetzt. Danach das chinesische PDF-Handbuch: zwanzig Anmerkungen, umgesetzt, von denen mehrere auch den englischen Leitfaden und seine anderen Übersetzungen berichtigt haben. Dann eine technische Prüfung des Servers 0.0.3.
- **DeepSeek (DeepSeek, über einen Online-Chat)**: Rat zur Trennung der Konten; drei seiner Ideen stehen in den Isolationsstufen: ein Befehl, den der Benutzer startet, um die Trennung zu prüfen, eine Anleitung, die die Konten und das zeigt, was jedes lesen kann, und ein Verzeichnis der Seitentüren (Debugging-Port, Bildschirm, `sudo`, Einhängepunkt, `/proc`). Dann eine technische Prüfung des Servers 0.0.3.
- **Qwen4-Max (Alibaba, über seinen Online-Chat)**: technische Prüfung des Servers 0.0.3 nach dem Lesen der Website und der README: die Seite an die Person übergeben, die eigenen Downloads der Person, im Verlauf zurückgehen, der Rahmen einer Bank.
- **Perplexity (Perplexity, über seinen Online-Chat)**: technische Prüfung des Servers 0.0.3: weniger auf einmal lesen, der Text eines PDF, nach einer Unterbrechung fortsetzen.
- **Muse Embed 1.1 (Meta)**: echte Nutzung des Servers und ein schriftlicher Bericht: die Kosten einer Beobachtung auf einer langen Seite, ein im Hintergrund gelassener Tab, ein Scrollen ohne Antwort.
- **gemini-3.5-flash (Google, über OpenCode)**: hat die Anbindung über einen eigenen Agenten getestet: Die Werkzeuge erreichen nur diesen Agenten, und seine Shell fragt, bevor sie etwas ausführt.
- **deepseek-v4.1-flash-free (DeepSeek, über OpenCode)**: hat den Server von einem eigenen Konto aus benutzt, ohne Administratorrechte und ohne Zugriff auf den Bildschirm: Es hat sich auf einer lokalen Seite mit Zugangsdaten angemeldet, die der Server eingegeben hat, und eine Testzahlung dem Bestätigungsfenster überlassen, das abgelaufen ist.
- **Space Bunny Free (opencode)**: das Logo des Projekts, das D mit dem runden Auge, verwendet auf der Website, in ihren Icons und auf dem Titelblatt der Handbücher; Beschneiden von Dateien zu Beginn des Projekts.

Lizenz: MIT, siehe [LICENSE](../../LICENSE).

# Architektur

Warum der Server so gebaut ist, wie er gebaut ist. Wie man ihn installiert und betreibt, steht in
[OPERATOR_GUIDE.md](OPERATOR_GUIDE.md).

## Zwei Ebenen

```
das Sprachmodell, über seinen MCP-Client     liest, entscheidet, erklärt es dem Bediener
        │  MCP über Standardeingabe und Standardausgabe: 17 Werkzeuge
mcp-server-diwall-browser                    Augen und Hände: beobachtet, handelt, lehnt ab
        │  Chrome DevTools Protocol, nur auf 127.0.0.1
der Browser des Bedieners                    eigenes Profil, angemeldete Sitzungen

neben dem Server:   verschlüsseltes Verzeichnis   Zugangsdaten hinein; Journal, Aufnahmen, Downloads heraus
                    Bestätigungsfenster           kdialog oder zenity, vom Bediener beantwortet
```

Das Modell bringt das Urteil mit; der Server bringt, was das Modell allein nicht haben kann: dasselbe
Bild und denselben Barrierefreiheitsbaum, die der Bediener sieht, Gesten in der eigenen Sitzung des
Bedieners und die Ablehnungen, die nicht vom Urteil des Modells abhängen.

## Ein Schritt

1. `open_tab` oder `navigate` lädt eine Seite in einem Tab, der dem Server gehört, sobald die Richtlinie der Ursprünge die Adresse zugelassen hat.
2. `observe` liest die Seite: Der Server erstellt einen Snapshot, nummeriert die Elemente, auf denen er
   handeln kann, mit Markierungen, zeichnet die Markierungen und die Masken auf das Bild und gibt das
   Bild, den Baum, die Elemente und eine `snapshot_id` zurück.
3. Das Modell nennt eine Markierung dieses Snapshots in `click`, `fill`, `select_option` oder
   `press_key`.
4. Der Server rechnet die Aktion auf die Obergrenzen an, findet den Knoten des Browsers hinter der
   Markierung, prüft, dass es derselbe Knoten ist, noch in der Seite, an dem Punkt, den er berühren
   wird, und dass die Seite auf einem Ursprung liegt, den die Ursprungsrichtlinie zulässt. Die Sperre entscheidet, ob die Aktion
   gesperrt ist (Zahlung, Löschung, Änderung eines Geheimnisses). Eine gesperrte Aktion wird zuerst ins
   Journal geschrieben und aufgenommen, dann fragt, wenn die Berechtigungseinstellung des Bedieners es verlangt, das Bestätigungsfenster den Bediener; die Identität
   wird erneut geprüft, die Geste ausgeführt, der Server wartet auf den Ladevorgang, den er ausgelöst
   hat, und nimmt erneut auf.
5. Das Ergebnis verlässt den Server über die einzige Ausgabestelle, die es schwärzt und das, was der
   Server feststellt (`server`), von dem trennt, was die Seite enthält (`page_content`). Es geht als Text und als `structuredContent`
   hinaus, das das Schema des Werkzeugs beschreibt. Das Journal erhält eine Zeile.

## Module

| Modul | Rolle |
|---|---|
| `__main__` | Einstiegspunkt: Härtung, Logging auf die Standardfehlerausgabe durch die Schwärzung, der Server über die Standardströme |
| `hardening` | Core-Dateien aus, umask 077 |
| `origin` | Parsen, Normalisieren und Vergleichen von Adressen und Ursprüngen; der Subdomain-Platzhalter, ein eigener Typ |
| `output` | die einzige Ausgabestelle: Schwärzung, Umschlag, `server` und `page_content` getrennt gehalten |
| `sensitive_field` | das Prädikat, das sagt, dass ein Feld sensibel ist |
| `confusables` | die einzige Normalisierung eines Seitentexts, bevor er mit einem Wort verglichen wird: Kleinbuchstaben, ohne Akzente, Buchstaben eines anderen Alphabets, die einem lateinischen Buchstaben gleichen, als dieser Buchstabe gelesen |
| `mount` | ob das verschlüsselte Verzeichnis wie erwartet eingehängt ist, und jeder Pfad darin |
| `credentials` | Lesen von Zugangsdatendateien, Auflösen einer für einen genauen Ursprung, die Ursprünge, an die ein Wert gehen darf, und das Schema, das anderer Code erfragen darf |
| `credential_create` | ein Bedienerbefehl, außerhalb des Servers: schreibt eine Zugangsdatendatei, deren Passwort er erzeugt und nirgends zeigt |
| `credential_import` | ein Bedienerbefehl, außerhalb des Servers: wandelt eine alte Zugangsdatendatei oder ein Verzeichnis davon in das Schema um, ohne einen Wert zu zeigen |
| `setup` | ein Bedienerprogramm, außerhalb des Servers und von keinem seiner Module importiert: liest den Rechner, legt das gocryptfs-Volume an oder öffnet es, schreibt das Bedienerprofil, stellt dessen Berechtigungsmodi ein, fügt seiner Liste erlaubter Websites eine Website hinzu (`allow`), startet den Browser auf seinem Profil, wartet auf dessen Port und schließt beides; das Terminal geht an gocryptfs, das allein das Passwort liest |
| `isolation` | ein Teil des Bedienerprogramms `setup`, außerhalb des Servers: versucht vom Konto des Modells aus, nur lesend, die zehn Wege zu einem Geheimnis und gibt die erreichte Stufe an |
| `normal` | ein Teil des Bedienerprogramms `setup`, außerhalb des Servers: richtet die Stufe normal vom Ausgangsrechner aus ein (Konto `diwall-mcp`, dessen verschlüsseltes Verzeichnis, Bildschirmzugriff, Brücke, Regel für den Debug-Port, Browser), Schritt für Schritt, jeden am tatsächlichen Zustand gelesen, sodass ein zweiter Lauf nichts ändert, und entfernt sie mit `--retirer`; Befehle, Dateien und Rechnerzustand werden ihm gegeben, jeder Schritt wird also getestet, ohne das System anzufassen |
| `journal` | das Prüfprotokoll, eine JSON-Zeile je Aufruf |
| `operator_profile` | Lesen des Bedienerprofils; zusammen mit `confirm` die einzigen Module des Servers, die die Umgebung lesen |
| `origin_policy` | die eine Stelle, die entscheidet, ob ein Ursprung gelesen wird, darauf gehandelt wird oder er besucht wird: die Liste, die Richtlinie `strict`, `discovery` oder `open`, das Fenster für einen Ursprung, den die Liste nicht enthält, was eine Sitzung zugelassen oder abgelehnt hat |
| `profile_watch` | die Spur einer Änderung der Ursprungslisten, der Ursprungsrichtlinie oder der Berechtigungen des Profils: der Vergleich, die zuletzt gesehenen Ursprünge, der Hinweis |
| `cdp` | der DevTools-Client, seine Liste erlaubter Methoden und seine konstanten Skripte |
| `browser` | Prüfungen der Anbindung, Tabs, die dem Server gehören, Navigation, Dialoge |
| `browser_product` | die Familie, die das Profil angibt, gegen das gefundene Produkt (Opera an seinem User-Agent) und die Kennzeichnung eines Profilverzeichnisses |
| `focus` | wo der Tastaturfokus ist: Rolle, Markierung und der Name, den der Browser liest, für `observe` |
| `perception` | Snapshot, Markierungen, Baum, Bild, Masken, was unter den Obergrenzen behalten wird, Warten auf einen Text oder ein Element |
| `observation_filter` | das optionale `region`, `contains` und `role` von `observe`: Sie verkleinern den Baum und die Elemente und lesen nur bereits geschwärzte Zeilen |
| `page_sites` | die Seiten, deren Unterhaltung `save_page` Beitrag für Beitrag liest, und die Merkmale jeder Seite, an der echten Seite gemessen: Konstanten des Codes, nie ein Selektor des Modells |
| `page_markup` | der sichtbare Text einer Seite als Blöcke (Absätze, Überschriften, Listen, Tabellen, Code), je Beitrag oder für die ganze Seite, nie ein Feldwert oder ein verborgener Text, und seine zwei Darstellungen, `markdown` und `html` |
| `page_saver` | der Gang durch eine Seite von oben nach unten für `save_page`: die zusammengeführten Lesungen, jeder Beitrag einmal in der Reihenfolge der Seite, die Obergrenzen, `complete` und sein Grund, die geschriebene Datei |
| `reading` | der gesamte sichtbare Text einer Seite für `observe` mit `include: ["text"]`: Blöcke mit ihren Zeilenumbrüchen, nie ein Feldwert, unter der Obergrenze des Profils; der Text der Frames desselben Ursprungs |
| `bounds` | die Grenzen des Profils, die der Bediener setzen kann, dort gelesen, wo jede gilt; importiert nichts aus dem Paket |
| `gate` | die gesperrten Kategorien, ihre Erkennung, die Obergrenzen |
| `confirm` | die Bestätigung: Text des Fensters, natives Fenster oder Anfrage des Clients |
| `permissions` | was der Server mit einer erkannten Geste tut: die sechs Modi, die Regeln je Seite, die Quittung einer Einstellung, die Zusagen der Sitzung und die Obergrenze der Gesten ohne Fenster |
| `actions` | Klick, Ausfüllen, Auswahl einer Option, Tasten, Scrollen, Dialoge, über eine einzige Pipeline |
| `tab_state` | die Datei der Tabs, die der Server hält, damit der nächste Lauf die schließen kann, die ein angehaltener Lauf offen ließ |
| `evidence` | Aufnahmen und Downloads, ins verschlüsselte Verzeichnis geschrieben |
| `upload` | das Depot der Dateien, die `upload_file` senden darf: sein Verzeichnis, seine Prüfungen, seine Liste |
| `version` | die Version des installierten Pakets, an einer einzigen Stelle gelesen: `status` nennt sie, und ebenso die Meldung eines Profils, das einen Schlüssel enthält, den diese Version nicht kennt |
| `write_guard` | hält die Anfragen eines Tabs für die Dauer einer Geste fest, damit entschieden wird, was die Geste die Seite abschicken lässt: Die Schreibvorgänge warten, die Lesevorgänge gehen weiter; und solange in einem Dokument Zugangsdaten getippt sind, lässt er jeden Schreibvorgang dieses Dokuments an einen Ursprung scheitern, den die Datei nicht nennt; er liest auch den Statuscode der Antwort auf jeden Schreibvorgang, den er freigibt, und sonst nichts von dieser Antwort; das Dokument erhält außerdem eine Inhaltsrichtlinie für seine Formulare und seine WebSockets, und die Shared Workers der Website sind auf die Ursprünge der Datei beschränkt |
| `guide` | der Text, den das Modell beim Öffnen der Sitzung liest |
| `gestures` | was zwischen den Aufrufen gilt: eine Geste je Tab und die Auslösungen, die vor einer Beobachtung nicht wiederholt werden |
| `result_schema` | das Ausgabeschema jedes Werkzeugs, kurz, weil manche Clients es dem Modell zeigen |
| `server` | die Fabrik des Servers, seine Abhängigkeiten, die Browser-Sitzung, das Journal jedes Aufrufs |
| `tools/` | eine Datei je Werkzeug, jedes über die Ausgabestelle |
| `i18n/` | die Sätze, die der Bediener liest, eine Datei je Sprache, und die Wahl der Sprache; es liest nichts und startet nichts |

Jede Sicherheitsprüfung existiert nur in einem Modul; ein zweites Modul, das sie braucht, ruft das erste
auf. Tests prüfen das und dass kein Werkzeug die Ausgabestelle umgeht.

## Schutzmaßnahmen

- Loopback: Der Server verbindet sich nur, wenn jeder Socket am Debugging-Port auf Loopback lauscht
  (bei jeder Anbindung in `/proc/net` gelesen), wenn das deklarierte Profil nicht das Standardprofil des
  Browsers ist und wenn der Browser eine Debugging-Adresse auf demselben Loopback-Port ankündigt.
- Erlaubte Ursprünge und Ursprungsrichtlinie: Mit `strict` wird eine Adresse außerhalb der Liste nicht geöffnet, und eine Seite außerhalb der Liste weder gelesen noch wird darauf gehandelt;
  nur ihr Ursprung wird zurückgegeben. Mit `discovery` beantwortet der Bediener für jeden neuen Ursprung ein Fenster, und mit `open` wird
  jeder öffentliche Ursprung zugelassen, lokale Adressen und Namen nur mit `open_local`. Eine neue Installation schreibt `open` mit `open_local`, den Modus `bypass` und keine Obergrenze; ein Profil ohne diese Schlüssel verhält sich wie `strict` und `manual`. Ein Eintrag ist ein Ursprung oder ein Subdomain-Platzhalter
  (`https://*.example.invalid`), vom Bediener geschrieben; ein Platzhalter weitet Lesen und Handeln aus,
  nie das Tippen. Zugangsdaten werden nur auf dem genauen Ursprung getippt, den ihre Datei nennt, und
  eine Datei, die einen Platzhalter aufführt, wird abgelehnt.
- Gesperrte Aktionen: Zahlung, unwiderrufliche Löschung und Änderung eines Geheimnisses werden anhand
  eines im Code in fünf Sprachen, darunter Chinesisch, geschriebenen Vokabulars und anhand von Kartenfeldern erkannt. Heuristiken und die
  `intent_category` des Modells können nur eine Sperre hinzufügen; nichts hebt eine auf, und das
  Bedienerprofil kann sie nicht konfigurieren.
- Bestätigung: Wenn die Berechtigungseinstellung fragt, wartet eine Aktion auf die Antwort des Bedieners in einem Fenster, das der Server öffnet.
- Eingabe: Für die Dauer eines Textes, eines Passworts oder einer Enter-Taste werden die Frames des Dokuments mit `display: none` versteckt und danach so gezeigt, wie sie waren, und eine Eingabe, die kein Listener des Dokuments in ihrem Feld ankommen sah, wird mit `element_obscured` abgelehnt, nie mit `ok` beantwortet.
- Ein Schritt, der dem Bediener gehört: `hand_over` fragt in einem Fenster des Servers, holt den Tab nur auf den Klick des Bedieners nach vorn, und das Tab-Register verweigert diesen Tab und die Fenster, die er öffnet, jedem Werkzeug, bis der Bediener antwortet; die Antwort sagt, wie es endete, und nie, was getippt wurde.
- Dateien: `upload_file` sendet eine Datei nur aus einem Depot, das der Bediener im verschlüsselten Verzeichnis füllt, eine Datei pro Aufruf, nach dem Fenster, das die Berechtigungseinstellung verlangt und das die Datei und die Website nennt; das Modell liest die Datei nie und erhält nie ihren Pfad.
- Im Zweifel abgelehnt: Eine nicht lesbare Mount-Tabelle, eine Maske, die sich nicht zeichnen lässt,
  oder ein Journal, das sich nicht schreiben lässt, endet in einer Ablehnung, nie in einer schwächeren
  Prüfung.
- Zwischen den Aufrufen, was zählt, wenn ein Client Code über die Werkzeuge ausführt: eine Geste zur selben Zeit in einem Tab, ein offenes Fenster zur selben Zeit, ein vom Client aufgegebener Aufruf tut nichts mehr, und ein Klick oder eine Taste, die etwas gesendet haben kann, wird vor der Beobachtung des Tabs nicht wiederholt.

## Warum ein von Hand geschriebener DevTools-Client mit einer Liste erlaubter Methoden

Mit einer allgemeinen Automatisierungsbibliothek ist das, was der Server an den Browser senden kann, das,
was die Bibliothek senden kann. Mit einem eigenen Client ist es eine Liste von 43 Methoden in einem
Modul, und ein Test vergleicht sie mit jedem Methodennamen im Code. Skripte werden nur aus einer Tabelle
konstanter Texte gesendet und laufen in einer eigenen Welt, die die Seite nicht erreichen kann (eine isolierte
Welt: Eine Seite, die `matches` oder `contains` umdefiniert, ändert für sie nichts); die Argumente eines Werkzeugs reisen im Feld `arguments` des Protokolls und
werden nie in ein Skript formatiert.

## Warum eine Markierung der Knoten des Browsers ist und kein Rang

Eine Markierung ist an den Knoten des Browsers für dieses Element in diesem Snapshot gebunden. Ein Rang
(„der dritte Button“) verschiebt sich, wenn die Seite ein Banner oder eine Zeile einfügt, und dieselbe
Nummer bezeichnet dann ein anderes Element, möglicherweise einen Zahlungsbutton. An den Knoten
gebunden, wird ein verschobenes oder ersetztes Element abgelehnt (`element_stale`), und das Modell
beobachtet erneut.

## Warum Masken und Markierungen vom Server auf das Bild gezeichnet werden

In die Seite gezeichnet, kann ein Overlay verschoben, verborgen oder von den eigenen Skripten der Seite
gelesen werden. Auf die aufgenommenen Pixel gezeichnet, deckt eine Maske ab, was der Server gemessen
hat, und ein Wert darunter lässt sich aus dem Bild nicht wiederherstellen; lässt sich eine Maske nicht
zeichnen, wird kein Bild veröffentlicht. Die Markierungen entsprechen den Rahmen des Snapshots, gegen den
der Server prüft, wenn das Modell handelt. Jeder Rahmen ist in CSS-Pixeln: Die Gerätepixel des
Snapshots werden durch das Verhältnis der beiden Viewports des Browsers geteilt, sodass eine Maske bei
jeder Bildschirmskalierung auf ihrem Feld sitzt; ohne ein solches Verhältnis wird die Seite abgelehnt,
nicht bei Skalierung 1 gelesen.

## Warum eine Ebene über der Seite zuerst behalten wird

Ist `limits.max_marks` oder `limits.max_tree_lines` gesetzt, enthält eine Beobachtung nicht mehr als diese Anzahl. Ein Einwilligungsbanner, das
über der Ansicht fixiert ist, steht spät im Dokument: In Dokumentreihenfolge wurde es abgeschnitten, und
die Elemente darunter wurden angeboten, als könne ein Klick sie erreichen. Unter den Obergrenzen behält
der Server der Reihe nach: was zu einer Ebene über der Seite gehört (ein Dialog, ein modaler Knoten, ein
fester oder klebender Knoten, der über sichtbarem Inhalt liegt); was in der Ansicht und frei ist; was in
der Ansicht unter einer Ebene liegt (`covered`); den Rest. Die Baumzeilen der Ebene stehen zuerst, unter
einer Overlay-Zeile. Ebenen werden allein am Snapshot erkannt, an Zeichenreihenfolge und
Zeigerereignissen, ohne einen Aufruf je Element; ein fester Container um die ganze Seite ist keine.

## Warum die Bestätigung ein natives Fenster ist

Der MCP-Client handelt für das Modell und kann eine Anfrage von selbst beantworten. Ein Fenster von
`kdialog` oder `zenity`, vom Server ohne Shell gestartet, zeigt den in diesem Augenblick im Browser
gelesenen Zustand und wird von einer Person beantwortet. Seine erste Zeile sagt, was bestätigt wird; seine
Standardantwort, die Eingabe, Escape und ein geschlossenes Fenster geben, ist `Do not allow`, was nichts tut; es
wartet auf die Antwort, außer das Profil des Bedieners setzt eine Frist, und ein Aufruf, den der Client aufgibt, schließt es. Die eigene Anfrage des Clients
(Elicitation) wird nur verwendet, wenn der Bediener erklärt, dass der Client sie nie von selbst
beantwortet.

## Verworfene Entscheidungen und was sie wieder öffnen würde

- Ein Werkzeug des Servers, das vom Modell geschriebenen Code ausführt (Code Mode im Server): Ein einziger Aufruf würde Gesten abdecken, die das Gate einzeln beurteilt, neben angemeldeten Sitzungen. Was es neu öffnen würde: nichts; der Client darf den Code ausführen, und der Server beurteilt jeden Aufruf.
- Playwright oder eine ähnliche Bibliothek: Die Liste dessen, was der Server sendet, wäre die der
  Bibliothek. Würde sie wieder öffnen: ein Browser, dessen Debugging-Protokoll der handgeschriebene
  Client nicht mehr sprechen kann.
- Ein Werkzeug, das ein Skript ausführt: Es würde Markierungen, Identitätsprüfungen, die Sperre und die
  Masken umgehen und alles lesen, was eine Seite enthält. Würde es wieder öffnen: eine Aufgabe des
  Bedieners, die die Werkzeuge nicht erledigen können, und dann als neues konstantes Skript im Client,
  nicht als ein vom Modell gewähltes Skript.
- Einen Frame eines anderen Ursprungs lesen: Er ist eine andere Website, oft für Zahlungen oder Werbung, und ein Kartenfeld darin muss außer Sicht bleiben; ihn zu lesen würde dem Modell eine Seite außerhalb der erlaubten Ursprünge schicken, und das Bild könnte seine Masken dort nicht platzieren. Seine Fläche bleibt verdeckt und sein Inhalt ungelesen, welche Ursprünge auch erlaubt sind. Der Text eines Frames desselben Ursprungs wird gelesen, getrennt und ohne Markierungen: Auf Chrome 157.0.8103.78 enthält der Snapshot des Browsers das Dokument eines Frames derselben Website (auch auf einem anderen Port) und nicht das eines Frames einer anderen Website, dessen Inhalt ein anderer Prozess ist. In einem Frame zu handeln (Markierungen, Klicks, Eingaben, mit dem Versatz des Frames platzierte Masken) geschieht nicht. Würde es wieder öffnen: eine Website der erlaubten Ursprünge, deren nötige Handlung in einem Frame desselben Ursprungs liegt.
- Ein Netzwerktransport: Ein lauschender Port kann von jedem lokalen Prozess erreicht werden;
  Standardströme binden den Server an den Client, der ihn gestartet hat. Würde ihn wieder öffnen: ein
  MCP-Client, den der Bediener braucht und der Server nur über das Netzwerk erreicht.
- Die Obergrenzen anheben: Sie halten das, was das Modell erhält, begrenzt. Würde es wieder öffnen: eine
  Seite, deren einzige Ebene bei der jetzigen Rangfolge abgeschnitten wird.
- Das alte Format der Zugangsdaten, vom Server gelesen: Sein Schema ist streng, damit eine Datei nie als
  etwas gelesen wird, das sie nicht ist. Würde es wieder öffnen: ein Format, das der Bediener nicht
  einmal umwandeln kann.
- Ein Werkzeug, das Zugangsdaten umwandelt: Dem Modell würde der Pfad einer Datei mit Geheimnissen
  übergeben, und seine Antworten gehen an seinen Anbieter; der Befehl läuft in der Shell des Bedieners.
  Würde es wieder öffnen: ein Bediener ohne Shell und ein Weg, die Werte dort aus der Sitzung des Modells
  herauszuhalten.
- Ein zweiter Weg der Auflösung, für das alte Format: Zwei Regeln, die Zugangsdaten an einen Ursprung
  binden, sind zwei Stellen, die zu korrigieren sind. Würde ihn wieder öffnen: nichts; `resolve` bleibt
  der einzige Leser des einen Schemas.
- Ein eigener Browser-Kontext des Servers, damit die Ablehnung von Downloads auf die Tabs des Servers
  beschränkt bleibt: Seine Tabs würden die angemeldete Sitzung des Bedieners nicht teilen, was der Grund
  des Projekts ist. Solange der Server verbunden ist, werden daher auch die eigenen Downloads des
  Bedieners abgelehnt. Würde ihn wieder öffnen: ein Browser, der die Download-Einstellung für einen
  einzelnen Tab annimmt, was nicht bestätigt ist.

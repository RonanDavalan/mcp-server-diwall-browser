% MCP-SERVER-DIWALL-BROWSER(1) mcp-server-diwall-browser | Benutzerbefehle
% Ronan Davalan
% 2026-10-18

# NAME

mcp-server-diwall-browser - MCP-Server, der einem Sprachmodell die Augen und Hände eines Bedieners im eigenen Browser gibt

# SYNOPSE

**mcp-server-diwall-browser**

**mcp-server-diwall-browser-credential-create** **\--name** *NAME* **\--origin** *URSPRUNG*... **\--username** *WERT* **\--generate-password**

**mcp-server-diwall-browser-credential-import** **\--source** *DATEI* **\--name** *NAME* [**\--origin** *URSPRUNG*...]

**mcp-server-diwall-browser-credential-import** **\--source-dir** *VERZEICHNIS*

**mcp-server-diwall-browser-setup** [**check** [**\--json**]]

**mcp-server-diwall-browser-setup** **isolation** [*KONTO*] [**\--port** *PORT*] [**\--json**]

**mcp-server-diwall-browser-setup** **normal** [**\--retirer** | **\--remove**] [**\--pause**]

**mcp-server-diwall-browser-setup** **create** [**\--temporary** | **\--crypt-dir** *VERZEICHNIS* **\--mount-dir** *VERZEICHNIS*] [**\--browser** *FAMILIE*]

**mcp-server-diwall-browser-setup** **permissions** [**\--show** | **\--mode** *MODUS* | **\--site** *ORIGIN* **\--mode** *MODUS* | **\--example** **account-that-matters**]

**mcp-server-diwall-browser-setup** **allow** *ADRESSE*

**mcp-server-diwall-browser-setup** **language** *CODE*

**mcp-server-diwall-browser-setup** {**open** | **browser** | **close**}

# BESCHREIBUNG

## Vor dem ersten Gebrauch

Der Server arbeitet nicht ohne verschlüsseltes Verzeichnis: Das Profil des Browsers, an den er sich anbindet, hält die angemeldeten Sitzungen des Bedieners, und sie dürfen nicht unverschlüsselt auf der Platte liegen. Einen Modus ohne Verschlüsselung gibt es nicht. Die Installation des Pakets endet mit einer Meldung, die die beiden Wege zur Stufe normal nennt, den Menüeintrag „Diwall MCP: meinen Rechner absichern“ und **mcp-server-diwall-browser-setup normal** (siehe **EINRICHTUNGSASSISTENT**). Um den Server zuerst auszuprobieren, lautet der erste Befehl, den der Bediener in einem Terminal ausführt, **mcp-server-diwall-browser-setup**: Ohne Argument liest er den Rechner, ändert nichts, sagt, ob die Stufe normal eingerichtet ist, und endet mit dem nächsten Befehl, den man eingibt.

**mcp-server-diwall-browser-setup create \--temporary** legt ein Versuchs-Volume im Arbeitsspeicher an, zerstört durch **close**, durch das Ausschalten des Rechners oder durch das Ende der Sitzung; die Sitzungen der Websites, das Audit-Journal und die Aufnahmen gehen mit ihm verloren. **mcp-server-diwall-browser-setup create** legt ein dauerhaftes Volume an. Der Bediener gibt das Passwort an der Eingabeaufforderung von **gocryptfs**(1) ein, die der Assistent nie liest, und meldet sich bei den Websites in dem Browser an, den **mcp-server-diwall-browser-setup browser** startet. Haben Sie den Server zu einem MCP-Client hinzugefügt, starten Sie den Client neu: Eine bereits offene Sitzung sieht den neuen Server nicht.

## Der Server

**mcp-server-diwall-browser** ist ein Model-Context-Protocol-Server (MCP). Er verbindet sich über
das Chrome DevTools Protocol mit einem Browser der Chromium-Familie (Google Chrome, Chromium, Brave oder
Opera), den der Bediener gestartet hat. Er gibt dem Sprachmodell, das der MCP-Client betreibt,
dieselbe Bildschirmaufnahme und denselben Barrierefreiheitsbaum wie dem Bediener und die Mittel,
in derselben bereits angemeldeten Sitzung zu handeln.

Das Programm hat keine Optionen. Ein MCP-Client startet es als Kindprozess und spricht mit ihm
über Standardeingabe und Standardausgabe. Es öffnet keinen lauschenden Port und endet, wenn der
Client seine Eingabe schließt. Es verbindet sich nur mit dem Debugging-Port des Browsers auf der
Loopback-Schnittstelle. Es startet oder schließt den Browser nie und hängt das verschlüsselte
Verzeichnis weder ein noch aus.

Der Browser muss auf einem eigenen Profil laufen, nie auf dem gewohnten Profil des Bedieners:

    google-chrome --user-data-dir=VERZEICHNIS --remote-debugging-port=9222

Der Server weist ein Standardprofil (`profile_dir_is_default`) und einen Debugging-Port zurück, der
über die Loopback-Schnittstelle hinaus erreichbar ist (`debug_endpoint_not_loopback`) oder von einem anderen Konto als seinem eigenen gehalten wird (`debug_endpoint_other_account`). Zugangsdaten,
Aufnahmen, Downloads und das Prüfprotokoll liegen in einem verschlüsselten Verzeichnis
(gocryptfs), das der Bediener öffnet; solange es geschlossen ist, schreibt der Server nichts. Jedes Werkzeug außer `status` schreibt zuerst eine Zeile `started` ins Journal: lässt sie sich nicht schreiben (Journal nicht beschreibbar, `journal/` schreibgeschützt, verschlüsseltes Verzeichnis geschlossen oder nicht bestätigt), wird der Aufruf abgelehnt (`journal_unavailable`) und nichts erreicht die Seite; `status` sagt dann `journal.state: unavailable` und nennt den Befehl `mcp-server-diwall-browser-setup check`.
Die Installation des Programms konfiguriert es nicht. **mcp-server-diwall-browser-setup create** schreibt das Bedienerprofil (siehe *Vor dem ersten Gebrauch* und **BEDIENERPROFIL**); verbinden Sie dann den Server mit einem MCP-Client; mit Claude Code:

    claude mcp add --scope user diwall-browser -- mcp-server-diwall-browser

Installation, Browser, verschlüsseltes Verzeichnis und jeder Ablehnungscode sind im
Bedienerhandbuch beschrieben (siehe **DATEIEN**).

# WERKZEUGE

Der Server bietet dem Modell siebzehn Werkzeuge.

**status**
:   Was konfiguriert, geöffnet, verbunden und erlaubt ist und was blockiert. Es funktioniert auch ohne jede Konfiguration. Wenn etwas blockiert, nennt `next_command` den Unterbefehl des Assistenten, der es löst (ein fehlendes oder unlesbares Profil, das verschlüsselte Verzeichnis, der Browser, eine noch nicht bestätigte Einstellung).

**list_tabs**, **open_tab**, **close_tab**
:   Die Tabs dieses Servers. Der Server arbeitet nur in Tabs, die er selbst geöffnet hat, nie in einem Tab des Bedieners.

**navigate**
:   Eine http- oder https-Adresse in einem seiner Tabs laden. Die Adresse einer Website, die die Richtlinie der Ursprünge nicht zulässt, wird abgelehnt, bevor eine Anfrage abgeht (`origin_not_allowed`); mit `discovery` wird zuerst der Bediener gefragt.

**observe**
:   Das Bild mit nummerierten Markierungen, den Barrierefreiheitsbaum und die Liste der Elemente liefern. Die Markierungen gelten nur für diese Beobachtung. Mit dem Teil `text` auch den gesamten sichtbaren Text der Seite mit seinen Zeilenumbrüchen liefern, unter der Obergrenze `limits.max_text_chars` des Profils.

**click**, **fill**, **select_option**, **press_key**, **scroll**, **handle_dialog**
:   Auf ein Element handeln, das durch seine Markierung bezeichnet ist. Ein sensibles Feld wird nur aus einer Zugangsdatendatei gefüllt (**fill** mit *credential_ref*), nie aus einem Text, und ein Passwort gelangt nur in ein sensibles Feld. Ein Klick, eine Taste und ein Text werden abgebrochen, wenn die Seite das Ziel im letzten Augenblick ändert. Das Annehmen eines **confirm**- oder **prompt**-Dialogs verlangt vom Bediener eine Bestätigung. Die *intent_category* `submit`, erklärt beim letzten Klick oder der letzten Eingabetaste, die etwas an einen Dritten sendet, öffnet ebenfalls das Bestätigungsfenster. Ein abgelehnter Klick nennt seine Ursache in *server.cause* (der Tab liegt hinter einem anderen oder das Fenster ist verkleinert, die Seite hat sich unter dem Zeiger bewegt, etwas verdeckt das Element); in einem Tab hinter einem anderen bewegt **scroll** die Ansicht ohne das Mausrad und sagt es. **fill** mit *typing* `keys` sendet jedes Zeichen als Tastendruck, für einen Editor, der erst nach echten Tastendrücken speichert; *at_focus* bei **fill** und bei **press_key** mit der Eingabetaste zielt auf das Element, das den Fokus hat, wenn für es keine Markierung existiert (nie ein Frame); **scroll** mit *hover* setzt den Zeiger auf ein markiertes Element, damit das, was die Seite beim Überfahren zeichnet, Markierungen erhält.

**wait**
:   Auf das Laden der Seite, einen Text oder ein Element warten. Wie **scroll** wird es in einem Tab abgelehnt, der eine Website zeigt, die der Operator nicht zugelassen hat, worauf auch immer gewartet wird.

**save_evidence**
:   Eine Aufnahme im verschlüsselten Verzeichnis aufbewahren.

**save_page**
:   Den ganzen Inhalt einer Seite oder eine Unterhaltung von AI Studio oder Qwen im verschlüsselten Verzeichnis aufbewahren: Der Server scrollt die Seite von oben nach unten und schreibt eine Datei, standardmäßig `markdown` oder `html`, ohne dass der Text durch das Modell geht. `region`, mit den Werten von `observe`, behält eine einzige Landmarke der Seite: `main` lässt Menü und Verlauf einer Website draußen. Das Ergebnis gibt den Pfad, die Größe, die Zahl der Beiträge an und sagt, ob die Datei vollständig ist (mit dem Grund und der Zahl der fehlenden Zeichen, wenn nicht), nie den Text. Der Wert eines Felds, ein verborgener Text und der Inhalt eines Rahmens einer anderen Herkunft werden nie geschrieben.

**upload_file**
:   Eine Datei aus dem Depot des Bedieners (`depot/` des verschlüsselten Verzeichnisses) in ein Dateifeld einer Seite legen, nach einem Bestätigungsfenster, das die Datei, ihre Größe, den Anfang ihres Fingerabdrucks, die Website und das Ziel des Formulars nennt. Das Modell liest die Datei nie und erhält nie ihren Pfad; eine Datei pro Aufruf (`limits.upload_max_bytes` kann ihre Größe begrenzen).

**hand_over**
:   Dem Bediener einen Tab für einen Schritt übergeben, der seiner ist (ein erhaltener Code, eine visuelle Aufgabe, eine Einwilligung). Ein Fenster des Servers nennt die Website und den Grund, den das Modell angibt; der Browser kommt erst nach vorn, wenn der Bediener **Tab anzeigen** drückt. Bis der Bediener antwortet, lehnt jedes Werkzeug diesen Tab ab. Die Antwort lautet `done`, `declined` oder `timeout`, nie das Getippte. Nötig sind `kdialog` oder `zenity` und ein Bildschirm.

Jedes Ergebnis kommt als Text und als `structuredContent`, das das Ausgabeschema des Werkzeugs beschreibt. In einem Tab läuft eine Geste zur selben Zeit (`gesture_in_progress`), und nur ein Bestätigungsfenster ist zur selben Zeit offen; ein vom Client aufgegebener Aufruf tut nichts mehr; ein Klick oder eine Taste, die etwas gesendet haben kann, wird auf diesem Element nicht wiederholt, bevor der Tab beobachtet wurde (`gesture_already_executed`). Den Client, der Code über die Werkzeuge ausführt, beschreibt Abschnitt 2.2 des Bedienerhandbuchs.

# EINRICHTUNGSASSISTENT

**mcp-server-diwall-browser-setup** ist ein eigenes Programm, das der Bediener in einem Terminal ausführt. Der Server hängt nie etwas ein oder aus und legt nie etwas an; kein Modul des Servers importiert den Assistenten. Der Assistent reicht das Terminal an **gocryptfs**(1) weiter und liest, behält oder gibt das Passwort nie weiter. Seine Meldungen folgen dem Schlüssel *language* des Bedienerprofils, dann der Locale der Sitzung; seine Codes sind englisch. Ohne Unterbefehl führt er **check** aus. Die Installation des Pakets endet mit einer Meldung in der Sprache des Systems (Englisch, wenn es weder Französisch noch Deutsch noch Spanisch noch vereinfachtes Chinesisch ist), die die beiden Wege zur Stufe normal nennt: den Menüeintrag „Diwall MCP: meinen Rechner absichern“ und **mcp-server-diwall-browser-setup normal**. Diese Meldung sagt nur: Das Skript am Ende der Installation läuft ohne Benutzer und ohne Bildschirm, öffnet nichts und ändert nichts am Rechner.

**check** [**\--json**]
:   Liest den Rechner und ändert nichts; er braucht weder ein Terminal noch ein Passwort. Berichtet den Mechanismus (**gocryptfs** unter Linux), **fusermount3**, `/dev/fuse`, den Installationsbefehl der Paketverwaltung (`apt`, `dnf`, `zypper` oder `pacman`), wenn etwas fehlt, die geschlossenen **gocryptfs**-Volumes an den üblichen Orten, die eingehängten Volumes anderer Art (LUKS, eCryptfs, EncFS, CryFS), die der Server nicht unterstützt, das Bedienerprofil und den Zustand seines Volumes, die gefundenen Browser (mit dem Befehl, der einen installiert, wenn keiner gefunden wird), den Auslagerungsspeicher, vorhanden oder nicht vorhanden (seine Verschlüsselung ist nicht bestimmt), das Terminal und den Bildschirm, sagt in einer Zeile, ob die Stufe normal eingerichtet ist (das Konto `diwall-mcp` existiert oder nicht), mit dem Befehl und dem Menüeintrag, die sie einrichten, und endet mit dem nächsten Befehl. **\--json** gibt denselben Bericht in einer Zeile aus, die Stufe unter `level`.

**isolation** [*KONTO*] [**\--port** *PORT*] [**\--json**]
:   Vom Konto des Modells aus gestartet, nur lesend: versucht die zehn Wege, auf denen ein Modell ein Geheimnis erreicht (verschlüsseltes Verzeichnis, Browserprofil, Debugging-Port, ein Lauscher anstelle des Browsers, Profil und Unit des Servers, Journal, Bestätigungsfenster, Speicher, Tastatur und Startdateien, Administration), und sagt für jeden `closed by the kernel`, `closed by the server`, `open`, `not measurable from here` oder `not applicable`, dann die erreichte Stufe. *KONTO* ist das Konto, unter dem der Server läuft (`diwall-mcp`, wenn es existiert, sonst das aktuelle Konto). Er schreibt nichts, fragt kein Passwort ab, startet kein **sudo**.

**normal** [**\--retirer** | **\--remove**] [**\--pause**]
:   Richtet die Stufe normal von einem Ausgangsrechner aus ein oder entfernt sie. Er braucht ein Terminal, ein
    Administratorkonto und ein Debian-, Ubuntu- oder abgeleitetes System; er nennt in drei Zeilen die Stufe, die Sie haben,
    die angestrebte Stufe und was sich im Alltag ändert, listet auf, was er anlegen wird (das Konto `diwall-mcp`, dessen
    verschlüsseltes Verzeichnis, den Bildschirmzugriff dieses Kontos, die Brücke zum Server, die Regel, die den Debug-Port
    für jedes andere Konto schließt, dessen Browser), fragt nach Ihrem Einverständnis, führt dann acht angekündigte Schritte
    aus und endet mit dem Bericht von **isolation** und der Zeile für den MCP-Client. **sudo** und **gocryptfs** fragen
    selbst nach ihren Passwörtern; der Befehl liest, behält und gibt keines weiter. Erneut gestartet, setzt er dort fort,
    wo er stehen blieb. **\--retirer** macht genau das rückgängig, was er angelegt hat, nachdem Sie ein von ihm genanntes
    Wort getippt haben, da das verschlüsselte Verzeichnis gelöscht wird. **\--pause** wartet am Ende auf die Eingabetaste.
    Die Meldungen folgen der Sprache des Profils, dann der des Systems (Englisch, Französisch, Deutsch, Spanisch, vereinfachtes Chinesisch), und der Befehl schreibt die Sprache Ihrer Sitzung in das Profil des reservierten Kontos. Der Menüeintrag
    „Diwall MCP: meinen Rechner absichern“ startet ihn.

**create** [**\--temporary**]
:   Legt ein Volume an, die Verzeichnisse des Servers im Modus 700 und das Bedienerprofil, geschrieben erst, nachdem das Volume eingehängt gesehen wurde, mit den Einstellungen einer neuen Installation (jede Website, kein Bestätigungsfenster, keine Obergrenze: siehe das Bedienerprofil). **\--temporary** legt das Volume unter `$XDG_RUNTIME_DIR` an, das Arbeitsspeicher sein muss, und lehnt sonst ab. Ohne sie ist das Volume `~/Vaults/Main.enc`, geöffnet unter `~/Vaults/Main`. Auf einem Prozessor ohne AES-Befehle wird das Volume mit der Option `-xchacha` von **gocryptfs** angelegt.

**create** **\--crypt-dir** *VERZEICHNIS* **\--mount-dir** *VERZEICHNIS* [**\--browser** *FAMILIE*]
:   Dasselbe, für andere absolute Pfade. Ein *VERZEICHNIS*, das schon ein **gocryptfs**-Volume enthält, wird geöffnet, nicht initialisiert. *FAMILIE* ist `chrome`, `chromium`, `brave` oder `opera`; standardmäßig die erste gefundene. Ein Profil, dessen Volume geöffnet, geschlossen aber vorhanden oder unlesbar ist, wird nie ersetzt; die Volume-Pfade eines Profils, dessen Volume verschwunden oder nicht **gocryptfs** ist, werden ersetzt, und seine Websites bleiben.

**open**
:   Öffnet das Volume des Bedienerprofils.

**browser**
:   Startet den Browser auf dem im geöffneten Volume liegenden Profil, vom Terminal gelöst, mit `--user-data-dir` und `--remote-debugging-port`. Er lehnt ab, wenn das Volume nicht geöffnet ist, und er lehnt ein Profilverzeichnis ab (`profile_dir_of_another_browser`), das die Kennzeichnung eines anderen Produkts als der angegebenen Familie trägt, etwa das `Local State` von Opera in einem als `chromium` angegebenen Verzeichnis. Er braucht kein Terminal und liest kein Passwort: Ein Modell mit Shell startet ihn selbst. Danach wartet er auf den Debugging-Port (zehn Sekunden, vierzig bei einem neuen Google-Chrome-Profil) und sagt, wann er antwortet oder warum er es vielleicht nicht tut: Auf einem neuen Profil zeigt Google Chrome zuerst seine Nutzungsbedingungen und hält den Port geschlossen, bis der Bediener sie angenommen hat, und der Server nimmt sie nie an Stelle des Bedieners an. Der Browser wird mit `--password-store=basic` gestartet. Die Ausgabe endet mit den zwei Schritten, die bleiben.

**close**
:   Beendet den Browser, wartet, bis er beendet ist, und hängt dann mit `fusermount3 -u` aus, nie verzögert; bei Opera beendet es auch den Update-Helfer, den Opera beim Beenden startet. Ein Versuchs-Volume wird zerstört.

**permissions** [**\--show** | **\--mode** *MODUS* | **\--site** *ORIGIN* **\--mode** *MODUS* | **\--example** **account-that-matters**]
:   Sagt die geltende Einstellung der Berechtigungen in einfachen Worten und stellt sie ein. Ohne Option, in einem Terminal, bietet er drei Wahlmöglichkeiten an, `Free` (Frei), `Ask me before acting` (Vor jeder Handlung fragen) und `Read only` (Nur lesen), für alle Websites und dann Website für Website, oder „wie der Rest“; er kopiert das Profil nach `profile.json.bak-<date>`, schreibt es durch Ersetzen und sagt erneut, was ohne Fenster durchgeht. `Free` schreibt, was eine neue Installation schreibt, die Quittung eingeschlossen. **\--show** schreibt nichts und verlangt kein Terminal. **\--mode** *MODUS* (`manual`, `read_only` oder `dont_ask`) verschärft ohne Frage. Die einzige Form ohne Terminal, die etwas öffnet, ist **\--site** *URSPRUNG* **\--mode** `accept_submits` oder `session`, für einen genauen Ursprung: Sie schreibt die Regel dieser Website, nachdem sie das Profil nach `profile.json.bak-<date>` kopiert hat, schreibt die Quittung nicht (der Server bleibt in `manual`, bis der Bediener das Fenster annimmt, das die erste betroffene Geste öffnet) und lehnt `bypass`, `"*"`, einen Platzhalter, mehr als eine Website und ein Profil ab, das eine Zahlung, eine Löschung oder eine Änderung eines Geheimnisses ohne Fenster durchließe (`site_not_exact`, `one_site_only`, `red_list_open`). **\--example** **account-that-matters** fragt in einem Terminal nach den zuzulassenden Websites, sagt in je einem Satz, was sich ändert, und kopiert, wenn der Bediener das verlangte Wort eingibt, das Profil und schreibt es: nur diese Websites, ein Fenster vor jeder Sendung, Rückfrage einer Seite, Datei, Zahlung, Löschung und Änderung eines Geheimnisses, mit zwei Antworten, und kein Block `limits`, sodass jede Grenze wieder den Wert eines Profils hat, das sie nicht schreibt (`no_terminal`, `example_no_site`).

**allow** *ADRESSE*
:   Fügt eine Website zu `allowed_origins` des Bedienerprofils hinzu, für ein Profil mit `strict` oder `discovery`, ohne JSON zu bearbeiten. Eine ganze Adresse wird auf ihren Ursprung gekürzt, eine bereits aufgeführte Website wird nicht zweimal geschrieben, ein Subdomain-Platzhalter, ein Benutzername oder ein anderes Schema als `http` und `https` werden abgelehnt (`invalid_origin`). Sie verlangt ein Terminal (sonst `no_terminal`), schreibt nichts anderes im Profil um und lässt die Ursprungsrichtlinie, wie sie ist; der Server liest die Website bei seinem nächsten Aufruf.

**language** *CODE*
:   Schreibt den Schlüssel *language* des Bedienerprofils (`auto`, `en`, `fr`, `de`, `es` oder `zh`), die Sprache des Assistenten, der Ablehnungen des Servers, der Markierungen einer gespeicherten Seite und der Hilfe von **mcp-server-diwall-browser-credential-create**. Ein Profil, das ihn schon hat, wird nicht neu geschrieben; die Datei wird atomar im Modus 600 ersetzt und der Server liest sie bei seinem nächsten Aufruf.

**create**, **open**, **close** und **allow** lehnen mit `no_terminal` ab, wenn sie kein Terminal haben, ebenso **permissions** ohne Option. Eine Ablehnung ist eine Zeile, `refused CODE: message`, auf der Fehlerausgabe; die Codes stehen im Bedienerhandbuch.

# BEDIENERPROFIL

Der Server liest das Bedienerprofil bei jedem Aufruf neu; eine Änderung wirkt ohne Neustart. Es ist
eine JSON-Datei unter `$XDG_CONFIG_HOME/mcp-server-diwall-browser/profile.json`, oder unter
`~/.config/mcp-server-diwall-browser/profile.json`, wenn `XDG_CONFIG_HOME` nicht gesetzt ist, oder
unter dem absoluten Pfad, den die Variable `MCP_DIWALL_BROWSER_PROFILE` nennt. Die Datei hat den
Modus 600 und ihr Verzeichnis den Modus 700; sonst weist der Server sie zurück (`profile_invalid`).
Die Datei enthält kein Geheimnis. Ein Schlüssel, den diese Version nicht kennt, wird ebenfalls abgelehnt, nie ignoriert: Die Meldung nennt den Schlüssel und seinen Ort, die Version des Servers, sagt, dass der Schlüssel aus einer neueren Version stammen kann, und gibt den Befehl **mcp-server-diwall-browser-setup check**, der das vollständige Schema ausgibt, das diese Version liest.

`schema_version`
:   Immer `1`.

`secrets_dir`
:   Wo das verschlüsselte Verzeichnis geöffnet ist (absoluter Pfad).

`secrets_crypt_dir`
:   Das verschlüsselte Verzeichnis auf der Platte (optional).

`allowed_origins`
:   Die Seiten, die der Server liest, auf denen er handelt und zu denen er geht: Ursprünge oder Subdomain-Platzhalter wie `https://*.example.invalid`. Mit der Richtlinie `strict` wird keine andere Adresse geöffnet, und von jeder anderen Seite wird nur der Ursprung zurückgegeben.

`origin_policy`
:   `strict` (was ein Profil ohne den Schlüssel tut; eine neue Installation schreibt `open`), `discovery` (der Bediener beantwortet für jeden Ursprung, den die Liste nicht enthält, ein Fenster: `Do not allow`, `This time only`, `While the browser is open` oder `Always`) oder `open` (jede öffentliche Website; lokale Adressen und Namen bleiben auf der Liste, außer `open_local` ist `true`; der Debugging-Port des Browsers bleibt verweigert). `check_destinations` (`true`, wenn er fehlt): Ein Schreibvorgang einer Seite zu einer Website außerhalb der Liste verlangt ein Fenster; mit `false` gilt Ihre Entscheidung der Website des Tabs. Mit `discovery` kommt das Fenster, bevor das Modell zu einer Adresse geht, und eine Ablehnung gilt für die Sitzung. Jeder andere Wert wird abgelehnt.

`confirm_each_change`
:   Ursprünge aus `allowed_origins`, auf denen jede Änderung eine Bestätigung verlangt.

`local_model_origins`, `declarations`
:   Erklärungen des Bedieners, die **status** anzeigt und die sonst nichts bewirken.

`browser`
:   `family` (`chrome`, `chromium`, `brave` oder `opera`), `profile_dir` (das `--user-data-dir` des eigenen Profils) und `debug_port` (von 1024 bis 65535, standardmäßig 9222).

`limits`
:   `min_action_delay_ms` (standardmäßig 250), `max_actions_per_session` (1000), `max_pages_per_session` (200) und `max_unprompted_per_hour` (30: die Gesten außer `edit`, die in einer gleitenden Stunde ohne Fenster durchgehen); die Werte in Klammern gelten, wenn der Schlüssel fehlt, `0` heißt ohne Obergrenze, und eine neue Installation schreibt für alle drei `0`. Eine erreichte Obergrenze nennt den zu erhöhenden Schlüssel in `server.error.limit_key`; das Erhöhen wirkt beim nächsten Aufruf. Auch jede andere Grenze für Größe, Anzahl, Dauer oder Breite ist ein Schlüssel von `limits`: Eine neue Installation setzt keine für Größen und Anzahlen und behält einige Schutzgrenzen; der Bedienerleitfaden, Abschnitt 5, führt alle auf.

`upload_dir`
:   Das Depot der Dateien, die **upload_file** senden darf: ein absoluter Pfad innerhalb des verschlüsselten Verzeichnisses, standardmäßig `depot/` des Serververzeichnisses (optional).

`label`
:   Der Name des Profils, Kleinbuchstaben, Ziffern oder `-`, am Ende jedes Fenstertitels und in den Ablehnungen und **status** (optional).

`permissions`
:   `mode`, was der Server mit einer erkannten Geste tut: `read_only`, `manual` (wenn er fehlt; eine neue Installation schreibt `bypass`), `accept_submits`, `session`, `dont_ask` oder `bypass`; `rules`, Regeln, die einer Website einen eigenen Modus geben (`origins`, dann `mode`, oder Listen von Kategorien `allow`, `ask`, `ask_once` und `deny`); eine Einstellung, die Fenster entfernt, wirkt erst nach der Quittung des Bedieners (das Handbuch, Abschnitt 5), außer `require_ack` ist `false`, wie es eine neue Installation schreibt; `wait_s`, wie lange ein Bestätigungsfenster wartet, von 0 bis 86 400 Sekunden (0, der Standard: bis der Bediener antwortet); `notify_command`, ein Programm, das beim Öffnen eines Fensters gestartet wird, als Liste, deren erstes Element ein absoluter Pfad ist (optional). Das Programm muss dem Bediener oder root gehören, und weder es noch sein Verzeichnis darf für die Gruppe oder andere beschreibbar sein.

Ein Schlüssel, der die gesperrten Aktionen (Zahlung, Löschung) konfigurieren würde, wird
zurückgewiesen: Nur der Code entscheidet, was gesperrt ist. Ein vollständiges Beispiel steht im
Bedienerhandbuch.

# BESTÄTIGUNG

Das Fenster öffnet sich bei den Gesten, nach denen die Berechtigungseinstellung fragt: ein Profil ohne den Schlüssel `permissions`, `Ask me before acting` oder eine Regel. Eine neue Installation fragt nichts.

Vor einer Zahlung, einer unwiderruflichen Löschung oder einer Änderung eines Geheimnisses, vor einem Versand, den das Modell erklärt (`submit`), vor jeder Datei, die **upload_file** sendet, und vor
jeder Änderung auf einem Ursprung aus `confirm_each_change` öffnet der Server mit **kdialog** oder
**zenity** ein Fenster mit dem Titel „Diwall MCP — <Kategorie>“ (und dem `label` des Profils). Seine erste Zeile nennt die Website, auf der der Assistent handeln will.
 Seine Antworten sind `Do not allow` (nicht erlauben, die Standardantwort: Eingabe, Escape, ein geschlossenes Fenster; `confirmation_denied`), `This time only` (nur dieses Mal), `While the browser is open` (solange der Browser offen ist: Jede Geste auf dieser Website geht ohne Fenster durch, bis der Browser oder der Server anhält) und `Always` (immer: Der Server schreibt nach einer Sicherung die Regel `{"origins": ["…"], "always": true}` dieser Website ins Profil; kein Werkzeug, das das Modell aufruft, schreibt sie). Nur die ersten beiden werden angeboten, wenn eine Liste `ask` einer Regel oder `confirm_each_change` das Fenster zurückhält, an der Obergrenze der Stunde, solange eine Einstellung auf ihre Quittung wartet, und im Formular des Clients. Das Fenster wartet auf die Antwort des Bedieners, oder `permissions.wait_s` Sekunden, wenn das Profil es einstellt (`confirmation_expired`); ein Aufruf, den der Client aufgibt, schließt es. Ein Modus oder eine Regel kann eine Geste ohne Fenster durchlassen oder ohne Fenster ablehnen (`permission_denied`); das Bedienerhandbuch nennt die Modi.
`permissions.notify_command` wird beim Öffnen eines Fensters gestartet, mit `DIWALL_MCP_LABEL`, `DIWALL_MCP_ORIGIN`,
`DIWALL_MCP_CATEGORY` und `DIWALL_MCP_WAIT_S`. Es braucht eine Anzeige in der Umgebung des Servers
(`DISPLAY` oder `WAYLAND_DISPLAY`); **status** nennt den Kanal in `confirmation_channel`.

Der Server hält außerdem ab kurz vor einem Klick, einer Taste, der Wahl einer Option oder der Antwort auf einen Dialog und bis eine halbe Sekunde nach dem Verstummen der Seite (höchstens drei Sekunden) die schreibenden Anfragen fest (jede andere Methode als **GET**, **HEAD** und **OPTIONS**, ein Signal, ein Formular, das postet): Sie erhalten eine Entscheidung für die Geste, wie eine erklärte Sendung (`submit`), ob das Modell sie erklärt hat oder nicht, und scheitern auf Seiten des Browsers, wenn der Bediener ablehnt. Ein Schreibvorgang zu einem Ursprung außerhalb von `allowed_origins` verlangt in jedem Modus ein Fenster, `bypass` eingeschlossen (`The page also sends information to: …`, das ihren Host nennt), außer für eine Website, für die der Bediener `While the browser is open` oder `Always` geantwortet hat, und mit `check_destinations` `false`. Ergebnis und Journal tragen `write_detected`, `write_to_unlisted_origin` und `declared_category_contradicted` sowie `destinations`, das nennt, wohin die Schreibvorgänge gehen (`unlisted`, `listed`, `more`: nur die Ursprünge, höchstens vier, die übrigen gezählt), auch unter `permissions.last_request` von **status**. Eine Anfrage **GET** wird nicht festgehalten, ebenso wenig eine Anfrage **POST**, die nur liest (eine GraphQL-Abfrage, die die Seite erklärt und an ihren eigenen Ursprung sendet, außer auf einer auf `read_only` gesetzten Website); **fill**, **scroll** und **wait** ebenso wenig. Das Ergebnis einer Geste sagt, ob sie die Seite erreicht hat (`executed`) und, wenn ja, was den Browser verlassen hat (`effect`: `sent`, `not_sent`, `partial`, `unknown` oder `none_seen`) und was die Website geantwortet hat (`answer`: `answered`, `rejected`, `failed` oder `none_seen`); jede Zeile von `write_detail` endet mit dem Zustand ihrer Anfragen, `sent`, `failed` oder `interrupted`, und mit dem Statuscode der Antwort, wenn er gesehen wurde. Ein Schreibvorgang, den ein Service Worker selbst sendet, wird weder festgehalten noch gesehen; was über einen WebSocket oder einen Shared Worker abgeht, wird nicht festgehalten, und `effect` sagt dann `unknown`.

# ANLEGEN VON ZUGANGSDATEN

**mcp-server-diwall-browser-credential-create** schreibt eine Zugangsdatendatei, deren Passwort es im eigenen Prozess erzeugt und
nirgends zeigt. Starten Sie den Befehl selbst in Ihrer Shell, bei geöffnetem verschlüsseltem Verzeichnis.

**\--name** *NAME*
:   Bezeichnung der neuen Datei, die im Verzeichnis `credentials/` zu `NAME.json` wird. Ein schon vergebener Name wird abgelehnt.

**\--origin** *URSPRUNG*
:   Ein vollständiger und genauer Ursprung (`https://host`, mit Port, wenn es nicht der Standardport ist, ohne Pfad). Erforderlich; kann wiederholt werden.

**\--username** *WERT*
:   Der Benutzername des Kontos.

**\--generate-password**
:   Erforderlich. Erzeugt ein Passwort von 32 Zeichen. Nie wird ein Passwort in der Befehlszeile angegeben.

**\--help**
:   Gibt die Verwendung aus und endet mit 0.

Er schreibt `created: NAME` auf die Standardausgabe, öffnet keine Verbindung und schreibt die Datei im Modus 600.

# IMPORT VON ZUGANGSDATEN

**mcp-server-diwall-browser-credential-import** wandelt eine Zugangsdatendatei in einem anderen
Format, die im geöffneten verschlüsselten Verzeichnis liegt, in eine Datei um, die der Server liest,
im eigenen Prozess und ohne einen Wert anzuzeigen. Starten Sie den Befehl selbst in Ihrer Shell,
bei geöffnetem verschlüsseltem Verzeichnis.

**\--source** *DATEI*
:   Absoluter Pfad der alten Datei unter dem verschlüsselten Verzeichnis. Erforderlich zusammen mit **\--name**, außer wenn **\--source-dir** angegeben ist.

**\--name** *NAME*
:   Bezeichnung der neuen Datei, die im Verzeichnis `credentials/` zu `NAME.json` wird.

**\--origin** *URSPRUNG*
:   Ein vollständiger Ursprung (`https://host`, mit Port, wenn es nicht der Standardport ist). Kann wiederholt werden. Ohne diese Option wird jeder Host der alten Datei zu `https://host`.

**\--source-dir** *VERZEICHNIS*
:   Absoluter Pfad eines Verzeichnisses mit alten Dateien; jede Datei, die auf `.json` endet, wird der Reihe nach umgewandelt. Schließt die drei vorherigen Optionen aus.

Der Befehl schreibt je Datei eine JSON-Zeile auf seine Standardausgabe. Nur Benutzername und
Passwort werden übernommen, ein zweiter Faktor nicht. Er überschreibt nichts und löscht nichts.

# UMGEBUNG

`MCP_DIWALL_BROWSER_PROFILE`
:   Absoluter Pfad des Bedienerprofils anstelle des üblichen Ortes.

`XDG_RUNTIME_DIR`
:   Wo der Einrichtungsassistent ein Versuchs-Volume hält: Arbeitsspeicher, beim Ausschalten des Rechners zerstört.

`XDG_CONFIG_HOME`
:   Basis des üblichen Ortes des Bedienerprofils.

`DISPLAY`, `WAYLAND_DISPLAY`
:   Die Anzeige, auf der sich das Bestätigungsfenster öffnet.

# PAKETE

Der Server wird als natives Paket geliefert und aus dem Ordner installiert, der die heruntergeladene Datei enthält:

Debian 12, 13 und 14, Ubuntu 24.04 und 26.04
:   `sudo apt install ./mcp-server-diwall-browser_0.0.4-1_all.deb`

Fedora 44
:   `sudo dnf install ./mcp-server-diwall-browser-0.0.4-1.fc44.noarch.rpm`

openSUSE Leap 16.0
:   `sudo zypper install --allow-unsigned-rpm ./mcp-server-diwall-browser-0.0.4-1.leap160.noarch.rpm`

Arch Linux
:   `sudo pacman -U ./mcp-server-diwall-browser-0.0.4-1-any.pkg.tar.zst`

Das Paket dieser Version wurde in einer virtuellen Maschine mit ihrem Desktop unter Debian 12, 13 und 14, Fedora 44, openSUSE Leap 16.0 und Arch Linux installiert und erprobt, außerdem auf einem Raspberry Pi 4 (64-Bit-ARM, Debian 13); unter Ubuntu 24.04 und 26.04 werden Installation und Entfernen in einem Container geprüft. Ubuntu 22.04 wird nicht unterstützt: Sein Python ist älter als 3.11.

# DATEIEN

`/usr/bin/mcp-server-diwall-browser`, `/usr/bin/mcp-server-diwall-browser-credential-create`, `/usr/bin/mcp-server-diwall-browser-credential-import`, `/usr/bin/mcp-server-diwall-browser-setup`
:   Die vier Befehle.

`/usr/lib/mcp-server-diwall-browser`
:   Das Programm und seine virtuelle Python-Umgebung, die das Paket bei der Installation anlegt und für die es eine Netzwerkverbindung braucht.

`/usr/share/doc/mcp-server-diwall-browser/examples/`
:   Vollständige Beispielprofile: frei, wie Version 0.0.2, wie Version 0.0.1, und für ein Konto, bei dem ein Fehler etwas kostet.

`/usr/share/doc/mcp-server-diwall-browser/de/OPERATOR_GUIDE.md`
:   Das Bedienerhandbuch: Installation, Browser, verschlüsseltes Verzeichnis, Profil, Zugangsdaten und Ablehnungscodes.

`/usr/share/doc/mcp-server-diwall-browser/OPERATOR_GUIDE.md`
:   Dasselbe Handbuch auf Englisch, der Sprache der Quelle.

`~/.config/mcp-server-diwall-browser/profile.json`
:   Das Bedienerprofil.

*secrets_dir*`/mcp-server-diwall-browser/`
:   Vom Server nur im geöffneten verschlüsselten Verzeichnis geschrieben: `credentials/`, `browser-profile/`, `journal/operations.jsonl`, `evidence/`, `downloads/` und `run/tabs.json`. Er legt dort auch `depot/` an: Dort legen Sie die Dateien ab, die **upload_file** senden darf.

# EXIT-STATUS

**mcp-server-diwall-browser** endet mit 0, wenn der MCP-Client seine Eingabe schließt. Die
Ablehnung eines Werkzeugs ist ein Ergebnis mit Code, das an den Client zurückgegeben wird, kein
Exit-Status.

**mcp-server-diwall-browser-credential-create** endet mit 0, wenn die Datei geschrieben ist, und sonst mit 1, nachdem er eine Zeile
`error: CODE` auf die Fehlerausgabe geschrieben hat.

**mcp-server-diwall-browser-credential-import** endet mit 0, wenn jede Datei übernommen ist, und
sonst mit 1, nachdem es eine Zeile `error: CODE` auf die Fehlerausgabe geschrieben hat.

**mcp-server-diwall-browser-setup** endet mit 0, wenn der Befehl ausgeführt ist, mit 1 nach einer Ablehnung, die er als eine Zeile `refused CODE: message` auf die Fehlerausgabe schreibt, und mit 2, wenn seine Befehlszeile nicht verstanden wird.

# SIEHE AUCH

**gocryptfs**(1), **fusermount3**(1), **kdialog**(1), **zenity**(1)

Projekt: <https://github.com/RonanDavalan/mcp-server-diwall-browser> und
<https://mcp-diwall.davalan.fr>

# AUTOR

Ronan Davalan. Die weiteren Mitwirkenden stehen in `CONTRIBUTORS.md`.

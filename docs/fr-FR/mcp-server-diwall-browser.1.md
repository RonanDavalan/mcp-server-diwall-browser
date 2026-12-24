% MCP-SERVER-DIWALL-BROWSER(1) mcp-server-diwall-browser | Commandes utilisateur
% Ronan Davalan
% 2026-10-18

# NOM

mcp-server-diwall-browser - serveur MCP qui donne à un modèle de langage les yeux et les mains d'un opérateur dans son propre navigateur

# SYNOPSIS

**mcp-server-diwall-browser**

**mcp-server-diwall-browser-credential-create** **\--name** *NOM* **\--origin** *ORIGINE*… **\--username** *VALEUR* **\--generate-password**

**mcp-server-diwall-browser-credential-import** **\--source** *FICHIER* **\--name** *NOM* [**\--origin** *ORIGINE*…]

**mcp-server-diwall-browser-credential-import** **\--source-dir** *RÉPERTOIRE*

**mcp-server-diwall-browser-setup** [**check** [**\--json**]]

**mcp-server-diwall-browser-setup** **isolation** [*COMPTE*] [**\--port** *PORT*] [**\--json**]

**mcp-server-diwall-browser-setup** **normal** [**\--retirer** | **\--remove**] [**\--pause**]

**mcp-server-diwall-browser-setup** **create** [**\--temporary** | **\--crypt-dir** *RÉPERTOIRE* **\--mount-dir** *RÉPERTOIRE*] [**\--browser** *FAMILLE*]

**mcp-server-diwall-browser-setup** **permissions** [**\--show** | **\--mode** *MODE* | **\--site** *ORIGIN* **\--mode** *MODE* | **\--example** **account-that-matters**]

**mcp-server-diwall-browser-setup** **allow** *ADRESSE*

**mcp-server-diwall-browser-setup** **language** *CODE*

**mcp-server-diwall-browser-setup** {**open** | **browser** | **close**}

# DESCRIPTION

## Avant le premier usage

Le serveur ne travaille pas sans répertoire chiffré : le profil du navigateur auquel il s'attache garde les sessions ouvertes de l'opérateur, et elles ne doivent pas reposer en clair sur le disque. Il n'existe aucun mode sans chiffrement. L'installation du paquet se termine sur un message qui nomme les deux chemins vers le niveau normal, l'entrée du menu « Diwall MCP : sécuriser mon poste » et **mcp-server-diwall-browser-setup normal** (voir **ASSISTANT D'INSTALLATION**). Pour essayer d'abord le serveur, la première commande, lancée par l'opérateur dans un terminal, est **mcp-server-diwall-browser-setup** : sans argument elle lit la machine, ne change rien, dit si le niveau normal est en place et se termine sur la commande suivante à taper.

**mcp-server-diwall-browser-setup create \--temporary** fait un volume d'essai en mémoire, détruit par **close**, par l'arrêt de la machine ou par la fin de la session ; les sessions des sites, le journal d'audit et les captures sont perdus avec lui. **mcp-server-diwall-browser-setup create** fait un volume durable. L'opérateur tape le mot de passe à l'invite de **gocryptfs**(1), que l'assistant ne lit jamais, et ouvre ses sessions sur les sites dans le navigateur que **mcp-server-diwall-browser-setup browser** lance. Après avoir ajouté le serveur à un client MCP, redémarrez le client : une session déjà ouverte ne voit pas le nouveau serveur.

## Le serveur

**mcp-server-diwall-browser** est un serveur Model Context Protocol (MCP). Il s'attache, par le
Chrome DevTools Protocol, à un navigateur de la famille Chromium (Google Chrome, Chromium, Brave ou
Opera) que l'opérateur a lancé. Il donne au modèle de langage que le client MCP fait travailler
la même capture d'écran et le même arbre d'accessibilité qu'à l'opérateur, et le moyen d'agir
dans la même session déjà ouverte.

Le programme n'a aucune option. Un client MCP le lance comme processus enfant et lui parle sur
son entrée et sa sortie standard. Il n'ouvre aucun port en écoute et s'arrête quand le client
ferme son entrée. Il se connecte seulement au port de débogage du navigateur, sur l'interface de
boucle locale. Il ne lance ni ne ferme jamais le navigateur, et ne monte ni ne démonte jamais le
répertoire chiffré.

Le navigateur doit tourner sur un profil à lui, jamais sur le profil habituel de l'opérateur :

    google-chrome --user-data-dir=RÉPERTOIRE --remote-debugging-port=9 222

Le serveur refuse un profil par défaut (`profile_dir_is_default`) et un port de débogage joignable
au-delà de la boucle locale (`debug_endpoint_not_loopback`) ou tenu par un autre compte que le sien (`debug_endpoint_other_account`). Les identifiants, les captures, les
téléchargements et le journal d'audit sont gardés dans un répertoire chiffré (gocryptfs) que
l'opérateur ouvre ; tant qu'il est fermé, le serveur n'écrit rien. Tout outil sauf `status` écrit d'abord une ligne `started` dans le journal : quand elle ne peut pas s'écrire (journal non inscriptible, `journal/` en lecture seule, répertoire chiffré fermé ou non confirmé), l'appel est refusé (`journal_unavailable`) et rien n'atteint la page ; `status` dit alors `journal.state: unavailable` et la commande `mcp-server-diwall-browser-setup check`.
Installer le programme ne le configure pas. **mcp-server-diwall-browser-setup create** écrit le profil de l'opérateur (voir *Avant le premier usage* et **PROFIL DE L'OPÉRATEUR**) ; branchez ensuite le serveur à un client MCP ; avec Claude Code :

    claude mcp add --scope user diwall-browser -- mcp-server-diwall-browser

L'installation, le navigateur, le répertoire chiffré et chaque code de refus sont décrits dans le
guide de l'opérateur (voir **FICHIERS**).

# OUTILS

Le serveur offre dix-sept outils au modèle.

**status**
: Ce qui est configuré, ouvert, rattaché et autorisé, et ce qui bloque. Il fonctionne sans rien de configuré. Quand quelque chose bloque, `next_command` nomme la sous-commande de l'assistant qui le lève (un profil absent ou illisible, le répertoire chiffré, le navigateur, un réglage pas encore accusé).

**list_tabs**, **open_tab**, **close_tab**
: Les onglets de ce serveur. Le serveur ne travaille que dans les onglets qu'il a ouverts, jamais dans un onglet de l'opérateur.

**navigate**
: Charger une adresse http ou https dans l'un de ses onglets. L'adresse d'un site que la politique d'origines n'admet pas est refusée avant qu'une requête parte (`origin_not_allowed`) ; avec `discovery`, l'opérateur est interrogé d'abord.

**observe**
: Rendre l'image aux repères numérotés, l'arbre d'accessibilité et la liste des éléments. Les repères ne valent que pour cette observation. Avec la partie `text`, rendre aussi tout le texte visible de la page, avec ses sauts de ligne, sous le plafond `limits.max_text_chars` du profil.

**click**, **fill**, **select_option**, **press_key**, **scroll**, **handle_dialog**
: Agir sur un élément désigné par son repère. Un champ sensible ne se remplit que depuis un fichier d'identifiants (**fill** avec *credential_ref*), jamais depuis un texte, et un mot de passe n'entre que dans un champ sensible. Un clic, une touche et un texte sont annulés si la page change la cible au dernier instant. Accepter une boîte de dialogue **confirm** ou **prompt** demande une confirmation à l'opérateur. L'*intent_category* `submit`, déclarée sur le dernier clic ou la dernière touche Entrée qui envoie quelque chose à un tiers, ouvre aussi la fenêtre de confirmation. Un clic refusé dit sa cause dans *server.cause* (l'onglet est derrière un autre ou la fenêtre est réduite, la page a bougé sous le pointeur, quelque chose recouvre l'élément) ; dans un onglet derrière un autre, **scroll** déplace la vue sans la molette et le dit. **fill** avec *typing* `keys` envoie chaque caractère comme une touche, pour un éditeur qui n'enregistre qu'après de vraies touches ; *at_focus*, sur **fill** et sur **press_key** avec Entrée, vise l'élément qui a le focus quand aucun repère n'existe pour lui (jamais un cadre) ; **scroll** avec *hover* pose le pointeur sur un élément repéré pour que ce que la page dessine au survol reçoive des repères.

**wait**
: Attendre le chargement de la page, un texte ou un élément. Comme **scroll**, il est refusé sur un onglet qui montre un site que l'opérateur n'a pas admis, quoi qu'on attende.

**save_evidence**
: Garder une capture dans le répertoire chiffré.

**save_page**
: Garder tout le contenu d'une page, ou une conversation d'AI Studio ou de Qwen, dans le répertoire chiffré : le serveur fait défiler la page de haut en bas et écrit un fichier, `markdown` par défaut ou `html`, sans que le texte passe par le modèle. `region`, avec les valeurs de `observe`, garde un seul repère de la page : `main` laisse dehors le menu et l'historique d'un site. Le résultat donne le chemin, la taille, le nombre de tours et dit si le fichier est entier (avec la raison et le nombre de caractères manquants quand il ne l'est pas), jamais le texte. La valeur d'un champ, un texte caché et le contenu d'un cadre d'une autre origine ne sont jamais écrits.

**upload_file**
: Déposer un fichier du dépôt de l'opérateur (`depot/` du répertoire chiffré) dans un champ de fichier d'une page, après une fenêtre de confirmation qui nomme le fichier, sa taille, le début de son empreinte, le site et la destination du formulaire. Le modèle ne lit jamais le fichier et ne reçoit jamais son chemin ; un fichier par appel (`limits.upload_max_bytes` peut borner sa taille).

**hand_over**
: Donner un onglet à l'opérateur pour une étape qui lui revient (un code reçu, un défi visuel, un consentement). Une fenêtre du serveur nomme le site et la raison que donne le modèle ; le navigateur ne passe devant que lorsque l'opérateur appuie sur **Montrer l'onglet**. Tant que l'opérateur n'a pas répondu, tous les outils refusent cet onglet. La réponse est `done`, `declined` ou `timeout`, jamais ce qui a été tapé. Il faut `kdialog` ou `zenity` et un écran.

Chaque résultat arrive en texte et en `structuredContent`, que le schéma de sortie de l'outil décrit. Un seul geste à la fois dans un onglet (`gesture_in_progress`) et une seule fenêtre de confirmation ouverte à la fois ; un appel que le client abandonne ne fait plus rien ; un clic ou une touche qui a pu envoyer quelque chose ne se refait pas sur cet élément avant que l'onglet soit observé (`gesture_already_executed`). Le client qui exécute du code sur les outils est décrit à la section 2.2 du guide de l'opérateur.

# ASSISTANT D'INSTALLATION

**mcp-server-diwall-browser-setup** est un programme à part, que l'opérateur lance dans un terminal. Le serveur ne monte, ne démonte ni ne crée jamais rien ; aucun module du serveur n'importe l'assistant. L'assistant passe le terminal à **gocryptfs**(1) et ne lit, ne garde ni ne transmet jamais le mot de passe. Ses messages suivent la clé *language* du profil de l'opérateur, puis la locale de la session ; ses codes sont en anglais. Sans sous-commande, il lance **check**. L'installation du paquet se termine sur un message, dans la langue du système (l'anglais quand ce n'est ni le français, ni l'allemand, ni l'espagnol, ni le chinois simplifié), qui nomme les deux chemins vers le niveau normal : l'entrée du menu « Diwall MCP : sécuriser mon poste » et **mcp-server-diwall-browser-setup normal**. Ce message ne fait que dire : le script de fin d'installation tourne sans utilisateur ni écran, n'ouvre rien et ne change rien sur le poste.

**check** [**\--json**]
: Lit la machine et ne change rien ; il n'a besoin ni de terminal ni de mot de passe. Rapporte le mécanisme (**gocryptfs** sous Linux), **fusermount3**, `/dev/fuse`, la commande d'installation du gestionnaire de paquets (`apt`, `dnf`, `zypper` ou `pacman`) quand quelque chose manque, les volumes **gocryptfs** fermés trouvés aux endroits habituels, les volumes montés d'un autre genre (LUKS, eCryptfs, EncFS, CryFS), que le serveur ne prend pas en charge, le profil de l'opérateur et l'état de son volume, les navigateurs trouvés (avec la commande qui en installe un quand il n'y en a aucun), l'espace d'échange, présent ou absent (son chiffrement n'est pas déterminé), le terminal et l'écran, dit en une ligne si le niveau normal est en place (le compte `diwall-mcp` existe ou non) avec la commande et l'entrée du menu qui le mettent en place, et se termine sur la commande suivante. **\--json** affiche le même rapport sur une ligne, le niveau sous `level`.

**isolation** [*COMPTE*] [**\--port** *PORT*] [**\--json**]
: Lancée depuis le compte du modèle, en lecture seule : essaie les dix voies par lesquelles un modèle atteint un secret (répertoire chiffré, profil du navigateur, port de débogage, écouteur à la place du navigateur, profil et unité du serveur, journal, fenêtre de confirmation, mémoire, clavier et fichiers de démarrage, administration) et dit pour chacune `closed by the kernel`, `closed by the server`, `open`, `not measurable from here` ou `not applicable`, puis le niveau atteint. *COMPTE* est le compte sous lequel tourne le serveur (`diwall-mcp` s'il existe, sinon le compte courant). Elle n'écrit rien, ne demande aucun mot de passe, ne lance aucun **sudo**.

**normal** [**\--retirer** | **\--remove**] [**\--pause**]
: Met le niveau normal en place depuis un poste de départ, ou le retire. Elle demande un terminal, un compte administrateur
    et un système Debian, Ubuntu ou dérivé ; elle dit en trois lignes le niveau que vous avez, le niveau visé et ce que cela
    change au quotidien, liste ce qu'elle va créer (le compte `diwall-mcp`, son répertoire chiffré, l'accès de ce compte à
    votre écran, le pont vers le serveur, la règle qui ferme le port de débogage à tout autre compte, son navigateur),
    demande votre accord, puis joue huit étapes annoncées et se termine sur le rapport d'**isolation** et la ligne à donner
    au client MCP. **sudo** et **gocryptfs** demandent eux-mêmes leurs mots de passe ; la commande n'en lit, n'en garde ni
    n'en transmet aucun. Relancée, elle reprend là où elle s'était arrêtée. **\--retirer** défait exactement ce qu'elle a
    fait, après que vous avez tapé un mot qu'elle donne, le répertoire chiffré étant supprimé. **\--pause** attend la
    touche Entrée à la fin. Les messages suivent la langue du profil, puis celle du système (anglais, français, allemand, espagnol, chinois simplifié), et la commande écrit la langue de votre session dans le profil du compte réservé. L'entrée
    du menu « Diwall MCP : sécuriser mon poste » la lance.

**create** [**\--temporary**]
: Fait un volume, les répertoires du serveur en mode 700 et le profil de l'opérateur, écrit seulement une fois le volume vu monté, avec les réglages d'une installation neuve (tout site, sans fenêtre de confirmation, sans plafond : voir le profil de l'opérateur). **\--temporary** fait le volume sous `$XDG_RUNTIME_DIR`, qui doit être de la mémoire, et refuse sinon. Sans elle le volume est `~/Vaults/Main.enc`, ouvert dans `~/Vaults/Main`. Sur un processeur sans instructions AES, le volume est créé avec l'option `-xchacha` de **gocryptfs**.

**create** **\--crypt-dir** *RÉPERTOIRE* **\--mount-dir** *RÉPERTOIRE* [**\--browser** *FAMILLE*]
: La même chose, pour d'autres chemins absolus. Un *RÉPERTOIRE* qui contient déjà un volume **gocryptfs** est ouvert, non initialisé. *FAMILLE* est `chrome`, `chromium`, `brave` ou `opera` ; par défaut le premier trouvé. Un profil dont le volume est ouvert, fermé mais présent ou illisible n'est jamais remplacé ; les chemins du volume d'un profil dont le volume a disparu ou n'est pas **gocryptfs** sont remplacés, et ses sites gardés.

**open**
: Ouvre le volume du profil de l'opérateur.

**browser**
: Lance le navigateur sur le profil gardé dans le volume ouvert, détaché du terminal, avec `--user-data-dir` et `--remote-debugging-port`. Il refuse si le volume n'est pas ouvert, et il refuse (`profile_dir_of_another_browser`) un dossier de profil qui porte la marque d'un autre produit que la famille déclarée, comme le `Local State` d'Opera dans un dossier déclaré `chromium`. Il n'a pas besoin de terminal et ne lit aucun mot de passe : un modèle qui a un shell le lance lui-même. Il attend ensuite le port de débogage (dix secondes, quarante sur un profil neuf de Google Chrome) et dit quand il répond ou pourquoi il peut ne pas répondre : sur un profil neuf, Google Chrome montre d'abord ses conditions d'utilisation et garde le port fermé tant que l'opérateur ne les a pas acceptées, et le serveur ne les accepte jamais à la place de l'opérateur. Le navigateur est lancé avec `--password-store=basic`. La sortie se termine sur les deux étapes qui restent.

**close**
: Arrête le navigateur, attend qu'il se termine, puis démonte avec `fusermount3 -u`, jamais paresseusement ; avec Opera, il arrête aussi l'assistant de mise à jour qu'Opera lance en s'arrêtant. Un volume d'essai est détruit.

**permissions** [**\--show** | **\--mode** *MODE* | **\--site** *ORIGIN* **\--mode** *MODE* | **\--example** **account-that-matters**]
: Dit en langue courante le réglage des permissions en vigueur et le pose. Sans option, dans un terminal, il propose trois choix, `Free` (Libre), `Ask me before acting` (Me demander avant d'agir) et `Read only` (Lecture seule), pour tous les sites puis site par site, ou « comme le reste » ; il copie le profil vers `profile.json.bak-<date>`, l'écrit par remplacement et redit ce qui passera sans fenêtre. `Free` écrit ce qu'écrit une installation neuve, accusé compris. **\--show** n'écrit rien et ne demande pas de terminal. **\--mode** *MODE* (`manual`, `read_only` ou `dont_ask`) resserre sans question. La seule forme sans terminal qui ouvre quelque chose est **\--site** *ORIGINE* **\--mode** `accept_submits` ou `session`, pour une origine exacte : elle écrit la règle de ce site après avoir copié le profil vers `profile.json.bak-<date>`, n'écrit pas l'accusé (le serveur reste en `manual` tant que l'opérateur n'a pas accepté la fenêtre que le premier geste concerné ouvre) et refuse `bypass`, `"*"`, un joker, plus d'un site et un profil qui laisserait passer sans fenêtre un paiement, une suppression ou un changement de secret (`site_not_exact`, `one_site_only`, `red_list_open`). **\--example** **account-that-matters**, dans un terminal, demande les sites à autoriser, dit en une phrase chacun des changements et, quand l'opérateur tape le mot demandé, copie le profil puis l'écrit : ces seuls sites, une fenêtre avant chaque envoi, question d'une page, fichier, paiement, suppression et changement de secret, à deux réponses, et aucun bloc `limits`, de sorte que chaque borne reprend la valeur d'un profil qui ne l'écrit pas (`no_terminal`, `example_no_site`).

**allow** *ADRESSE*
: Ajoute un site à `allowed_origins` du profil de l'opérateur, pour un profil en `strict` ou `discovery`, sans éditer de JSON. Une adresse entière est réduite à son origine, un site déjà dans la liste n'est pas écrit deux fois, un joker de sous-domaine, un nom d'utilisateur ou un schéma autre que `http` et `https` sont refusés (`invalid_origin`). Elle exige un terminal (`no_terminal` sinon), ne réécrit rien d'autre du profil et laisse la politique d'origines telle quelle ; le serveur lit le site à son appel suivant.

**language** *CODE*
: Écrit la clé *language* du profil de l'opérateur (`auto`, `en`, `fr`, `de`, `es` ou `zh`), la langue de l'assistant, des refus du serveur, des repères d'une page enregistrée et de l'aide de **mcp-server-diwall-browser-credential-create**. Redite, elle ne réécrit pas un profil qui l'a déjà ; le fichier est remplacé de façon atomique en mode 600 et le serveur le lit à son appel suivant.

**create**, **open**, **close** et **allow** refusent avec `no_terminal` quand ils n'ont pas de terminal, et **permissions** sans option aussi. Un refus tient en une ligne, `refused CODE: message`, sur la sortie d'erreur ; les codes sont dans le guide de l'opérateur.

# PROFIL DE L'OPÉRATEUR

Le serveur relit le profil de l'opérateur à chaque appel : une modification prend effet sans
redémarrage. C'est un fichier JSON, cherché dans
`$XDG_CONFIG_HOME/mcp-server-diwall-browser/profile.json`, ou dans
`~/.config/mcp-server-diwall-browser/profile.json` quand `XDG_CONFIG_HOME` n'est pas défini, ou au
chemin absolu que donne la variable `MCP_DIWALL_BROWSER_PROFILE`. Le fichier est en mode 600 et
son répertoire en mode 700 ; sinon le serveur le refuse (`profile_invalid`). Le fichier ne contient
aucun secret. Une clé que cette version ne connaît pas est refusée aussi, jamais ignorée : le message nomme la clé et sa place, la version du serveur, dit que la clé peut venir d'une version plus récente et donne la commande **mcp-server-diwall-browser-setup check**, qui donne le schéma complet que cette version lit.

`schema_version`
: Toujours `1`.

`secrets_dir`
: L'endroit où le répertoire chiffré est ouvert (chemin absolu).

`secrets_crypt_dir`
: Le répertoire chiffré sur le disque (facultatif).

`allowed_origins`
: Les sites que le serveur lit, sur lesquels il agit et où il va : des origines, ou des jokers de sous-domaine comme `https://*.example.invalid`. Avec la politique `strict`, aucune autre adresse n'est ouverte, et d'une autre page seule l'origine est rendue.

`origin_policy`
: `strict` (ce que fait un profil sans la clé ; une installation neuve écrit `open`), `discovery` (l'opérateur répond à une fenêtre pour chaque origine que la liste ne contient pas : `Do not allow`, `This time only`, `While the browser is open` ou `Always`) ou `open` (tout site public ; les adresses et les noms locaux restent sur la liste sauf si `open_local` vaut `true` ; le port de débogage du navigateur reste refusé). `check_destinations` (`true` quand elle manque) : une écriture d'une page vers un site hors de la liste demande une fenêtre ; avec `false`, votre décision porte sur le site de l'onglet. Avec `discovery`, la fenêtre précède l'arrivée du modèle à une adresse, et un refus vaut pour la séance. Toute autre valeur est refusée.

`confirm_each_change`
: Origines de `allowed_origins` où chaque changement demande une confirmation.

`local_model_origins`, `declarations`
: Déclarations de l'opérateur, montrées par **status** et sans autre usage.

`browser`
: `family` (`chrome`, `chromium`, `brave` ou `opera`), `profile_dir` (le `--user-data-dir` du profil dédié) et `debug_port` (de 1 024 à 65 535, 9 222 par défaut).

`limits`
: `min_action_delay_ms` (250 par défaut), `max_actions_per_session` (1 000), `max_pages_per_session` (200) et `max_unprompted_per_hour` (30 : les gestes autres que `edit` qui passent sans fenêtre pendant une heure glissante) ; les valeurs entre parenthèses valent quand la clé manque, `0` veut dire sans plafond, et une installation neuve écrit `0` pour les trois. Un plafond atteint nomme la clé à relever dans `server.error.limit_key` ; la relever agit à l'appel suivant. Toute autre borne de taille, de nombre, de durée ou de largeur est aussi une clé de `limits` : une installation neuve n'en pose aucune sur les tailles et les nombres et garde quelques protections ; le guide de l'opérateur, section 5, les donne toutes.

`upload_dir`
: Le dépôt de fichiers que **upload_file** peut envoyer : un chemin absolu dans le répertoire chiffré, `depot/` du dossier du serveur par défaut (facultatif).

`label`
: Le nom du profil, des lettres minuscules, chiffres ou `-`, à la fin du titre de chaque fenêtre et dans les refus et **status** (facultatif).

`permissions`
: `mode`, ce que le serveur fait d'un geste qu'il détecte : `read_only`, `manual` (quand elle manque ; une installation neuve écrit `bypass`), `accept_submits`, `session`, `dont_ask` ou `bypass` ; `rules`, des règles qui donnent à un site son propre mode (`origins`, puis `mode`, ou des listes de catégories `allow`, `ask`, `ask_once` et `deny`) ; un réglage qui retire des fenêtres n'agit qu'après l'accusé de l'opérateur (le guide, section 5), sauf si `require_ack` vaut `false`, comme l'écrit une installation neuve ; `wait_s`, le temps d'attente d'une fenêtre de confirmation, de 0 à 86 400 secondes (0, par défaut : jusqu'à la réponse de l'opérateur) ; `notify_command`, un programme lancé à l'ouverture d'une fenêtre, sous forme de liste dont le premier élément est un chemin absolu (facultatif). Le programme doit appartenir à l'opérateur ou à root, et ni lui ni son répertoire ne doivent être modifiables par le groupe ou les autres.

Une clé qui configurerait les actions verrouillées (paiement, suppression) est refusée : seul le
code décide de ce qui est verrouillé. Le guide de l'opérateur donne un exemple complet.

# CONFIRMATION

La fenêtre s'ouvre pour les gestes que le réglage des permissions fait demander : un profil sans la clé `permissions`, `Ask me before acting` ou une règle. Une installation neuve ne demande rien.

Avant un paiement, une suppression irréversible ou un changement de secret, avant un envoi que le modèle déclare (`submit`), avant chaque fichier qu'**upload_file** envoie, et avant chaque
changement sur une origine de `confirm_each_change`, le serveur ouvre, par **kdialog** ou
**zenity**, une fenêtre intitulée « Diwall MCP — <catégorie> » (et le `label` du profil). Sa première ligne dit sur quel site l'assistant veut agir.
 Ses réponses sont `Do not allow` (ne pas autoriser, la réponse par défaut : Entrée, Échap, une fenêtre fermée ; `confirmation_denied`), `This time only` (cette fois seulement), `While the browser is open` (tant que le navigateur est ouvert : tout geste sur ce site passe sans fenêtre jusqu'à l'arrêt du navigateur ou du serveur) et `Always` (toujours : le serveur écrit dans le profil, après une sauvegarde, la règle `{"origins": ["…"], "always": true}` de ce site ; aucun outil que le modèle appelle ne l'écrit). Seules les deux premières sont offertes quand une liste `ask` d'une règle ou `confirm_each_change` retient la fenêtre, au plafond de l'heure, tant qu'un réglage attend son accusé, et par le formulaire du client. La fenêtre attend la réponse de l'opérateur, ou `permissions.wait_s` secondes quand le profil le règle (`confirmation_expired`) ; un appel que le client abandonne la ferme. Un mode ou une règle peut laisser passer un geste sans fenêtre, ou le refuser sans elle (`permission_denied`) ; le guide de l'opérateur donne les modes. `permissions.notify_command` est lancé à l'ouverture
d'une fenêtre, avec `DIWALL_MCP_LABEL`, `DIWALL_MCP_ORIGIN`, `DIWALL_MCP_CATEGORY` et `DIWALL_MCP_WAIT_S`. Elle exige un affichage dans l'environnement du serveur (`DISPLAY` ou
`WAYLAND_DISPLAY`) ; **status** indique le canal dans `confirmation_channel`.

Le serveur retient aussi, depuis juste avant un clic, une touche, le choix d'une option ou la réponse à une boîte de dialogue et jusqu'à une demi-seconde après que la page se tait (trois secondes au plus), les requêtes qui écrivent (toute méthode autre que **GET**, **HEAD** et **OPTIONS**, une balise, un formulaire qui poste) : elles reçoivent une décision pour le geste, comme un envoi déclaré (`submit`), que le modèle l'ait déclaré ou non, et elles échouent du côté du navigateur quand l'opérateur refuse. Une écriture vers une origine hors de `allowed_origins` demande une fenêtre dans tous les modes, `bypass` compris (`The page also sends information to: …`, qui nomme son hôte), sauf pour un site auquel l'opérateur a répondu `While the browser is open` ou `Always`, et avec `check_destinations` `false`. Le résultat et le journal portent `write_detected`, `write_to_unlisted_origin` et `declared_category_contradicted`, et `destinations`, qui nomme où vont les écritures (`unlisted`, `listed`, `more` : les origines seules, quatre au plus, les autres comptées), aussi sous `permissions.last_request` de **status**. Une requête **GET** n'est pas retenue, ni une requête **POST** qui ne fait que lire (une interrogation GraphQL que la page déclare et envoie vers sa propre origine, hors d'un site réglé sur `read_only`) ; **fill**, **scroll** et **wait** ne le sont pas non plus. Le résultat d'un geste dit s'il a atteint la page (`executed`) et, quand il l'a atteinte, ce qui a quitté le navigateur (`effect` : `sent`, `not_sent`, `partial`, `unknown` ou `none_seen`) et ce que le site a répondu (`answer` : `answered`, `rejected`, `failed` ou `none_seen`) ; chaque ligne de `write_detail` se termine par l'état de ses requêtes, `sent`, `failed` ou `interrupted`, et le code de la réponse quand il a été vu. Une écriture qu'un service worker envoie lui-même n'est ni retenue ni vue ; ce qui part par un WebSocket ou un worker partagé n'est pas retenu, et `effect` dit alors `unknown`.

# CRÉATION D'IDENTIFIANTS

**mcp-server-diwall-browser-credential-create** écrit un fichier d'identifiants dont il génère le mot de passe, dans son
propre processus, et ne le montre nulle part. Lancez-le vous-même, dans votre shell, avec le répertoire chiffré ouvert.

**\--name** *NOM*
: Nom du nouveau fichier, qui devient `NOM.json` dans le répertoire `credentials/`. Un nom déjà pris est refusé.

**\--origin** *ORIGINE*
: Une origine complète et exacte (`https://hôte`, avec un port s'il n'est pas celui par défaut, sans chemin). Obligatoire ; peut être répétée.

**\--username** *VALEUR*
: L'identifiant du compte.

**\--generate-password**
: Obligatoire. Génère un mot de passe de 32 caractères. Aucun mot de passe n'est jamais donné sur la ligne de commande.

**\--help**
: Affiche l'usage et se termine avec 0.

Il écrit `created: NOM` sur sa sortie standard, n'ouvre aucune connexion et écrit le fichier en mode 600.

# IMPORT D'IDENTIFIANTS

**mcp-server-diwall-browser-credential-import** convertit un fichier d'identifiants d'un autre
format, gardé dans le répertoire chiffré ouvert, en un fichier que le serveur lit, dans son propre
processus et sans montrer aucune valeur. Lancez-le vous-même, dans votre shell, avec le répertoire
chiffré ouvert.

**\--source** *FICHIER*
: Chemin absolu de l'ancien fichier, sous le répertoire chiffré. Obligatoire avec **\--name**, sauf si **\--source-dir** est donné.

**\--name** *NOM*
: Nom du nouveau fichier, qui devient `NOM.json` dans le répertoire `credentials/`.

**\--origin** *ORIGINE*
: Une origine complète (`https://hôte`, avec un port s'il n'est pas celui par défaut). Peut être répétée. Sans elle, chaque hôte de l'ancien fichier devient `https://hôte`.

**\--source-dir** *RÉPERTOIRE*
: Chemin absolu d'un répertoire d'anciens fichiers ; chaque fichier qui se termine par `.json` est converti à son tour. Exclut les trois options précédentes.

La commande écrit une ligne JSON par fichier sur sa sortie standard. Seuls le nom d'utilisateur et
le mot de passe sont repris ; un second facteur ne l'est pas. Elle n'écrase rien et ne supprime rien.

# ENVIRONNEMENT

`MCP_DIWALL_BROWSER_PROFILE`
: Chemin absolu du profil de l'opérateur, à la place de l'emplacement habituel.

`XDG_RUNTIME_DIR`
: Où l'assistant d'installation garde un volume d'essai : de la mémoire, détruite à l'arrêt de la machine.

`XDG_CONFIG_HOME`
: Base de l'emplacement habituel du profil de l'opérateur.

`DISPLAY`, `WAYLAND_DISPLAY`
: L'affichage sur lequel s'ouvre la fenêtre de confirmation.

# PAQUETS

Le serveur est livré en paquets natifs, installés depuis le dossier qui contient le fichier téléchargé :

Debian 12, 13 et 14, Ubuntu 24.04 et 26.04
: `sudo apt install ./mcp-server-diwall-browser_0.0.4-1_all.deb`

Fedora 44
: `sudo dnf install ./mcp-server-diwall-browser-0.0.4-1.fc44.noarch.rpm`

openSUSE Leap 16.0
: `sudo zypper install --allow-unsigned-rpm ./mcp-server-diwall-browser-0.0.4-1.leap160.noarch.rpm`

Arch Linux
: `sudo pacman -U ./mcp-server-diwall-browser-0.0.4-1-any.pkg.tar.zst`

Le paquet de cette version a été installé et essayé dans une machine virtuelle avec son bureau sous Debian 12, 13 et 14, Fedora 44, openSUSE Leap 16.0 et Arch Linux, et sur un Raspberry Pi 4 (ARM 64 bits, Debian 13) ; sous Ubuntu 24.04 et 26.04, l'installation et le retrait sont contrôlés en conteneur. Ubuntu 22.04 n'est pas pris en charge : son Python est plus ancien que 3.11.

# FICHIERS

`/usr/bin/mcp-server-diwall-browser`, `/usr/bin/mcp-server-diwall-browser-credential-create`, `/usr/bin/mcp-server-diwall-browser-credential-import`, `/usr/bin/mcp-server-diwall-browser-setup`
: Les quatre commandes.

`/usr/lib/mcp-server-diwall-browser`
: Le programme et son environnement virtuel Python, créé par le paquet à l'installation, qui demande une connexion au réseau pour cette étape.

`/usr/share/doc/mcp-server-diwall-browser/examples/`
: Profils d'exemple complets : libre, comme la version 0.0.2, comme la version 0.0.1, et pour un compte où une erreur coûte quelque chose.

`/usr/share/doc/mcp-server-diwall-browser/fr/OPERATOR_GUIDE.md`
: Le guide de l'opérateur : installation, navigateur, répertoire chiffré, profil, identifiants et codes de refus.

`/usr/share/doc/mcp-server-diwall-browser/OPERATOR_GUIDE.md`
: Le même guide, en anglais, langue de la source.

`~/.config/mcp-server-diwall-browser/profile.json`
: Le profil de l'opérateur.

*secrets_dir*`/mcp-server-diwall-browser/`
: Écrit par le serveur dans le seul répertoire chiffré ouvert : `credentials/`, `browser-profile/`, `journal/operations.jsonl`, `evidence/`, `downloads/` et `run/tabs.json`. Il y crée aussi `depot/` : vous y posez les fichiers que **upload_file** peut envoyer.

# CODE DE SORTIE

**mcp-server-diwall-browser** se termine avec 0 quand le client MCP ferme son entrée. Le refus d'un
outil est un résultat rendu au client, avec un code, et non un code de sortie.

**mcp-server-diwall-browser-credential-create** se termine avec 0 quand le fichier est écrit et avec 1 sinon, après avoir écrit
une ligne `error: CODE` sur sa sortie d'erreur.

**mcp-server-diwall-browser-credential-import** se termine avec 0 quand chaque fichier est repris et
avec 1 sinon, après avoir écrit une ligne `error: CODE` sur sa sortie d'erreur.

**mcp-server-diwall-browser-setup** se termine avec 0 quand la commande est faite, avec 1 après un refus, qu'il écrit en une ligne `refused CODE: message` sur sa sortie d'erreur, et avec 2 quand sa ligne de commande n'est pas comprise.

# VOIR AUSSI

**gocryptfs**(1), **fusermount3**(1), **kdialog**(1), **zenity**(1)

Projet : <https://github.com/RonanDavalan/mcp-server-diwall-browser> et
<https://mcp-diwall.davalan.fr>

# AUTEUR

Ronan Davalan. Les autres contributeurs sont listés dans `CONTRIBUTORS.md`.

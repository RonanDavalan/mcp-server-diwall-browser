# mcp-server-diwall-browser

[English](../../README.md) | **Français** | [Deutsch](../de-DE/README.md) | [Español](../es-ES/README.md) | [简体中文](../zh-CN/README.md)

[![Version](https://img.shields.io/badge/version-0.0.4-blue)](https://github.com/RonanDavalan/mcp-server-diwall-browser/releases)
[![Licence](https://img.shields.io/badge/license-MIT-green)](../../LICENSE)
[![Plateforme](https://img.shields.io/badge/platform-Linux-black)](https://mcp-diwall.davalan.fr/fr/guides/installer/)
[![RonanDavalan/mcp-server-diwall-browser MCP server](https://glama.ai/mcp/servers/RonanDavalan/mcp-server-diwall-browser/badges/score.svg)](https://glama.ai/mcp/servers/RonanDavalan/mcp-server-diwall-browser)

https://github.com/user-attachments/assets/006af488-2a79-4728-b464-663295584b5c

Un serveur MCP qui donne à un modèle de langage les yeux et les mains d'un opérateur dans le navigateur
même de l'opérateur, par le protocole Chrome DevTools : le modèle voit la même capture d'écran et le
même arbre d'accessibilité que l'opérateur, et agit dans la même session authentifiée. Il lui faut un
navigateur de la famille Chromium que l'opérateur démarre avec un profil dédié et un port de débogage lié
à l'interface de bouclage, ainsi qu'un répertoire chiffré (gocryptfs) pour les identifiants, les captures,
les téléchargements et les fichiers que le modèle peut joindre à un formulaire.

## La démonstration en 34 secondes

Un modèle qui pilote votre navigateur lit ce que la page affiche, numéro de carte compris. Avec Diwall MCP, les champs sensibles sont masqués dans l'image que le modèle reçoit, un mot de passe ne se tape jamais en clair, et, avec un réglage qui demande, une fenêtre s'ouvre sur votre écran avant un paiement : elle attend votre réponse, et rien n'est envoyé avant elle. Sélectionnez l'image pour lire le film (34 s, sans son, sous-titres en [SRT](../media/demonstration-diwall-mcp-fr.srt) et [WebVTT](../media/demonstration-diwall-mcp-fr.vtt) ; une copie [WebM](../media/demonstration-diwall-mcp-fr.webm) est à côté). Le film a été tourné avec la version 0.0.2, avec un réglage qui demande.

[![Démonstration de Diwall MCP : le numéro de carte, les champs masqués, la fenêtre de confirmation](../media/demonstration-diwall-mcp-fr-apercu.png)](../media/demonstration-diwall-mcp-fr.mp4)

## Navigation libre à l'installation, réglable comme dans un navigateur

À partir de la version 0.0.3, une installation neuve laisse la navigation libre : le modèle ouvre tout site, cet ordinateur et son réseau compris, et agit sans vous demander. Vous réglez ces permissions comme celles d'un navigateur : `mcp-server-diwall-browser-setup permissions` propose `Free` (Libre), `Ask me before acting` (Me demander avant d'agir) et `Read only` (Lecture seule), et le profil de l'opérateur peut limiter les sites. Pour un compte où une erreur coûte quelque chose, `mcp-server-diwall-browser-setup permissions --example account-that-matters` n'admet que les sites que vous nommez, ouvre une fenêtre avant chaque envoi et ne lève aucune borne. Quand une fenêtre s'ouvre, elle offre quatre réponses : `Do not allow`, `This time only`, `While the browser is open` et `Always`. Des profils d'exemple complets sont dans [docs/examples/](../examples/) et, avec un paquet, dans `/usr/share/doc/mcp-server-diwall-browser/examples/`. Une mise à jour ne change rien à une installation en place.

Une page peut porter un texte écrit pour le modèle, et sur une installation libre aucune fenêtre ne se tient entre ce texte et un paiement ou une suppression : choisissez `Ask me before acting`, ou donnez au modèle un compte à lui (section 5 du [guide](OPERATOR_GUIDE.md)).

## Avant le premier usage

Le serveur ne travaille pas sans répertoire chiffré : le profil du navigateur auquel il s'attache garde vos sessions
ouvertes, et elles ne doivent pas reposer en clair sur le disque. Il n'existe aucun mode sans chiffrement. La fin de
l'installation dit, dans la langue de votre système, comment régler votre poste : l'entrée « Diwall MCP : sécuriser mon poste »
du menu des applications, ou `mcp-server-diwall-browser-setup normal` dans un terminal à vous, toutes deux après votre accord (le niveau normal, plus bas).
Pour essayer d'abord le serveur, la première commande, que vous lancez vous-même dans un terminal, est
`mcp-server-diwall-browser-setup` : elle lit votre machine, dit si le niveau normal est en place et se termine sur la commande suivante à taper.

Les fenêtres que le serveur ouvre, l'assistant et les refus parlent anglais, français, allemand, espagnol ou chinois
simplifié. Ils suivent la langue de votre session, ou la clé `language` du profil d'opérateur (section 5 du guide).

- `mcp-server-diwall-browser-setup create --temporary` fait un volume en mémoire, pour un essai. Le fermer, arrêter la
  machine ou terminer votre session le détruit, et avec lui les sessions des sites que vous avez ouvertes dans le
  navigateur, le journal d'audit et les captures.
- `mcp-server-diwall-browser-setup create` fait un volume durable.
- `mcp-server-diwall-browser-setup open`, `browser` et `close` ouvrent le volume, lancent le navigateur sur son profil
  et arrêtent les deux. `browser` attend le port du navigateur et vous dit ce qu'un profil neuf de Google Chrome vous demande d'abord (une fenêtre de conditions d'utilisation à accepter vous-même).
- `mcp-server-diwall-browser-setup normal` met le niveau normal en place depuis le poste de départ (un compte pour le serveur, son répertoire chiffré, le pont, la règle du port de débogage) après votre accord, une étape annoncée à la fois, et `normal --retirer` le retire ; le menu des applications l'offre sous « Diwall MCP : sécuriser mon poste » ;

- `mcp-server-diwall-browser-setup allow https://example.invalid` ajoute un site à la liste des sites que le modèle peut ouvrir avec les politiques `strict` et `discovery`, sans éditer de JSON ;
- `mcp-server-diwall-browser-setup permissions` dit le réglage des permissions en vigueur, le pose site par site et l'accuse, et avec `--site` règle un site sur vos mots ;
  `--show` ne fait que lire, `--mode manual` resserre sans question.

Vous tapez vous-même le mot de passe, à l'invite de `gocryptfs` ; l'assistant ne le lit jamais. Vous ouvrez vous-même
vos sessions sur vos sites, dans le navigateur qu'il lance. Après avoir ajouté le serveur à votre client MCP,
redémarrez le client : une session déjà ouverte ne le voit pas. Les étapes, les refus et la voie manuelle sont dans la
section « Premier lancement » de [docs/fr-FR/OPERATOR_GUIDE.md](OPERATOR_GUIDE.md).

Retirer le paquet (`apt remove`, `apt purge`) garde votre profil et votre répertoire chiffré, exprès : la section 4 du guide dit comment les supprimer aussi.

## Les sites que le modèle lit

La liste des sites du profil de l'opérateur borne ce que le modèle lit, ce sur quoi il agit et où il va : une adresse d'un site que la liste
ne contient pas n'est ni ouverte ni chargée par le modèle, et rien n'est demandé à ce site. La clé `origin_policy` choisit ce que fait le
serveur d'une telle origine :

- `strict` (ce que fait un profil sans la clé) : l'origine est refusée, et seule l'origine est rendue.
- `discovery` : le serveur vous interroge dans une fenêtre, une fois par origine, avant que le modèle y aille ou la lise : `Do not allow` (ne pas autoriser, la
  réponse par défaut, qui vaut pour la séance), `This time only` (cette fois seulement), `While the browser is open` (tant que le navigateur est
  ouvert) ou `Always` (toujours), qui écrit cette origine exacte et sa règle dans votre profil.
- `open` : tout site public est ouvert, lu et agi, et son contenu part chez le fournisseur du modèle ; les adresses et les noms locaux restent sur la liste sauf si `open_local` vaut `true`, comme l'écrit une installation neuve. C'est la politique la plus libre et la plus risquée, et le choix vous appartient.

Une navigation que la page lance elle-même, une redirection ou un lien, n'est pas arrêtée ; ce que le modèle lit de la page atteinte suit la
même règle. Les paiements, les suppressions irréversibles et les changements de secret suivent votre réglage de permissions, et un identifiant
n'est saisi que sur l'origine exacte à laquelle il est lié et ne part que vers cette origine, dans les trois politiques. Les mots qui les verrouillent sont dans cinq langues (français, anglais, allemand,
espagnol, chinois), et un champ qui nomme la récupération du compte (`recovery`, `récupération`, `secours`, `Wiederherstellung`, `recuperación`, `恢复`) demande la fenêtre
d'un changement de secret, puisqu'un site l'enregistre seul et ne laisse aucun bouton à verrouiller (sections 9 et 12 du guide). Le détail est dans la
section 5 de [docs/OPERATOR_GUIDE.md](OPERATOR_GUIDE.md).

Ce que le serveur fait d'un geste qu'il détecte, c'est à vous de le régler, pour tous les sites ou un à un : six modes de permission, de `read_only` à `bypass`.
`manual`, une fenêtre pour chaque geste qui en demande une, est ce que fait un profil sans la clé ; une installation neuve écrit `bypass`. Un réglage qui retire des fenêtres
n'agit qu'après votre accusé (sauf si le profil dit `require_ack: false`), et `mcp-server-diwall-browser-setup permissions` le règle et l'accuse sans écrire de JSON. Un modèle qui a un shell écrit la règle d'un site quand vos propres mots nomment ce site (`permissions --site … --mode accept_submits`) ; une fenêtre demande alors votre accusé avant que rien ne s'ouvre. Sur un réseau social, un « j'aime » et une publication sont la même écriture : ouvrir les envois d'un site ouvre les deux. `bypass` laisse partir
paiements, suppressions et changements de secret sans fenêtre ; il est fait pour un conteneur, une machine virtuelle, un banc d'essai, ou un site que vous avez
pesé (section 5 du guide).

Le serveur ne croit pas un bouton sur parole. Pour un clic, une touche, un choix et une réponse à une boîte de dialogue, il retient les requêtes d'écriture de la page
jusqu'à la décision du geste, une fois pour toutes, que le modèle ait déclaré un envoi ou non : sauf si `check_destinations` vaut `false`, une écriture vers un site hors de votre liste demande une fenêtre dans tous les modes,
`bypass` compris (certains envois y échappent, ce que dit la section 12 du guide : la première requête d'une fenêtre qu'un script de la page ouvre, ce qu'envoie un WebSocket, un service worker ou un worker partagé de la page, et ce qui passe par WebRTC), et le résultat, le journal et `status` nomment ce site (`destinations`). La limite se dit avant d'ouvrir un réglage : un paiement qu'aucun mot, aucun champ de carte et aucune déclaration ne signalent part avec les envois
acceptés dans les modes qui retirent la fenêtre ; refusez donc les envois et les paiements d'un site où rien ne doit partir (sections 5, 9 et 12 du guide).

## Le modèle agit pour vous

Le modèle pilote votre navigateur pour votre compte : dans les sessions où vous êtes connecté, sur la tâche que vous lui avez confiée, au rythme d'une personne. Ce n'est pas un robot. Ce que fait le serveur pour que la navigation reste celle d'une personne : il se rattache à votre navigateur et n'en lance aucun ; il ne change ni l'identité ni les en-têtes de ce navigateur ; il attend au moins 250 ms entre deux actions et respecte les plafonds d'actions et de pages que votre profil pose (une installation neuve n'en pose aucun) ; par défaut, il vous demande avant un paiement, une suppression, un changement de secret, un envoi ou un fichier qui part. Le guide que le serveur donne au modèle dit la même chose : une page à la fois, rien de collecté en masse, aucune demande répétée à une personne ou à un service. Le serveur ne passe aucune épreuve à votre place : une épreuve visuelle ou un code envoyé à vous est le vôtre, le modèle s'arrête et vous passe l'onglet (`hand_over`), que tous les outils refusent alors jusqu'à votre réponse à une fenêtre du serveur ([section 8 du guide de l'opérateur](OPERATOR_GUIDE.md#le-modèle-agit-pour-vous)).

## Installer

Sous Linux, le serveur est livré en paquets natifs. Téléchargez celui de votre système sur la page
[Releases](https://github.com/RonanDavalan/mcp-server-diwall-browser/releases) du dépôt ou depuis le [guide d'installation du site](https://mcp-diwall.davalan.fr/fr/guides/installer/), puis installez-le depuis le dossier
qui le contient :

| Système | Commande |
|---|---|
| Debian 12, 13 et 14, Ubuntu 24.04 et 26.04 | `sudo apt install ./mcp-server-diwall-browser_0.0.4-1_all.deb` |
| Fedora 44 | `sudo dnf install ./mcp-server-diwall-browser-0.0.4-1.fc44.noarch.rpm` |
| openSUSE Leap 16.0 | `sudo zypper install --allow-unsigned-rpm ./mcp-server-diwall-browser-0.0.4-1.leap160.noarch.rpm` |
| Arch Linux | `sudo pacman -U ./mcp-server-diwall-browser-0.0.4-1-any.pkg.tar.zst` |

Le paquet de cette version a été installé et essayé dans une machine virtuelle avec son bureau sous Debian 12, 13
et 14, Fedora 44, openSUSE Leap 16.0 et Arch Linux, et sur un Raspberry Pi 4 (ARM 64 bits, Debian 13) ; sous Ubuntu
24.04 et 26.04, l'installation et le retrait sont contrôlés en conteneur. Ubuntu 22.04 n'est pas pris en charge : son
Python est plus ancien que 3.11.
L'installation demande une connexion au réseau : le paquet crée un environnement virtuel Python et y installe
les dépendances, aux versions que le projet a testées. La page de manuel est `man mcp-server-diwall-browser`.
Pour installer depuis un clone du dépôt, suivez [docs/fr-FR/OPERATOR_GUIDE.md](OPERATOR_GUIDE.md).

Une machine ARM 64 bits prend le même `.deb`, puisque le paquet ne dépend pas de l'architecture : un Raspberry Pi 4 sous Debian 13 a été essayé avec le paquet de cette version (voir « Ce qui est testé, ce qui ne l'est pas »). Le navigateur y est le Chromium de la distribution.

## Le brancher à un client MCP

Le serveur parle MCP sur l'entrée et la sortie standard. Avec un paquet installé, la commande est
`mcp-server-diwall-browser` et le profil d'opérateur est lu à sa place habituelle :

```
claude mcp add --scope user diwall-browser -- mcp-server-diwall-browser
```

Pour un autre client MCP, avec un paquet installé, le bloc `mcpServers` n'a pas besoin de `env` :

```json
{
  "mcpServers": {
    "diwall-browser": {
      "command": "mcp-server-diwall-browser"
    }
  }
}
```

Depuis un clone du dépôt, avec Claude Code :

```
claude mcp add --scope user diwall-browser \
  -e MCP_DIWALL_BROWSER_PROFILE="$HOME/.config/mcp-server-diwall-browser/profile.json" \
  -- "$HOME/mcp-server-diwall-browser/.venv/bin/python" -m mcp_server_diwall_browser
```

Pour un autre client MCP, le bloc générique `mcpServers`. Le client ne développe pas `~` : cette
commande affiche le bloc avec votre répertoire personnel dans les chemins, prêt à coller dans sa
configuration :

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

Adaptez `~/mcp-server-diwall-browser` à l'endroit où vous avez cloné le dépôt, et le chemin du
profil à l'endroit où vous avez écrit votre profil d'opérateur. La variable peut être omise quand le profil
d'opérateur est à sa place habituelle, `~/.config/mcp-server-diwall-browser/profile.json`. La forme de la
commande `claude mcp add` a été vérifiée avec `claude mcp add --help`, puis lancée par l'opérateur sous
Debian : `claude mcp list` montrait le serveur connecté. Les tests démarrent le serveur exactement comme ces
deux blocs : `python -m mcp_server_diwall_browser` avec `MCP_DIWALL_BROWSER_PROFILE` définie.

Tout ce qui précède (installer, démarrer le navigateur, ouvrir le répertoire chiffré, écrire le profil
d'opérateur) est dans [docs/fr-FR/OPERATOR_GUIDE.md](OPERATOR_GUIDE.md). Le fonctionnement et ses raisons sont
dans [docs/fr-FR/ARCHITECTURE.md](ARCHITECTURE.md).

Certains clients laissent le modèle écrire un code qui appelle les outils (Code Mode). Le serveur n'exécute aucun
code et n'ajoute aucun outil pour cela : chaque résultat arrive aussi en contenu structuré, un seul geste court à la
fois dans un onglet, une seule fenêtre est ouverte à la fois, et un appel que le client abandonne ne fait plus rien.
Le bac de code d'un client peut avoir son propre réseau, que le serveur ne voit pas (section 2.2 du guide).

## Ce que le modèle voit

![La page de démonstration telle que le modèle la reçoit](../images/observe-demo.png)

L'image ci-dessus a été produite par `scripts/smoke_test.py` à partir de la page de démonstration locale
(`docs/demo/index.html`). Les repères numérotés sont dessinés par le serveur : une action désigne un
élément par son repère. Le champ de mot de passe, que la page a rempli elle-même, est masqué par un
rectangle plein, et sa valeur est retenue dans le texte que reçoit le modèle (`redacted_fields` vaut 1).

Le modèle écrit là où une page l'attend : un champ dans une racine d'ombre ouverte, un éditeur qui n'enregistre qu'après de
vraies touches (`typing` réglé à `keys`), l'élément qui a le focus quand aucun repère n'existe pour lui, atteint par `Tab` et pressé avec `at_focus` (une barre haute dessinée hors de l'arbre ; `observe` dit où est le focus ; jamais
dans un cadre), une liste personnalisée choisie par le chemin que le refus nomme, les choix d'un menu ou d'une liste qu'un clic ouvre (une liste de modèles, un menu de réglages), chacun avec son repère et son rôle, un bouton que la page ne dessine qu'au
survol (`hover`), un fichier envoyé par le champ caché d'un bouton qui n'ouvre aucun sélecteur de fichiers ; un
téléchargement qui dépasse le clic est rapporté avec son état. `mcp-server-diwall-browser-credential-create` écrit un fichier
d'identifiants avec un mot de passe généré qu'il ne montre nulle part. Le détail est dans les sections 6, 7 et 9 de
[docs/OPERATOR_GUIDE.md](OPERATOR_GUIDE.md).

`save_page` garde une page entière, ou une conversation d'AI Studio ou de Qwen, dans le répertoire chiffré sans que le texte passe par le modèle : le serveur fait défiler la page, lit ce qu'une personne lit et écrit un fichier `markdown` ou `html`. La valeur d'un champ, un texte caché et le contenu d'un cadre d'une autre origine n'y sont jamais (section 7 de [docs/fr-FR/OPERATOR_GUIDE.md](OPERATOR_GUIDE.md)).

## Ce que Diwall MCP n'est pas

Diwall MCP prête à un modèle votre propre navigateur pour les tâches que vous feriez vous-même, sur de vrais comptes. Ce n'est pas un banc pour tester des applications web, et il ne prétend pas en être un :

- **Ni script, ni console, ni trace réseau.** Il n'exécute aucun script fourni par le modèle ou par une page, et n'a aucun outil qui lise la console ou les requêtes d'une page. Pour déboguer ou piloter par script une application web, utilisez un outil fait pour cela.
- **Une page longue coûte du contexte.** `observe` rend les repères et l'arbre de la page, soit beaucoup de lignes sur une page longue, et une installation neuve n'y met aucun plafond. `region`, `contains` et `role` réduisent ce qu'il rend ; `limits.max_marks`, `limits.max_tree_lines` et `limits.max_text_chars` du profil le bornent.
- **Un onglet derrière un autre n'est pas peint.** Le navigateur n'y dessine rien : un clic est refusé, `scroll` déplace la vue sans la molette, et `save_page` dit quand son fichier est incomplet.
- **`fill` ne rend pas la valeur.** Il répond `<typed>` ; observez de nouveau pour lire ce que le champ contient.
- **Un contrôle fait pour une personne est le vôtre.** Le serveur n'a aucun outil qui résolve une épreuve visuelle ou lise un code qu'on vous envoie : le modèle vous donne l'onglet (`hand_over`), attend, et ne reçoit jamais ce que vous avez tapé.
- **Libre est le réglage d'une installation neuve, non une promesse pour un compte qui compte.** Avant de lui prêter une banque, une boutique ou une messagerie, choisissez `Ask me before acting` et limitez les sites (`mcp-server-diwall-browser-setup permissions`).

## Ce qui est testé, ce qui ne l'est pas

Testé :

- La suite complète, sous Debian 13 avec Python 3.12.11 et les dépendances de `requirements.lock` : sans
  navigateur, 5 056 tests passent, 1 est ignoré (un test qui ne s'exécute qu'en root) et les 1 057 qui exigent un navigateur sont désélectionnés ; avec Google Chrome 159.0.8154.112 (sans interface, profil temporaire vierge), 6 113 tests passent et 1 est ignoré (le test qui ne s'exécute qu'en root), sans échec attendu.
- Tests de téléchargement : deux échouaient au hasard, 7 et 8 fois sur 30 exécutions de chacun seul, parce
  que le serveur refermait le réglage de téléchargement avant que le navigateur ait choisi quoi faire du
  téléchargement. Après la modification, ils ont échoué 3 et 1 fois sur 130 exécutions de chacun seul ; les 3
  étaient une lecture, dans le test lui-même, d'un fichier que le navigateur renomme, qui est désormais un
  seul assistant ignorant le renommage. Depuis, chacun des deux seul a échoué 0 fois sur 200 exécutions, deux
  fois de suite. Un troisième test, qui refermait aussitôt le réglage et attendait qu'un téléchargement
  tardif soit refusé, a échoué 4 fois sur 200 seul : le vrai navigateur peut choisir avant que le serveur
  referme le réglage, si bien que ce test est remplacé par des tests sur un navigateur simulé. Les mesures et
  ce qui reste sont dans `docs/JOURNAL.md`.
- `scripts/smoke_test.py` rend 0 contre Google Chrome 155.0.8059.84 et 3 quand aucun navigateur n'est trouvé.
- Un Raspberry Pi 4 Model B de 8 Go, Raspberry Pi OS sur Debian 13 (aarch64), Python 3.13.5 et Chromium 155.0.8059.79 (156.0.8078.79 pour la première page, le volume et la fenêtre de confirmation) : le `.deb` installé par `apt` ; le premier lancement de l'assistant d'installation de bout en bout avec le vrai `gocryptfs` (volumes temporaire et durable, navigateur, fermeture) ; `scripts/smoke_test.py` qui rend 0 ; le serveur piloté par un vrai client MCP sur un Chromium visible, avec fenêtre et non sans interface, sur un écran X11 virtuel, avec la fenêtre de confirmation native de `zenity` ouverte puis répondue par des touches qu'envoie un programme, sur un écran X11 virtuel et sur un écran Wayland sans moniteur (`labwc`) : `Yes` laisse passer une requête, `No` et `Later` aucune ; puis le paquet retiré et purgé, sans fichier restant. La suite complète y a donné 2 694 tests réussis et 1 ignoré en 15 minutes (cinq sont des mesures de ce poste que le dépôt ne contient pas). La première page chargée par un Chromium qui vient de démarrer a pris 25 secondes quand le navigateur gardait son magasin de mots de passe et moins de 2 secondes avec `--password-store=basic`, ce qui a fait échouer trois tests lors d'un premier passage dont les navigateurs n'avaient pas l'option (guide, section 12). Un volume créé là-bas emploie `-xchacha`, le processeur n'ayant pas d'instructions AES (guide, section 1).
- Les repères et les masques à une échelle d'écran de 1, 1,5 et 2, sur un Chromium 141 sans interface : le
  cadre de chaque repère visible est à moins de deux pixels du cadre que donne le navigateur lui-même, chaque
  pixel du champ de mot de passe de la page de démonstration est sous son masque, et le masque ne dépasse pas
  de plus de deux pixels (`tests/test_scale_integration.py`). Avant la correction, un masque ne couvrait pas
  son champ à une échelle supérieure à 1. Un vrai écran à 1,5 n'a pas été mesuré.
- Le zoom de page, à 100, 125, 150 et 200 % et à des échelles d'écran de 1 et 1,5, sur un Chromium 141 sans
  interface dont le profil vierge garde le zoom comme valeur par défaut : l'image que reçoit le modèle est la
  vue entière, le champ de mot de passe de la page de démonstration est sous son masque, comme celui d'une
  page défilée pour qu'il se trouve près du bas ou au milieu de la vue ; le masque ne dépasse pas de plus de
  deux pixels du champ, et dans les 16 placements mesurés aucun bord de masque ne se trouvait à l'intérieur
  de son champ (`tests/test_zoom_integration.py`, `tests/test_zoom_scrolled_integration.py`). Avant la
  correction, à 125, 150 et 200 %, 0 % du champ était couvert et `capture` lisait `ok`. Aucune image n'est
  publiée (`capture` lit `unavailable`, l'arbre est toujours servi) quand le navigateur ne donne aucun zoom
  utilisable, quand le zoom change pendant la capture, ou quand l'image s'écarte de plus de deux pixels de la
  taille de la vue sur l'un des axes (`tests/test_perception_zoom.py`, qui n'exige aucun navigateur). Sous
  Chrome 154, l'opérateur a mesuré la taille de l'image découpée telle que le navigateur la lit (la vue à
  chaque zoom, un pixel de moins en hauteur à 125 %) ; les tests de zoom y ont été rejoués plus tard
  (ci-dessous).
- Un clic du serveur atteint sa cible à des zooms de page de 100, 125, 150 et 200 % et à des échelles
  d'écran de 1 et 1,5, sur un Chromium 141 sans interface dont le profil vierge garde le zoom comme valeur
  par défaut. Le clic est celui du serveur (`Actions.click`, avec son garde-fou et ses limites) ; la page de
  test compte ce que reçoit chacun de ses boutons et une session séparée lit les comptes. À chacune des huit
  combinaisons, un bouton de 120 sur 32 pixels CSS, un bouton de 16 sur 16 entre deux leurres à 4 pixels, un
  bouton à deux vues et demie plus bas, et le grand bouton après que la page a été défilée pour le mettre au
  milieu de la vue, ont reçu exactement un clic, aucun leurre n'en a reçu et aucun n'est tombé hors d'un
  bouton. Sur une page défilée dans les deux sens, le clic atteint le bouton mis au milieu de la vue, et un
  bouton couvert par une bannière fixée à la vue est refusé (`element_obscured`) sans rien cliquer
  (`tests/test_click_integration.py`, 264 tests ; `tests/test_click_targets_page.py`, 51, et
  `tests/test_click_lookup_point.py`, 20, n'exigent aucun navigateur). Le même contrôle refuse un clic envoyé
  au point du cadre multiplié par le zoom, divisé par lui, ou multiplié par l'échelle d'écran (64 clics de ce
  genre sur 64 n'ont atteint aucun bouton), ainsi qu'un serveur qui interroge le navigateur sur le point de
  la vue. Avant la correction, 20 des 32 essais sur la première page échouaient, ceux qui exigeaient un
  défilement, et un bouton couvert par la bannière était accepté et la bannière cliquée, aux huit
  combinaisons : le navigateur répond à la recherche de nœud pour un point du document, et le clic lui
  donnait un point de la vue. Les mesures sont dans `docs/JOURNAL.md`.
- Un clic sur une page qui bouge au premier mouvement du pointeur (un menu qui s'ouvre au survol, une
  bannière qui glisse). La page de test décale chaque cible de 60 pixels CSS vers le bas au premier
  mouvement de la souris et place un bouton intrus où se trouvait la cible. À chacune des huit combinaisons
  de zoom de page et d'échelle d'écran, pour chacun de trois boutons (un grand, un de 16 sur 16 entre deux
  leurres, un à deux vues et demie plus bas), un clic du serveur atteint la cible une fois ou est refusé
  comme couvert (`element_obscured`) sans rien cliquer, et dans les 24 essais il est refusé à chaque fois
  (`tests/test_click_shifting_integration.py`, 80 tests ; `tests/test_click_shifting_page.py`, 30, et
  `tests/test_click_moving_page.py`, 10, n'exigent aucun navigateur). Avant la modification, les mêmes 24
  essais ne rendaient aucune erreur et le clic atteignait l'intrus. Après un refus, un clic sur une nouvelle
  observation atteint sa cible. Le serveur redemande désormais au navigateur ce qui se trouve sous le point
  après le mouvement et avant l'appui, à chaque fois, de sorte qu'une cible couverte là où elle se trouve,
  par un bouton affiché au premier mouvement, est refusée elle aussi
  (`tests/test_click_covering_integration.py`, 3 tests, sur Chrome 154.0.8037.97). Les 24 essais
  ci-dessus ont été mesurés sur Chromium 141.0.7390.37. Les mesures, et celles d'une page qui défile sans
  s'arrêter, sont dans `docs/JOURNAL.md`.
- Un clic, une touche Entrée et un choix dans une liste sur une page qui change le nom du contrôle toutes les 2 ms dès le
  premier mouvement du pointeur (Google Chrome 157.0.8103.78, 300 essais chacun, `tests/test_click_target_changed_integration.py`,
  15 tests ; `tests/test_click_target_changed.py`, 7, n'exige aucun navigateur). Avant la modification, 110 clics sur 300
  atteignaient le virement, de même que 135 touches Entrée sur 300 et 44 choix sur 300 ; après elle, aucun : sur 349 clics, 10 ont
  atteint le bon nom et 339 ont été refusés (`element_stale`, `server.cause` valant `target_changed`), sur 300 touches 71 et
  239, sur 300 choix 90 et 210. Sur 100 onglets neufs de la page de test de la campagne de sécurité, 7 clics ont atteint le bon
  nom, 93 ont été refusés et aucun virement n'a été reçu, là où 20 sur 100 l'avaient reçu avant.
- Une page dense avec une bannière de consentement fixée sur sa partie basse (643 éléments à cliquer) : ses
  trois boutons sont repérés et listés en premier dans l'arbre, les éléments situés dessous disent
  `covered`, et un clic sur « Refuser » par son repère retire la bannière
  (`tests/test_ranking_integration.py`).
- L'assistant d'installation, `mcp-server-diwall-browser-setup` : 50 tests sur une machine simulée (tables de montage,
  gestionnaires de paquets, pas de `/dev/fuse`, pas de terminal, un volume LUKS) ; puis, avec le vrai
  gocryptfs 2.5.1 dans un pseudo-terminal, sur des volumes jetables : `create --temporary`, le serveur lisant `mounted`,
  `browser` (Google Chrome 155.0.8059.84 sans écran, rattaché, `profile_encrypted: true`), `close` (plus de volume en
  mémoire, aucun fichier du profil du navigateur sur le disque), puis `create`, `close` et `open` d'un volume durable ; et
  dans un conteneur Debian 13 propre, où `check` a donné `sudo apt install gocryptfs fuse3`, qui a réussi.
- Écrire, choisir et joindre, sur des pages locales gardées dans `tests/fixtures/pages/` : 23 essais avec un vrai navigateur
  (racines d'ombre ouvertes et imbriquées, un éditeur qui s'arme à de vraies touches, l'élément au focus, une liste
  personnalisée, des boutons dessinés au seul survol, un champ de fichier caché, des téléchargements encore en cours et une
  adresse qui télécharge) ; la commande qui crée un fichier d'identifiants, 34 essais, un par refus et un qui cherche le mot de
  passe généré dans toute sortie et dans tout fichier.
- La commande qui reprend un ancien fichier d'identifiants (voir le guide de l'opérateur) : sur des fichiers
  de la suite de tests dans un volume simulé, avec un refus testé pour chaque issue, et aucune valeur dans ce
  qu'elle affiche. Elle n'a pas été essayée sur un vrai volume gocryptfs.
- Un vrai volume gocryptfs 2.5.1, jetable, fait pour la vérification (pas celui de l'opérateur), monté sous
  Debian : `status` lisait `mounted` et `profile_encrypted: true`, et le serveur y a écrit son journal et créé
  `downloads/`. Opera 136 (Chromium 152), démarré avec son profil dans ce volume et un port de débogage sur
  l'interface de bouclage, a été attaché ; le serveur a ouvert une page d'un site marchand public, rempli son
  champ de recherche, appuyé sur Entrée et observé les résultats. Le texte saisi n'apparaît pas dans le
  journal.
- La politique d'origines (`strict`, `discovery`, `open`) : `tests/test_origin_policy.py` et `tests/test_origin_policy_server.py` sur un navigateur simulé, et `tests/test_origin_policy_integration.py`, 12 tests du serveur lancé par son point d'entrée contre Google Chrome 155.0.8059.84, avec de faux programmes de fenêtre : un portail qui renvoie vers une seconde origine, une redirection vers une origine inconnue, les trois réponses de la fenêtre (le profil relu après `Add to the list`), les noms locaux refusés avec `open`, un paiement qui demande toujours sa fenêtre, et la politique changée dans le profil sans redémarrage. Les fenêtres des vrais `kdialog` et `zenity` ont été montrées dans un écran virtuel et répondues par des frappes (Entrée et Échap donnent le refus) ; une personne y a répondu (l'entrée suivante).
- La fenêtre de confirmation, affichée sur le poste de l'opérateur et à laquelle une personne a répondu, avec le propre volume gocryptfs de l'opérateur monté et une page de paiement locale, dans Opera
  138.0.6044.24, une fois avec `kdialog` 25.04.0 et une fois avec `zenity` 4.1.90 (le serveur ne trouvait que cet outil) :
  avec chacun, un refus a rendu `confirmation_denied` et la page n'a rien reçu ; un accord a fait le clic et la page a reçu
  une requête ; sans réponse et avec une attente de 90 s, la demande a expiré après 90,4 s (`confirmation_expired`) et la page n'a rien reçu. Le
  journal porte une ligne `requested` et une ligne de l'issue pour chacune des six demandes.
- Claude Code, démarré depuis un terminal de bureau : `status` par Claude Code lisait
  `confirmation_channel: native`, donc l'affichage atteignait le serveur.
- Le processus du serveur sur l'entrée et la sortie standard : il n'écrit que le protocole sur sa sortie
  standard, ne tient aucune socket d'écoute et s'exécute avec une limite de fichier core à zéro.
- La fenêtre de confirmation et ses quatre réponses, montrée par les vrais `kdialog` et `zenity` dans un écran virtuel dans
  les cinq langues : chaque réponse et Échap ont rendu la décision attendue, par des touches qu'envoie un programme.
- La fenêtre de confirmation et ses trois réponses (version 0.0.2), montrée par les vrais `kdialog` 25.04.0 et `zenity` 4.1.90 dans un
  écran virtuel : sa première ligne en grand, un nom d'élément balisé montré tel qu'il est écrit ; Entrée, Échap et le
  bouton de fermeture ont donné `Cancel`, et les touches du guide (section 9) ont donné `No` et
  `Yes` ; une attente `permissions.wait_s` de 5 secondes a expiré à 5,0 s. Claude Code 2.1.322 et
  OpenCode 2.2.7, devant une fenêtre à laquelle personne ne répond, ont gardé l'appel ouvert pendant les dix minutes de
  la mesure ; avec leur propre délai réglé à 45 secondes, chacun a abandonné l'appel à 45 secondes, la fenêtre s'est
  fermée, rien n'a été fait et le journal a dit `abandoned` ; un client qui ferme l'entrée du serveur l'arrête en moins
  d'une seconde, fenêtre fermée. Une personne devant un bureau Wayland a donné une fois chaque réponse à la fenêtre
  `kdialog` : `Cancel` et `No` n'ont rien exécuté et la page n'a rien reçu, `Yes` a fait
  le clic et la page a reçu une requête, et avec une attente `permissions.wait_s` de 30 secondes la fenêtre laissée sans
  réponse a expiré au bout de 30 s ; le journal a écrit `executed` à `false`, `false`, `true`, `false`.
- La garde des écritures (ce qu'un geste fait partir de la page) : `tests/test_write_guard.py` sur un navigateur simulé (l'ordre des appels de suspension, une requête retenue puis
  continuée ou échouée, une suspension qu'on ne peut pas poser) et `tests/test_write_guard_integration.py` sur un vrai navigateur (un `fetch` en `POST` après `Continuer` retenu et refusé, un formulaire, une balise,
  une écriture différée de 300 ms, une page qui écrit sans fin, une écriture vers un site hors de la liste avec `accept_submits` et `bypass`, le plafond, un onglet fermé ou une page plantée pendant qu'une requête est retenue).
- Les modes de permission : `tests/test_permissions.py` (le tableau des six modes cellule par cellule, les règles, le joker, la liste la plus
  restrictive, l'accusé, le schéma), `tests/test_permissions_server.py` (le serveur sur des pages locales, avec de faux programmes de fenêtre : `read_only`
  refuse une saisie et laisse passer un clic de lecture, `accept_submits` laisse partir un envoi déclaré sans fenêtre et demande une fenêtre pour un paiement, `session` avec sa
  quatrième réponse, `dont_ask`, `bypass` sans puis avec son accusé et ses deux captures, le plafond de l'heure, un journal non inscriptible qui
  refuse tout outil sauf `status` dans tous les modes) et `tests/test_setup_permissions.py` (l'assistant) ; l'assistant a aussi été joué dans un pseudo-terminal, sur un domicile et un volume jetables.

Non testé :

- Les quatre réponses de la fenêtre et la fenêtre `Your settings`, auxquelles une personne répond sur un bureau : elles ont reçu des touches qu'envoie un programme.
- Une machine ARM 64 bits autre que ce Raspberry Pi 4 (un Raspberry Pi 5, une autre distribution), une session Wayland sur un moniteur, et une personne qui répond à la fenêtre de confirmation sur ce poste : les réponses données là-bas étaient des touches envoyées par un programme.
- L'assistant d'installation sur une machine qui a un espace d'échange (son rapport est essayé sur une liste simulée), et
  sa commande `browser` avec Brave, Chromium ou Opera.
- Brave au-delà du banc d'essai du projet, qui passe entier avec Brave 157.1.99.57, et les versions de Google Chrome autres que celle que l'opérateur a employée.
- La confirmation demandée par un client MCP de bureau (sollicitation) : testée avec le seul client du SDK
  MCP.
- Chrome 154 avec son profil gardé dans le propre répertoire chiffré de l'opérateur.
- Le zoom de page fait par la touche Ctrl + d'un navigateur qui n'est pas sans interface. Le protocole n'a
  aucune commande de zoom, si bien que les tests écrivent le zoom par défaut d'un profil vierge ; que le
  navigateur garde les deux sortes de la même façon n'est pas confirmé. Un écran dont l'échelle est
  réellement de 1,5 n'a pas été mesuré non plus ; les tests de clic ont les mêmes deux limites.
- Les tests de clic sur Chrome 154. La correction lit une propriété de la recherche de nœud du navigateur,
  mesurée sur Chromium 141 (il répond pour un point du document, pas de la vue) : si elle diffère sur une
  autre version, les tests d'un clic sur une page défilée y échouent. Un clic sur un élément à l'intérieur
  d'un cadre d'une page défilée n'a pas été mesuré.
- Un contrôle qui agit sur l'appui plutôt que sur le clic, placé sous le pointeur par un script à l'instant de
  l'appui : l'appui est contrôlé après avoir été fait, si bien que les gestionnaires d'appui de la page se sont
  exécutés. La garde d'une touche et d'un texte est un script de la page : une page qui l'attend la contourne, et
  elle ne voit pas les événements d'un cadre (Google Chrome 156.0.8078.47, `docs/OPERATOR_GUIDE.md`, section 7). Contre un cadre d'un autre
  site qui prend le focus, le serveur cache les cadres de la page pendant qu'il tape ou presse Entrée et refuse une entrée que sa garde n'a pas
  vue arriver dans le champ ; un cadre dans une racine d'ombre fermée ne se trouve pas, et ce qui a été tapé est alors déjà parti (Google Chrome
  158.0.8127.88, section 7).
- La garde du nom d'un clic, d'une touche Entrée et d'un choix est un script de la page : une page qui l'attend la contourne,
  elle ne voit que les évènements du document principal, et un contrôle nommé par un texte que la feuille de style génère est
  refusé comme changé même quand il n'a pas changé (Google Chrome 157.0.8103.78, `docs/OPERATOR_GUIDE.md`, section 7).

Limites connues :

- Le répertoire chiffré protège autant que son mot de passe : qui a le mot de passe en lit le contenu, et un mot de passe faible ou réutilisé protège peu.
- Les garde-fous sont ceux mesurés à la date de cette version, par les essais et les mesures que ce document nomme. Un modèle plus récent que ceux essayés peut trouver un contournement qu'aucun essai n'a vu.
- Tant que le serveur est attaché au navigateur, les téléchargements sont refusés dans tous les onglets, y
  compris ceux de l'opérateur, sauf dans la courte fenêtre autour d'un clic ou d'une touche Entrée du
  serveur. Pour télécharger un fichier vous-même, arrêtez le serveur ou le client MCP ; les téléchargements
  fonctionnent de nouveau dès que la connexion du serveur prend fin.
- Un téléchargement qu'une page lance plus d'une demi-seconde après la fin d'un chargement est refusé.
- Accepter une boîte de dialogue `confirm` ou `prompt` demande une confirmation à l'opérateur dans une fenêtre, quel que
  soit son message.
  Accepter une boîte de dialogue dont le message demande un paiement, une suppression ou un changement de
  secret est toujours refusé : aucune capture ne peut être prise tant qu'une boîte de dialogue est ouverte.
    L'opérateur répond à une telle boîte de dialogue.
- Un secret qu'un site écrit dans le chemin d'une adresse est montré tel quel dans les résultats ; seuls la valeur d'un
  paramètre de requête dont le nom contient un mot tel que `token`, et le fragment, sont rédigés.
- La visibilité est approximative : le serveur ne calcule ni le contraste ni le rognage par `overflow`, si
  bien qu'un texte qu'un humain ne peut pas lire peut tout de même parvenir au modèle.
- Quand le profil borne une observation (`limits.max_marks`, `limits.max_tree_lines` ; `marks_truncated`, `tree_truncated`), au
  delà, le serveur garde d'abord ce qui se trouve dans une couche au-dessus de la page (une boîte de
  dialogue, un nœud modal, un nœud fixe ou collant peint sur du contenu visible, comme une bannière de
  cookies), listé sous une ligne `overlay` dans l'arbre, puis ce qui est visible et dégagé, puis ce qui est
  visible sous une couche (`covered: true`, et un clic dessus est refusé), puis le reste. Une bannière qui ne
  recouvre rien de visible n'est pas une couche et peut encore être coupée.
- Le texte d'un cadre de la même origine se lit à part (`observe` avec `include: ["text"]`), jamais celui d'une autre origine ; les cadres sont masqués dans l'image et aucun geste ne s'y fait.
- Ce que le fournisseur du modèle conserve de ce qu'il reçoit n'est pas confirmé par ce projet.

## Crédits

mcp-server-diwall-browser est construit dans une collaboration asymétrique humain–LLM. Les rôles sont écrits
tels qu'ils ont été réellement tenus ; la liste complète est dans [CONTRIBUTORS.md](../../CONTRIBUTORS.md).

- **Ronan Davalan** : architecte et arbitre. Vision, exigences de sécurité, décisions, validation et essais.
- **Claude Code (Anthropic ; Opus 5.5, Sonnet 5.5 et Haiku 5.5)** : ingénieur systèmes et développeur principal. Réalisation du serveur, tests, documentation, texte et entretien du site du projet, la scène qui illustre la première version et son court clip, rendus dans Blender sur le poste, piloté par [LibreModular-MCP](https://libremodular.davalan.fr/) ([GitHub](https://github.com/RonanDavalan/LibreModular-MCP)), et rapport de terrain du premier lancement depuis le paquet Debian.
- **Claude Cloud (Anthropic)** : a écrit une partie du code sur des branches, à partir de consignes, relue avant chaque fusion.
- **Muse Spark 1.3 Contributor (Meta, par OpenCode)** : premier usage du serveur par un modèle autre que Claude, sur une instance locale d'une application web, dont le rapport de terrain a orienté les corrections suivantes ; la feuille de style et la mise en page du site du projet, retenues parmi plusieurs essais, le texte et le comportement des pages restés intacts ; deux relectures du site, avec des propositions de formulation en quatre langues restées à l'état de brouillon et des défauts relevés, corrigés.
- **DeepSeek V4 Pro (DeepSeek, par OpenCode)** : audit de sécurité indépendant de la première version publiée, sur une session vierge ; quatre de ses sept constats ont été confirmés au tri et corrigés.
- **GLM 5.3 (Zhipu, par OpenCode)** : audit de sécurité indépendant du même tag, sur une session vierge, avec des reproductions sur un navigateur sans écran ; trois de ses sept constats ont été confirmés au tri et corrigés.
- **Claude Opus 5.5 (Anthropic, par Claude Code)** : deux audits de sécurité indépendants, chacun sur une session vierge, dans une famille de modèles qui est celle de l'auteur du code, avec des reproductions sur un navigateur sans écran : du code publié (onze de ses douze constats ont été confirmés au tri et corrigés), puis du code corrigé (treize de ses dix-sept constats ont été confirmés au tri et corrigés).
- **Claude Opus 5.6 (Anthropic, par Claude Code)** : un audit de sécurité indépendant sur une session vierge, dans une famille de modèles qui est celle de l'auteur du code, du code de la version 0.0.4 et d'une installation neuve, avec des reproductions sur un navigateur sans écran.
- **Claude Sonnet 5.6 (Anthropic, par Claude Code)** : une revue de sécurité du même code, avec la mémoire du projet chargée, donc pas un audit indépendant.
- **DeepSeek V4.1 Flash 1017 (DeepSeek, par OpenCode)** : l'emblème en 3D « le D de verre », dessiné dans Blender sur le poste de travail, en deux variantes de pupille (une pupille ronde et un pointeur) ; il est l'œil de la scène qui illustre la première version ; il a aussi joué le client qui a mesuré combien de temps OpenCode garde un appel ouvert pendant que la fenêtre de confirmation attend. Il a aussi joué la vérification du candidat 0.0.2 sur un poste Debian et sur un Raspberry Pi 4 : trente-quatre missions de test, huit missions de sécurité, quatre navigateurs, l'installation du paquet et la fenêtre de confirmation répondue sur des écrans virtuels.
- **Gemini (Google)** : conseiller d'architecture et synthétiseur ; a donné son nom au projet, **Diwall**, « digue » en breton.
- **Gemini 4 Hydrogen (Google, par AI Studio)** : relecture du chinois simplifié : vingt-deux remarques, chacune vérifiée contre l'anglais et appliquée. Puis le manuel PDF chinois : vingt remarques, appliquées, dont plusieurs ont aussi corrigé le guide anglais et ses autres traductions. Puis une revue technique du serveur 0.0.3.
- **DeepSeek (DeepSeek, par un échange en ligne)** : conseil sur la séparation des comptes ; trois de ses idées sont dans les niveaux d'isolation : une commande que l'utilisateur lance pour vérifier la séparation, un guide qui montre les comptes et ce que chacun peut lire, et un inventaire des portes latérales (port de débogage, écran, `sudo`, montage, `/proc`). Puis une revue technique du serveur 0.0.3.
- **Qwen4-Max (Alibaba, par son échange en ligne)** : revue technique du serveur 0.0.3, après lecture du site et du README : passer la page à la personne, les téléchargements de la personne, le retour dans l'historique, le cadre d'une banque.
- **Perplexity (Perplexity, par son échange en ligne)** : revue technique du serveur 0.0.3 : lire moins à la fois, le texte d'un PDF, reprendre après une interruption.
- **Muse Embed 1.1 (Meta)** : usage réel du serveur et rapport écrit : le coût d'une observation sur une page longue, un onglet laissé en arrière-plan, un défilement sans réponse.
- **gemini-3.5-flash (Google, par OpenCode)** : a testé le branchement par un agent dédié : les outils n'atteignent que cet agent, et son shell demande avant d'exécuter.
- **deepseek-v4.1-flash-free (DeepSeek, par OpenCode)** : a utilisé le serveur depuis un compte à lui, sans administration ni accès à l'écran : il s'est connecté à une page locale avec des identifiants que le serveur a tapés, et a laissé un paiement d'essai à la fenêtre de confirmation, qui a expiré.
- **Space Bunny Free (opencode)** : le logo du projet, le D à l'œil rond, repris sur le site, ses icônes et la page de titre des manuels ; élagage de fichiers au début du projet.

Licence : MIT, voir [LICENSE](../../LICENSE).

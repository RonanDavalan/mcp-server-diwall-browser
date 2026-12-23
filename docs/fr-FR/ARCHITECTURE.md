# Architecture

Pourquoi le serveur est construit comme il l'est. Comment l'installer et le lancer est dans
[OPERATOR_GUIDE.md](OPERATOR_GUIDE.md).

## Deux couches

```
modèle de langage, par son client MCP        lit, décide, explique à l'opérateur
        │  MCP sur l'entrée et la sortie standard : 17 outils
mcp-server-diwall-browser                    yeux et mains : observe, agit, refuse
        │  Chrome DevTools Protocol, 127.0.0.1 seulement
le navigateur de l'opérateur                 profil dédié, sessions authentifiées

à côté du serveur :  répertoire chiffré      identifiants en entrée ; journal, captures, téléchargements en sortie
                    fenêtre de confirmation  kdialog ou zenity, à laquelle l'opérateur répond
```

Le modèle apporte le jugement ; le serveur apporte ce que le modèle ne peut pas avoir seul : la même image et le même arbre
d'accessibilité que voit l'opérateur, des gestes dans la propre session de l'opérateur, et les refus qui ne dépendent pas
du jugement du modèle.

## Un pas

1. `open_tab` ou `navigate` charge une page dans un onglet que le serveur possède, une fois l'adresse admise par la politique d'origines.
2. `observe` lit la page : le serveur prend un instantané, numérote avec des repères les éléments sur lesquels il peut
   agir, dessine les repères et les masques sur l'image, et rend l'image, l'arbre, les éléments et un `snapshot_id`.
3. Le modèle nomme un repère de cet instantané dans `click`, `fill`, `select_option` ou `press_key`.
4. Le serveur compte l'action dans les plafonds, trouve le nœud du navigateur derrière le repère, vérifie que c'est le même
   nœud, toujours dans la page, au point qu'il touchera, et que la page est sur une origine que la politique d'origines admet. Le garde-fou décide
   si l'action est verrouillée (paiement, suppression, changement de secret). Une action verrouillée est d'abord consignée
   au journal et capturée, puis, quand le réglage des permissions de l'opérateur le demande, la fenêtre de confirmation interroge l'opérateur ; l'identité est vérifiée de nouveau, le
   geste est fait, le serveur attend le chargement qu'il a lancé, et capture de nouveau.
5. Le résultat sort par le point de sortie unique, qui l'expurge et sépare ce que le serveur affirme (`server`) de ce que la
   page contient (`page_content`). Il part en texte et en `structuredContent`, que le schéma de
   l'outil décrit. Le journal reçoit une ligne.

## Modules

| Module | Rôle |
|---|---|
| `__main__` | point d'entrée : durcissement, journalisation vers la sortie d'erreur à travers l'expurgation, le serveur sur les flux standard |
| `hardening` | fichiers core désactivés, umask 077 |
| `origin` | analyse, normalisation et comparaison des adresses et des origines ; le joker de sous-domaine, un type à part |
| `output` | le point de sortie unique : expurgation, enveloppe, `server` et `page_content` tenus séparés |
| `sensitive_field` | le prédicat qui dit qu'un champ est sensible |
| `confusables` | le pliage unique d'un texte de la page avant qu'on le compare à un mot : minuscules, sans accents, lettres d'un autre alphabet qui ressemblent à une lettre latine lues comme cette lettre |
| `mount` | si le répertoire chiffré est monté comme attendu, et chaque chemin à l'intérieur |
| `credentials` | lecture des fichiers d'identifiants, résolution de l'un d'eux pour une origine exacte, les origines vers lesquelles une valeur peut partir, et le schéma que le reste du code peut interroger |
| `credential_create` | une commande de l'opérateur, hors du serveur : écrit un fichier d'identifiants dont elle génère le mot de passe, sans le montrer nulle part |
| `credential_import` | une commande de l'opérateur, hors du serveur : convertit un ancien fichier d'identifiants, ou un répertoire de tels fichiers, vers le schéma, sans montrer aucune valeur |
| `setup` | un programme de l'opérateur, hors du serveur et importé par aucun de ses modules : lit la machine, crée ou ouvre le volume gocryptfs, écrit le profil de l'opérateur, règle ses modes de permission, ajoute un site à sa liste de sites autorisés (`allow`), lance le navigateur sur son profil, attend son port et ferme les deux ; le terminal va à gocryptfs, qui seul lit le mot de passe |
| `isolation` | une partie du programme de l'opérateur `setup`, hors du serveur : essaie depuis le compte du modèle, en lecture seule, les dix voies vers un secret et donne le niveau atteint |
| `normal` | une partie du programme de l'opérateur `setup`, hors du serveur : met le niveau normal en place depuis le poste de départ (compte `diwall-mcp`, son répertoire chiffré, accès à l'écran, pont, règle du port de débogage, navigateur), étape par étape, chacune lue sur l'état réel pour qu'une seconde exécution ne change rien, et le retire avec `--retirer` ; les commandes, les fichiers et l'état du poste lui sont donnés, chaque étape se teste donc sans toucher au système |
| `journal` | le journal d'audit, une ligne JSON par appel |
| `operator_profile` | lecture du profil de l'opérateur ; avec `confirm`, les seuls modules du serveur qui lisent l'environnement |
| `origin_policy` | l'unique endroit qui décide si une origine est lue, agie ou visitée : la liste, la politique `strict`, `discovery` ou `open`, la fenêtre d'une origine que la liste ne contient pas, ce qu'une séance a admis ou refusé |
| `profile_watch` | la trace d'un changement des listes d'origines, de la politique d'origines ou des permissions du profil : la comparaison, les origines vues en dernier, l'avis |
| `cdp` | le client DevTools, sa liste de méthodes autorisées et ses scripts constants |
| `browser` | contrôles d'attachement, onglets que le serveur possède, navigation, boîtes de dialogue |
| `browser_product` | la famille que le profil déclare face au produit trouvé (Opera par son agent utilisateur) et la marque que porte un dossier de profil |
| `focus` | où est le focus du clavier : rôle, repère et nom que le navigateur lit, pour `observe` |
| `perception` | instantané, repères, arbre, image, masques, ce qui est gardé sous les plafonds, attente d'un texte ou d'un élément |
| `observation_filter` | les paramètres facultatifs `region`, `contains` et `role` de `observe` : ils réduisent l'arbre et les éléments, en ne lisant que des lignes déjà expurgées |
| `page_sites` | les sites dont `save_page` lit la conversation tour par tour et les repères de chacun, mesurés sur la page réelle : des constantes du code, jamais un sélecteur du modèle |
| `page_markup` | le texte visible d'une page en blocs (paragraphes, titres, listes, tableaux, code), par tour ou pour la page entière, jamais une valeur de champ ni un texte caché, et ses deux rendus, `markdown` et `html` |
| `page_saver` | le parcours d'une page de haut en bas pour `save_page` : les lectures fusionnées, chaque tour gardé une fois dans l'ordre de la page, les plafonds, `complete` et sa raison, le fichier écrit |
| `reading` | tout le texte visible d'une page pour `observe` avec `include: ["text"]` : des blocs avec leurs sauts de ligne, jamais la valeur d'un champ, sous le plafond du profil ; le texte des cadres de la même origine |
| `bounds` | les bornes du profil que l'opérateur peut poser, lues là où chacune s'applique ; il n'importe rien du paquet |
| `gate` | les catégories verrouillées, leur détection, les plafonds |
| `confirm` | la confirmation : texte de la fenêtre, fenêtre native ou demande du client |
| `permissions` | ce que le serveur fait d'un geste qu'il détecte : les six modes, les règles par site, l'accusé d'un réglage, les accords de la séance et le plafond des gestes sans fenêtre |
| `actions` | clic, remplissage, choix d'une option, touches, défilement, boîtes de dialogue, par une seule chaîne de traitement |
| `tab_state` | le fichier des onglets que le serveur tient, pour que l'exécution suivante puisse fermer ceux qu'une exécution arrêtée a laissés ouverts |
| `evidence` | captures et téléchargements écrits dans le répertoire chiffré |
| `upload` | le dépôt de fichiers que `upload_file` peut envoyer : son répertoire, ses contrôles, sa liste |
| `version` | la version du paquet installé, lue à un seul endroit : `status` la dit, et le message d'un profil qui porte une clé que cette version ne connaît pas aussi |
| `write_guard` | retient les requêtes d'un onglet le temps d'un geste, pour que ce que le geste fait partir de la page soit décidé une fois : les écritures attendent, les lectures repartent ; et, tant qu'un identifiant est saisi dans un document, fait échouer toute écriture de ce document vers une origine que le fichier ne nomme pas ; il lit aussi le code de réponse de chaque écriture qu'il libère, et rien d'autre de cette réponse ; le document reçoit aussi une politique de contenu pour ses formulaires et ses WebSocket, et les travailleurs partagés du site sont confinés aux origines du fichier |
| `guide` | le texte que lit le modèle à l'ouverture de la session |
| `gestures` | ce qui tient d'un appel à l'autre : un geste par onglet, et les activations qui ne se refont pas avant une observation |
| `result_schema` | le schéma de sortie de chaque outil, court parce que des clients le montrent au modèle |
| `server` | la fabrique du serveur, ses dépendances, la session de navigateur, le journal de chaque appel |
| `tools/` | un fichier par outil, chacun par le point de sortie |
| `i18n/` | les phrases que l'opérateur lit, un fichier par langue, et le choix de la langue ; il ne lit rien et ne lance rien |

Chaque contrôle de sécurité n'existe que dans un seul module ; un second module qui en a besoin appelle le premier. Les
tests vérifient cela, et qu'aucun outil ne contourne le point de sortie.

## Garde-fous

- Boucle locale : le serveur ne s'attache que si chaque socket du port de débogage écoute sur la boucle locale (lu dans
  `/proc/net` à chaque attachement), si le profil déclaré n'est pas celui par défaut du navigateur, et si le navigateur
  annonce une adresse de débogage sur ce même port de la boucle locale.
- Origines autorisées et politique d'origines : avec `strict`, une adresse hors de la liste n'est pas ouverte, et une page hors de la liste n'est ni lue ni touchée par une action ; seule
  son origine est rendue. Avec `discovery`, l'opérateur répond à une fenêtre pour chaque origine nouvelle, et avec `open` toute origine
  publique est admise, les adresses et les noms locaux seulement avec `open_local`. Une installation neuve écrit `open` avec `open_local`, le mode `bypass` et aucun plafond ; un profil sans ces clés se conduit comme `strict` et `manual`. Une
  entrée est une origine ou un joker de sous-domaine (`https://*.example.invalid`), écrit par l'opérateur ; un joker élargit
  la lecture et l'action, jamais la saisie. Un identifiant n'est saisi que sur l'origine exacte que nomme son fichier, et un
  fichier qui liste un joker est refusé.
- Actions verrouillées : le paiement, la suppression irréversible et le changement de secret sont détectés à partir d'un
  vocabulaire écrit dans le code en cinq langues, dont le chinois, et à partir de champs de carte. Les heuristiques et l'`intent_category` du modèle ne
  peuvent qu'ajouter un verrou ; rien n'en retire, et le profil de l'opérateur ne peut pas les configurer.
- Confirmation : quand le réglage des permissions demande, une action attend la réponse de l'opérateur dans une fenêtre que le serveur ouvre.
- Saisie : le temps d'un texte, d'un mot de passe ou d'une touche Entrée, les cadres du document sont cachés par `display: none` puis montrés comme ils étaient, et une entrée qu'aucun écouteur du document n'a vue arriver dans son champ est refusée par `element_obscured`, jamais répondue `ok`.
- Une étape qui est à l'opérateur : `hand_over` demande dans une fenêtre du serveur, n'amène l'onglet devant que sur le clic de l'opérateur, et le registre des onglets refuse cet onglet, et les fenêtres qu'il ouvre, à tous les outils jusqu'à la réponse de l'opérateur ; la réponse dit comment cela s'est fini et jamais ce qui a été tapé.
- Fichiers : `upload_file` n'envoie un fichier que depuis un dépôt que l'opérateur remplit dans le répertoire chiffré, un fichier par appel, après la fenêtre que le réglage des permissions demande, qui nomme le fichier et le site ; le modèle ne lit jamais le fichier et ne reçoit jamais son chemin.
- Échec fermé : une table des montages illisible, un masque qui ne peut pas être dessiné ou un journal qui ne peut pas être
  écrit aboutit à un refus, jamais à un contrôle plus faible.
- Entre les appels, ce qui compte quand un client exécute du code sur les outils : un seul geste à la fois dans un onglet, une seule fenêtre ouverte à la fois, un appel que le client abandonne ne fait plus rien, et un clic ou une touche qui a pu envoyer quelque chose ne se refait pas avant que l'onglet soit observé.

## Pourquoi un client DevTools écrit à la main, avec une liste de méthodes autorisées

Avec une bibliothèque d'automatisation générale, ce que le serveur peut envoyer au navigateur est ce que la bibliothèque
peut envoyer. Avec son propre client, c'est une liste de 43 méthodes dans un seul module, et un test la compare à chaque nom
de méthode du code. Les scripts ne sont envoyés qu'à partir d'une table de textes constants, et ils tournent dans un monde à eux que la page ne peut pas atteindre (un monde
isolé : une page qui redéfinit `matches` ou `contains` ne change rien pour eux) ; les arguments d'un outil
voyagent dans le champ `arguments` du protocole et ne sont jamais formatés dans un script.

## Pourquoi un repère est le nœud du navigateur, pas un rang

Un repère est lié au nœud du navigateur pour cet élément dans cet instantané. Un rang (« le troisième bouton ») bouge quand
la page insère un bandeau ou une ligne, et le même numéro désigne alors un autre élément, peut-être un bouton de paiement.
Lié au nœud, un élément déplacé ou remplacé est refusé (`element_stale`) et le modèle observe de nouveau.

## Pourquoi le serveur dessine les masques et les repères sur l'image

Dessiné dans la page, un calque peut être déplacé, caché ou lu par les propres scripts de la page. Dessiné sur les pixels
capturés, un masque couvre ce que le serveur a mesuré, et une valeur dessous ne peut pas être retrouvée depuis l'image ; si
un masque ne peut pas être dessiné, aucune image n'est publiée. Les repères correspondent aux boîtes de l'instantané auquel
le serveur confronte l'action quand le modèle agit. Chaque boîte est en pixels CSS : les pixels de l'appareil de
l'instantané sont divisés par le rapport des deux zones d'affichage du navigateur, si bien qu'un masque se place sur son
champ à toute échelle d'écran ; sans un tel rapport la page est refusée, non lue à l'échelle 1.

## Pourquoi une couche au-dessus de la page est gardée en premier

Quand `limits.max_marks` ou `limits.max_tree_lines` est réglé, une observation n'en tient pas plus. Une bannière de consentement fixée sur la vue vient tard
dans le document : dans l'ordre du document, elle était coupée, et les éléments dessous étaient proposés comme si un clic
pouvait les atteindre. Sous les plafonds, le serveur garde, dans l'ordre : ce qui appartient à une couche au-dessus de la
page (une boîte de dialogue, un nœud modal, un nœud fixe ou collant qui se peint sur du contenu en vue) ; ce qui est en vue
et dégagé ; ce qui est en vue sous une couche (`covered`) ; le reste. Les lignes d'arbre de la couche viennent en premier
sous une ligne de couche. Les couches se reconnaissent à partir du seul instantané, par l'ordre de peinture et les
événements du pointeur, sans appel par élément ; un conteneur fixe autour de toute la page n'en est pas une.

## Pourquoi la confirmation est une fenêtre native

Le client MCP agit pour le modèle et peut répondre seul à une demande. Une fenêtre `kdialog` ou `zenity`, lancée par le
serveur sans shell, montre l'état lu dans le navigateur à cet instant et reçoit la réponse d'une personne. Sa première ligne
dit ce qui est validé ; sa réponse par défaut, donnée par Entrée, Échap et une fenêtre fermée, est `Do not allow`, qui ne fait rien ; elle attend la réponse sauf si le profil de l'opérateur fixe un délai, et un appel que le client
abandonne la ferme. La demande propre au client
(élicitation) n'est employée que quand l'opérateur déclare que le client n'y répond jamais seul.

## Décisions écartées, et ce qui les rouvrirait

- Un outil du serveur qui exécute un code écrit par le modèle (le Code Mode dans le serveur) : un seul appel couvrirait des gestes que la porte juge un par un, à côté de sessions authentifiées. La rouvrirait : rien ; le client peut exécuter le code, et le serveur juge chaque appel.
- Playwright ou une bibliothèque semblable : la liste de ce que le serveur envoie serait celle de la bibliothèque. Ce qui la
  rouvrirait : un navigateur dont le protocole de débogage n'est plus parlé par le client écrit à la main.
- Un outil qui exécute un script : il contournerait les repères, les contrôles d'identité, le garde-fou et les masques, et
  lirait tout ce qu'une page contient. Ce qui le rouvrirait : une tâche de l'opérateur que les outils ne peuvent pas faire,
  et alors sous la forme d'un nouveau script constant dans le client, non d'un script choisi par le modèle.
- Lire un cadre d'une autre origine : c'est un autre site, souvent de paiement ou de publicité, et un champ de carte qui s'y trouve doit rester hors de vue ; le lire enverrait au modèle une page hors des origines autorisées, et l'image ne saurait pas y placer ses masques. Sa zone reste masquée et son contenu non lu, quelles que soient les origines autorisées. Lire le texte d'un cadre de la même origine est fait, à part et sans repères : sur Chrome 157.0.8103.78, l'instantané du navigateur contient le document d'un cadre du même site (même sur un autre port) et ne contient pas celui d'un cadre d'un autre site, dont le contenu est un autre processus. Agir à l'intérieur d'un cadre (repères, clics, saisies, masques placés avec le décalage du cadre) n'est pas fait. Ce qui le rouvrirait : un site des origines autorisées dont l'action nécessaire vit dans un cadre de la même origine.
- Un transport par le réseau : un port en écoute peut être atteint par n'importe quel processus local ; les flux standard
  lient le serveur au client qui l'a lancé. Ce qui le rouvrirait : un client MCP dont l'opérateur a besoin et qui n'atteint
  les serveurs que par le réseau.
- Relever les plafonds : ils bornent ce que reçoit le modèle. Ce qui le rouvrirait : une page dont la seule couche est
  coupée par le classement actuel.
- L'ancien format d'identifiants lu par le serveur : son schéma est strict pour qu'un fichier ne soit jamais lu comme ce
  qu'il n'est pas. Ce qui le rouvrirait : un format que l'opérateur ne peut pas convertir une fois.
- Un outil qui convertit des identifiants : le modèle recevrait le chemin d'un fichier de secrets, et ses réponses vont à
  son fournisseur ; la commande s'exécute dans le shell de l'opérateur. Ce qui le rouvrirait : un opérateur sans shell, et
  un moyen de garder les valeurs hors de la session du modèle à cet endroit.
- Un second chemin de résolution, pour l'ancien format : deux règles qui lient un identifiant à une origine sont deux
  endroits à corriger. Ce qui le rouvrirait : rien ; `resolve` reste le seul lecteur du schéma unique.
- Un contexte de navigateur propre au serveur, pour que le refus des téléchargements reste dans les onglets du serveur : ses
  onglets ne partageraient pas la session authentifiée de l'opérateur, qui est la raison d'être du projet. Tant que le
  serveur est attaché, les téléchargements de l'opérateur sont donc refusés eux aussi. Ce qui le rouvrirait : un navigateur
  qui accepte le réglage de téléchargement pour un seul onglet, ce qui n'est pas confirmé.

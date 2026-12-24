"""Le seul module qui parle au navigateur, par le protocole DevTools.

Pourquoi ce module existe :
    La connexion de débogage donne le plein contrôle du navigateur de l'opérateur, tous les onglets
    compris. Chaque appel que fait le projet passe par une seule méthode qui le contrôle contre une
    liste fixée dans le code avant qu'un octet soit envoyé, ne journalise jamais les paramètres (un
    texte saisi peut être un secret), et n'exécute des scripts de page que depuis une table fixe, pour
    qu'aucun texte venu du modèle ou d'une page ne devienne jamais du code.
"""

from __future__ import annotations

import asyncio
import contextvars
import inspect
import itertools
import json
import logging
from collections.abc import Awaitable, Callable, Generator, Mapping, Sequence
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Literal

from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import ConnectionClosed, WebSocketException

from . import bounds, i18n
from .origin import OriginError, is_blank, origin_of_url
from .output import CURRENT_CALL, ToolError, refuse_if_abandoned

DEFAULT_TIMEOUT_S = 30.0
OPEN_TIMEOUT_S = 10.0

# Toute méthode que le serveur peut envoyer. Une méthode absente ici ne peut pas être appelée, quel que
# soit l'appelant ; en ajouter une est un changement relu de ce fichier.
ALLOWED_METHODS = frozenset(
    {
        # Rattachement et possession des onglets (browser.py).
        "Browser.getVersion",
        "Target.setDiscoverTargets",
        "Target.createTarget",
        "Target.attachToTarget",
        "Target.closeTarget",
        "Page.enable",
        # Devant, à la demande de la personne (``hand_over``) : le clavier suit la fenêtre, aucun autre emploi.
        "Page.bringToFront",
        # Le monde isolé où tournent tous les scripts constants : ses prototypes natifs sont à lui, la page ne peut pas les redéfinir.
        "Page.createIsolatedWorld",
        # Sans elle, le navigateur n'envoie jamais Inspector.targetCrashed, et un onglet planté resterait
        # listé comme utilisable.
        "Inspector.enable",
        "Page.navigate",
        "Page.getFrameTree",
        "Page.handleJavaScriptDialog",
        # Perception : les lectures dont les tests du navigateur figent les résultats.
        "Accessibility.getFullAXTree",
        "DOMSnapshot.captureSnapshot",
        "Page.getLayoutMetrics",
        "Page.captureScreenshot",
        "DOM.getNodeForLocation",
        "DOM.describeNode",
        # Saisie dans un champ.
        "DOM.focus",
        "Input.insertText",
        "Input.dispatchKeyEvent",
        # Actions : identité d'un élément, où il se trouve, le geste lui-même, et où vont les téléchargements.
        "Accessibility.getPartialAXTree",
        # L'objet de page d'un nœud : ce sur quoi s'exécute un script constant de la table.
        "DOM.resolveNode",
        "DOM.getContentQuads",
        "DOM.scrollIntoViewIfNeeded",
        "Input.dispatchMouseEvent",
        "Browser.setDownloadBehavior",
        # Un téléchargement qui dépasse le plafond du profil est coupé par le navigateur.
        "Browser.cancelDownload",
        # Téléversement : le fichier du dépôt posé sur un champ de fichier (``upload_file``), et l'interception du
        # sélecteur de fichiers que le geste ouvre, posée juste avant le geste et retirée juste après.
        "DOM.setFileInputFiles",
        "Page.setInterceptFileChooserDialog",
        # La garde des envois : les requêtes de l'onglet possédé sont suspendues le temps d'un geste (posées juste avant,
        # levées juste après la décision) ; une requête qui n'écrit pas repart aussitôt, une écriture repart ou échoue.
        "Fetch.enable",
        "Fetch.disable",
        # Posée avec la suspension et levée avec elle : sans elle, le navigateur ne retient pas l'envoi d'un formulaire d'un
        # onglet passé à l'arrière-plan par une fenêtre que sa page a ouverte.
        "Emulation.setFocusEmulationEnabled",
        "Fetch.continueRequest",
        # Dit, dans un onglet possédé, quels WebSocket sont ouverts et qu'une trame en est partie, ce que la suspension ne voit pas.
        # Ni le contenu d'une trame, ni les en-têtes d'une requête ne sont lus.
        "Network.enable",
        # Tant qu'un document porte un identifiant : les travailleurs partagés de son site n'atteignent que les origines du fichier.
        "Network.setBlockedURLs",
        "Target.detachFromTarget",
        # Dit si une fenêtre neuve s'est ouverte sur un formulaire envoyé, dont la requête est partie avant que la fenêtre soit connue.
        "Page.getNavigationHistory",
        "Fetch.failRequest",
        # Les cadres d'un autre site, d'un autre processus et d'une autre session : rattachés pendant la suspension, arrêtés à
        # leur démarrage le temps d'y poser la suspension, puis relâchés ; sans cela leurs envois partiraient sans décision.
        "Target.setAutoAttach",
        "Runtime.runIfWaitingForDebugger",
        # Scripts de page : seulement par call_internal, depuis INTERNAL_SCRIPTS.
        "Runtime.evaluate",
        "Runtime.callFunctionOn",
    }
)

ScriptKind = Literal["evaluate", "call_function_on"]

# Le formulaire d'un contrôle, trouvé par la propriété du navigateur (``form="id"`` compris), et ses boutons d'envoi ; ``elements``
# ne liste pas les boutons à image.
_FORM_HELPERS = (
    "const kinds = [HTMLFormElement, HTMLButtonElement, HTMLInputElement, HTMLSelectElement, HTMLTextAreaElement]; "
    "const get = (o, key) => { const kind = kinds.find(k => o instanceof k); "
    "const found = kind && Object.getOwnPropertyDescriptor(kind.prototype, key); return found ? found.get.call(o) : null; }; "
    "const control = e => (e.nodeType === 1 ? e : e.parentElement).closest('button, input, select, textarea') || e; "
    "const formOf = e => get(e, 'form') || (e.nodeType === 1 ? e : e.parentElement).closest('form'); "
    "const submitters = form => [...Array.from(get(form, 'elements')), "
    "...Array.from(form.getRootNode().querySelectorAll('input[type=image i]')).filter(e => formOf(e) === form)]"
    ".filter(e => e instanceof HTMLButtonElement || e instanceof HTMLInputElement).filter(e => e.type === 'submit' || e.type === 'image')"
    ".sort((a, b) => (a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING ? -1 : 1)); "
)

# Méthode qui exécute un script, sorte de script qu'elle prend, paramètre qui porte le texte du script,
# et chaque paramètre que call_internal peut poser.
_SCRIPT_METHODS: dict[str, tuple[str, str, frozenset[str]]] = {
    "Runtime.evaluate": ("evaluate", "expression", frozenset({"expression", "returnByValue", "contextId"})),
    "Runtime.callFunctionOn": (
        "call_function_on",
        "functionDeclaration",
        frozenset({"functionDeclaration", "objectId", "arguments", "returnByValue"}),
    ),
}

# Méthodes qui chargent une adresse : une adresse javascript: est aussi un script.
_ADDRESS_METHODS = frozenset({"Page.navigate", "Target.createTarget"})

# Ce qui agit sur la page ou sur le navigateur : rien de cela ne part pour un appel que le client a abandonné.
ACTING_METHODS = frozenset(
    {
        "Input.dispatchMouseEvent",
        "Input.dispatchKeyEvent",
        "Input.insertText",
        "Page.navigate",
        "Page.handleJavaScriptDialog",
        "DOM.setFileInputFiles",
        "Target.createTarget",
    }
)


_log = logging.getLogger(__name__)

# La bibliothèque websockets journalise chaque trame, paramètres compris, au niveau DEBUG. Elle écrit
# sur ce journal, tenu au-dessus de DEBUG quel que soit le niveau de la racine.
_frame_log = logging.getLogger(__name__ + ".frames")
_frame_log.setLevel(logging.WARNING)


@dataclass(frozen=True)
class InternalScript:
    """Un script de page écrit dans cette base de code ; jamais construit à partir de données."""

    kind: ScriptKind
    text: str
    # Faux quand le résultat est un objet auquel l'appel suivant se réfère (un élément), vrai quand c'est une valeur simple.
    by_value: bool = True

    def __post_init__(self) -> None:
        if self.kind not in ("evaluate", "call_function_on"):
            raise ValueError("an internal script is evaluate or call_function_on")
        if not isinstance(self.text, str) or not self.text:
            raise ValueError("an internal script has a non-empty text")


# Ce que le nom accessible d'un contrôle peut être, lu dans la page : chaque source est nettoyée comme ``bounded_text`` (espaces
# réduites, caractères de contrôle et de format retirés, 200 caractères au plus), et le nom observé doit être l'une d'elles.
_NAME_HELPERS = (
    "const clean = (text) => { if (typeof text !== 'string') { return ''; } "
    "const kept = Array.from(text.replace(/\\s/g, ' ')).filter((c) => !/[\\p{Cc}\\p{Cf}]/u.test(c)); "
    "const collapsed = kept.join('').split(' ').filter(Boolean).join(' '); const chars = Array.from(collapsed); "
    "return chars.length > 200 ? chars.slice(0, 199).join('') + '\u2026' : collapsed; }; "
    "const unrendered = (el) => { if (el.hidden) { return true; } const style = getComputedStyle(el); "
    "return style.display === 'none' || style.visibility === 'hidden'; }; "
    # L'arbre composé, celui du nom que le navigateur calcule : la racine d'ombre d'un composant et ce que ses ``slot`` projettent.
    "const shown = (node) => node.shadowRoot ? node.shadowRoot.childNodes : "
    "node.tagName === 'SLOT' && node.assignedNodes().length ? node.assignedNodes() : node.childNodes; "
    # Un caractère d'icône posé par le style (zone à usage privé) entre dans le nom que le navigateur calcule ; des mots posés par
    # le style n'y sont jamais lus : un nom qu'une feuille de style seule écrit reste refusé.
    "const glyph = (el, which) => { const found = /^\"(.*)\"$/s.exec(getComputedStyle(el, which).content); "
    "return found && /^[\\p{Co}\\s]+$/u.test(found[1]) ? found[1] : ''; }; "
    # Un pictogramme dessiné dans le document se nomme par le titre de son symbole.
    "const target_of = (use) => use.getAttribute('href') || use.getAttribute('xlink:href') || ''; "
    "const drawn_title = (use) => { const link = target_of(use); const root = use.getRootNode(); "
    "const symbol = link[0] === '#' && root.getElementById ? root.getElementById(link.slice(1)) : null; "
    "const title = symbol && symbol.querySelector(':scope > title'); return title ? title.textContent : ''; }; "
    # ``marks`` : lire aussi les caractères d'icône. Le calcul de style qu'ils demandent allonge le temps où la page garde la main
    # avant la pression : il ne se fait que si le nom ne se retrouve pas sans lui.
    "const content = (node, skip, marks) => { let out = marks && node.nodeType === 1 ? glyph(node, '::before') : ''; "
    "for (const child of shown(node)) { if (child === skip) { continue; } "
    "if (child.nodeType === 3) { out += child.data; } else if (child.nodeType === 1 && child.getAttribute('aria-hidden') !== 'true' && !unrendered(child)) { "
    "out += ' ' + (child.getAttribute('aria-label') || (child.tagName === 'IMG' ? child.getAttribute('alt') : '') || "
    "(child.tagName === 'use' ? drawn_title(child) : '') || content(child, skip, marks)) + ' '; } } "
    "return out + (marks && node.nodeType === 1 ? glyph(node, '::after') : ''); }; "
    "const sources = (el, marks) => { const root = el.getRootNode(); "
    "const labelled = (el.getAttribute('aria-labelledby') || '').split(/\\s+/).filter(Boolean).map((id) => { "
    "const ref = root.getElementById ? root.getElementById(id) : null; return ref ? content(ref, null, marks) || ref.textContent : ''; }).join(' '); "
    "return [el.getAttribute('aria-label'), labelled, content(el, null, marks), el.textContent, el.innerText, el.value, el.getAttribute('alt'), "
    "el.getAttribute('title'), el.getAttribute('placeholder'), Array.from(el.labels || []).map((l) => content(l, el, marks)).join(' ')]; }; "
    # Comme dans le nom que le navigateur calcule, un élément désigné (``aria-labelledby``), sinon ``aria-label``, l'emporte :
    # quand il y en a un, aucun autre texte ne tient lieu du nom.
    "const matches = (el, wanted, marks) => { const given = sources(el, marks).map(clean); const label = given[1] || given[0]; "
    "return label ? label === wanted : given.includes(wanted); }; "
    "const named = (el, wanted) => matches(el, wanted, false) || matches(el, wanted, true) || "
    "(el.tagName === 'INPUT' && (el.type === 'submit' || el.type === 'reset') && sources(el, false).every((source) => clean(source) === '')); "
)


# Nom -> script. En lecture seule à l'exécution ; on ajoute des scripts en modifiant ce littéral, et
# chaque texte est une chaîne simple sans valeur formatée dedans.
INTERNAL_SCRIPTS: Mapping[str, InternalScript] = MappingProxyType(
    {
        "contains": InternalScript(
            "call_function_on",
            "function(other) { for (let node = other; node; node = node.assignedSlot || node.parentNode || node.host) { "
            "if (node === this) { return true; } } return false; }",
        ),
        # Le point, en coordonnées du document, tombe sur un texte de l'hôte ``hit`` : ne vrai que si ce que le composant projette
        # sous le point est dans la cible. Un autre texte du même hôte sous le point le recouvre, ou le point n'est sur aucun.
        "projects_into": InternalScript(
            "call_function_on",
            "function(hit, x, y) { if (hit.nodeType !== 1) { return false; } const view = this.ownerDocument.defaultView; "
            "const px = x - view.scrollX; const py = y - view.scrollY; let inside = false; "
            "for (const child of hit.childNodes) { if (child.nodeType !== 3 || !child.data.trim()) { continue; } "
            "const range = this.ownerDocument.createRange(); range.selectNodeContents(child); "
            "if (!Array.from(range.getClientRects()).some((r) => px >= r.left && px < r.right && py >= r.top && py < r.bottom)) { continue; } "
            "let node = child; while (node && node !== this) { node = node.assignedSlot || node.parentNode || node.host; } "
            "if (!node) { return false; } inside = true; } return inside; }",
        ),
        # Entre le nœud sous le pointeur et la cible, un autre contrôle : la pression serait la sienne.
        "crosses_control": InternalScript(
            "call_function_on",
            "function(hit) { let crossed = false; let node = hit; "
            "const controls = 'a[href],button,input,select,textarea,summary,[onclick],[role=button],[role=link],[role=menuitem],"
            "[role=option],[role=tab],[role=checkbox],[role=radio],[role=switch]'; "
            "while (node && node !== this) { if (node.nodeType === 1 && node.matches(controls)) { crossed = true; } "
            "node = node.assignedSlot || node.parentNode || node.host; } return !!node && crossed; }",
        ),
        # Le focus est-il dans l'élément visé ? L'élément actif, descendu à travers les racines d'ombre ouvertes, est l'élément ou l'un de ses
        # descendants : une seule attente à la place de la paire `active_element` et `contains`.
        "focus_inside": InternalScript(
            "call_function_on",
            "function() { let active = document.activeElement; "
            "while (active && active.shadowRoot && active.shadowRoot.activeElement) { active = active.shadowRoot.activeElement; } "
            "return !!active && (this === active || this.contains(active)); }",
        ),
        "select_text": InternalScript(
            "call_function_on",
            "function() { if (typeof this.select === 'function') { this.select(); return true; } "
            "if (this.isContentEditable) { const range = this.ownerDocument.createRange(); range.selectNodeContents(this); "
            "const selection = this.ownerDocument.defaultView.getSelection(); selection.removeAllRanges(); "
            "selection.addRange(range); return true; } return false; }",
        ),
        # Un service worker tient-il la page ? Ses envois échappent à la retenue des requêtes de l'onglet.
        "worker_controlled": InternalScript("evaluate", "!!(navigator.serviceWorker && navigator.serviceWorker.controller)"),
        # Où l'élément envoie son formulaire, dit par le navigateur : l'adresse résolue (base du document, ``formaction``, barres
        # inverses, tabulations), la méthode et la fenêtre visée. Les accesseurs se prennent sur les prototypes : un champ nommé
        # « action » masque la propriété du formulaire. ``null`` : l'élément n'a pas de formulaire. La première voie est celle que le
        # navigateur prend de lui-même : la touche Entrée envoie par le premier bouton d'envoi du document, et par le formulaire sans bouton.
        "form_submission": InternalScript(
            "call_function_on",
            "function() { " + _FORM_HELPERS + "const own = control(this), form = formOf(own); if (!form) { return null; } "
            "const base = this.ownerDocument.querySelector('base[target]'); "
            "const of = b => { const has = n => b !== null && b.hasAttribute(n); "
            "return { action: has('formaction') ? get(b, 'formAction') : get(form, 'action'), "
            "method: String(has('formmethod') ? get(b, 'formMethod') : get(form, 'method')).toLowerCase(), "
            "target: String(has('formtarget') ? b.getAttribute('formtarget') : form.hasAttribute('target') ? form.getAttribute('target') "
            ": base ? base.getAttribute('target') : '').trim().toLowerCase() }; }; "
            "const all = submitters(form), submits = all.includes(own); "
            "return { submits: submits, ways: submits ? [of(own)] : [...all.map(of), of(null)] }; }",
        ),
        # Ce que le formulaire enverrait, gardé dans la page le temps de la fenêtre : l'appel de la fonction rendue dit s'il n'a pas
        # changé. Aucune valeur ne sort du navigateur.
        "seal_form": InternalScript(
            "call_function_on",
            "function() { " + _FORM_HELPERS + "const own = control(this), form = formOf(own); "
            "const read = () => { if (!form) { return ''; } const all = submitters(form); return JSON.stringify([get(form, 'action'), get(form, 'method'), get(form, 'target'), "
            "form.isConnected, formOf(own) === form, all.map(b => [b.getAttribute('formaction'), b.getAttribute('formmethod'), b.getAttribute('formtarget')]), "
            "Array.from(get(form, 'elements')).map(e => [e.name, e.type, e.disabled, e.checked === true, e.type === 'file' ? e.files.length : e.value])]); }; "
            "const before = read(); return () => read() === before; }",
            by_value=False,
        ),
        "form_unchanged": InternalScript("call_function_on", "function() { return this() === true; }"),
        # Le document qui reçoit un identifiant, et ceux de la même origine qui l'entourent, n'envoient plus un formulaire ni n'ouvrent
        # un WebSocket que vers les origines du fichier : une politique ajoutée au document ne se retire plus, et vaut aussi pour une
        # fenêtre neuve, qu'aucune suspension n'atteint à temps.
        "bind_document": InternalScript(
            "call_function_on",
            "function(policy) { const seen = new Set(); let bound = true; "
            "const bind = view => { let page; try { page = view.document; } catch (error) { return; } "
            "if (!page || seen.has(page)) { return; } seen.add(page); "
            "if (!page.head) { bound = bound && page !== this.ownerDocument; } else { const rule = page.createElement('meta'); "
            "rule.httpEquiv = 'Content-Security-Policy'; rule.content = policy; page.head.append(rule); rule.remove(); } "
            "for (let i = 0; i < view.frames.length; i++) { bind(view.frames[i]); } if (view.parent !== view) { bind(view.parent); } }; "
            "bind(this.ownerDocument.defaultView); return bound; }",
        ),
        # Le nom de la liste est relu dans la même tâche que le choix : renommée depuis l'observation, elle ne reçoit rien.
        "set_select_option": InternalScript(
            "call_function_on",
            "function(wanted, name, most, width) { " + _NAME_HELPERS + "if (!named(this, name)) { return 'changed'; } "
            "const options = Array.from(this.options || []); "
            "const index = options.findIndex(o => o.text.trim() === wanted || o.value === wanted); "
            "if (index < 0) { return options.slice(0, most || options.length).map(o => o.text.trim().slice(0, width || undefined)); } this.selectedIndex = index; "
            "this.dispatchEvent(new Event('input', { bubbles: true })); "
            "this.dispatchEvent(new Event('change', { bubbles: true })); return true; }",
        ),
        # L'élément qui a le focus, descendu à travers les racines d'ombre ouvertes : l'élément actif du document est l'hôte
        # de la racine, jamais le champ qui s'y trouve.
        "active_element": InternalScript(
            "evaluate",
            "(function() { let active = document.activeElement; "
            "while (active && active.shadowRoot && active.shadowRoot.activeElement) { active = active.shadowRoot.activeElement; } "
            "return active; })()",
            by_value=False,
        ),
        # Le champ de fichier qu'un contrôle sert : le premier ancêtre qui en contient un seul ; plusieurs ou aucun, rien.
        "file_input_near": InternalScript(
            "call_function_on",
            "function() { for (let node = this.parentElement; node; node = node.parentElement) { "
            "const found = node.querySelectorAll('input[type=\"file\"]'); "
            "if (found.length === 1) { return found[0]; } if (found.length > 1) { return null; } } return null; }",
            by_value=False,
        ),
        # Ce qui explique un contrôle d'envoi qui n'ouvre rien : désactivé, page occupée, nombre de champs de fichier.
        "upload_diagnosis": InternalScript(
            "call_function_on",
            "function() { const disabled = !!(this.disabled || this.getAttribute('aria-disabled') === 'true'); "
            "let busy = !!document.querySelector('[role=\"progressbar\"]'); "
            "for (let node = this; node && !busy; node = node.parentElement) { "
            "if (node.getAttribute && node.getAttribute('aria-busy') === 'true') { busy = true; } } "
            "return { disabled: disabled, busy: busy, fields: document.querySelectorAll('input[type=\"file\"]').length }; }",
        ),
        "is_connected": InternalScript("call_function_on", "function() { return this.isConnected; }"),
        # Garde d'une saisie : un écouteur de la fenêtre, le premier de la phase de capture, qui annule toute touche et
        # toute insertion dont le chemin ne passe pas par l'élément vérifié. Il tourne dans la tâche même qui remet
        # l'entrée à la page, là où le focus est lu pour de bon. Il prend le nombre de touches ou d'insertions attendues sur la
        # cible, retourne sa propre levée, et s'éteint seul si personne ne la lève ; la levée rend 0, 1 (une entrée refusée avant
        # que la cible ait rien reçu), 2 (refusée après une touche que la cible a reçue : la page a réagi à la touche) ou 4
        # (moins d'entrées sont passées par la cible que prévu : le reste est parti là où aucun écouteur de ce document ne voit, un cadre).
        "guard_input": InternalScript(
            "call_function_on",
            "function(expected) { const target = this; let early = false; let late = false; let delivered = false; let keys = 0; let inputs = 0; "
            "const types = ['keydown', 'keypress', 'keyup', 'beforeinput']; "
            "const guard = (event) => { if (!event.composedPath().includes(target)) { "
            "if (delivered) { late = true; } else { early = true; } "
            "event.preventDefault(); event.stopImmediatePropagation(); } "
            "else if (event.type === 'keydown') { delivered = true; keys += 1; } "
            "else if (event.type === 'beforeinput') { inputs += 1; } }; "
            "const release = () => { clearTimeout(timer); for (const type of types) { window.removeEventListener(type, guard, true); } "
            "return early ? 1 : late ? 2 : Math.max(keys, inputs) < expected ? 4 : 0; }; const timer = setTimeout(release, 3000); "
            "for (const type of types) { window.addEventListener(type, guard, true); } return release; }",
            by_value=False,
        ),
        "release_input_guard": InternalScript("call_function_on", "function() { return this(); }"),
        # Le temps d'une saisie, chaque propriétaire de cadre du document (et des racines d'ombre ouvertes) est caché par
        # ``display: none !important``, ceux qui contiennent la cible exceptés : un cadre caché ne peut pas prendre le focus (mesuré :
        # ``inert`` ne l'empêche pas), et aucun script du cadre ne voit le style de son propriétaire. Un cadre que la page ajoute
        # pendant la saisie est caché de même. La levée remet le style tel qu'il était (valeur et priorité) et s'éteint seule après 60 s.
        "hide_frames": InternalScript(
            "call_function_on",
            "function() { const target = this; const selector = 'iframe,frame,object,embed,fencedframe,portal'; "
            "const keep = new Set(); const documents = []; "
            "for (let doc = target.ownerDocument; doc; ) { documents.push(doc); let owner = null; "
            "try { owner = doc.defaultView ? doc.defaultView.frameElement : null; } catch (error) { owner = null; } "
            "if (!owner) { break; } keep.add(owner); doc = owner.ownerDocument; } "
            "const hidden = new Map(); "
            "const hide = (el) => { if (keep.has(el) || hidden.has(el)) { return; } "
            "hidden.set(el, { value: el.style.getPropertyValue('display'), priority: el.style.getPropertyPriority('display'), had: el.hasAttribute('style') }); "
            "el.style.setProperty('display', 'none', 'important'); }; "
            "const observer = new MutationObserver((records) => { for (const record of records) { for (const node of record.addedNodes) { "
            "if (node.nodeType === 1) { scanNode(node); } } } }); "
            "const watch = (root) => { observer.observe(root, { childList: true, subtree: true }); }; "
            "const scanRoot = (root) => { for (const el of root.querySelectorAll(selector)) { hide(el); } "
            "for (const host of root.querySelectorAll('*')) { if (host.shadowRoot) { watch(host.shadowRoot); scanRoot(host.shadowRoot); } } }; "
            "const scanNode = (node) => { if (node.matches && node.matches(selector)) { hide(node); } if (node.shadowRoot) { watch(node.shadowRoot); scanRoot(node.shadowRoot); } "
            "scanRoot(node); }; "
            "for (const doc of documents) { watch(doc); scanRoot(doc); } "
            "const release = () => { clearTimeout(timer); observer.disconnect(); "
            "for (const [el, saved] of hidden) { if (el.style.getPropertyValue('display') === 'none' && el.style.getPropertyPriority('display') === 'important') { "
            "if (saved.value) { el.style.setProperty('display', saved.value, saved.priority); } else { el.style.removeProperty('display'); } "
            "if (!saved.had && el.getAttribute('style') === '') { el.removeAttribute('style'); } } } hidden.clear(); return 0; }; "
            "const timer = setTimeout(release, 60000); return release; }",
            by_value=False,
        ),
        "show_frames": InternalScript("call_function_on", "function() { return this() === 0; }"),
        # La visibilité du document : ``hidden`` quand l'onglet est derrière un autre ou la fenêtre réduite. La page ne s'y
        # peint pas : le navigateur n'y retient pas la pression d'un clic et ne répond pas à la molette.
        "tab_visibility": InternalScript("evaluate", "document.visibilityState"),
        # Défiler une page qui ne se peint pas : la molette n'y reçoit jamais de réponse, la fenêtre se déplace sans elle.
        "window_object": InternalScript("evaluate", "window", by_value=False),
        "scroll_window_by": InternalScript(
            "call_function_on",
            """function(delta) {
  const moves = e => e.scrollHeight > e.clientHeight + 1 && /auto|scroll|overlay/.test(this.getComputedStyle(e).overflowY)
    && (delta > 0 ? e.scrollTop + e.clientHeight < e.scrollHeight - 1 : e.scrollTop > 0);
  let box = this.document.elementFromPoint(this.innerWidth / 2, this.innerHeight / 2);
  while (box && box !== this.document.body && box !== this.document.documentElement && !moves(box)) box = box.parentElement;
  const inner = box && box !== this.document.body && box !== this.document.documentElement;
  (inner ? box : this).scrollBy({ top: delta, left: 0, behavior: 'instant' });
  return this.scrollY;
}""",
        ),
        # :active suit l'élément que la pression a atteint, et ses ancêtres : c'est ce que le navigateur a retenu, non ce
        # que la page montre une fois la pression faite.
        "is_pressed": InternalScript("call_function_on", "function() { return this.matches(':active'); }"),
        # Garde d'identité d'une pression ou d'une touche : un écouteur de la fenêtre, le premier de la phase de capture, qui annule
        # l'évènement destiné au contrôle quand son nom, son rôle ou sa balise ne sont plus ceux qui ont été observés. Il lit dans
        # la tâche même qui remet l'évènement à la page : un nom que la page change toutes les 2 ms ne peut pas passer entre la
        # lecture et le geste. Sa levée rend 0 (rien refusé), 1 (refusé avant que la page ait rien reçu), 2 (évènement annulé après un
        # appui ou une touche reçus) ou 3 (nom changé seulement après le dernier évènement livré : le geste a agi, comme un bouton
        # d'envoi qui devient « Stop ») ; elle rend ``null`` sans rien poser quand on le lui demande et que le nom diffère déjà ; ``state`` rend la même chose sans lever la garde ; elle s'éteint seule après 3 s.
        "guard_identity": InternalScript(
            "call_function_on",
            "function(wanted, icons, early, prompt) { " + _NAME_HELPERS + "const target = this; const tag = target.tagName; "
            "const role = target.getAttribute('role'); "
            # Le titre d'un symbole d'un autre fichier ne se lit pas depuis la page : le contrôle qui n'a que lui pour nom reste
            # le même tant qu'il dessine les mêmes symboles et que rien d'autre ne lui écrit de nom.
            "const uses = (node, found) => { for (const child of shown(node)) { if (child.nodeType !== 1) { continue; } "
            "if (child.tagName === 'use') { found.push(target_of(child)); } else { uses(child, found); } } return found; }; "
            "const styled = () => [target, ...target.querySelectorAll('*')].some((el) => ['::before', '::after'].some("
            "(which) => !['none', 'normal', '\"\"'].includes(getComputedStyle(el, which).content))); "
            "const redrawn = () => icons !== '' && !target.getAttribute('aria-label') && !target.getAttribute('aria-labelledby') && "
            "clean(content(target, null, true)) === '' && !styled() && uses(target, []).join('\\n') === icons; "
            # ``prompt`` : l'invite nommait le champ à l'observation. Elle peut tourner entre la pose et la pression sans que le champ
            # change ; un type changé, un libellé apparu ou un autre titre en font un autre contrôle.
            "const type = target.type; const title = target.getAttribute('title'); "
            "const prompted = () => prompt && target.type === type && target.getAttribute('title') === title && "
            "!target.getAttribute('aria-label') && !target.getAttribute('aria-labelledby') && !(target.labels && target.labels.length); "
            "const same = () => target.tagName === tag && target.getAttribute('role') === role && (named(target, wanted) || redrawn() || prompted()); "
            # ``early`` : un nom déjà autre à la pose ne pose rien et se dit, pour que le serveur le relise.
            "if (early && !same()) { return null; } "
            "let state = same() ? 0 : 1; let received = false; let cancelled = false; "
            "const types = ['pointerdown', 'mousedown', 'pointerup', 'mouseup', 'click', 'keydown', 'keypress', 'keyup']; "
            "const differ = () => { if (state === 0) { state = received ? (cancelled ? 2 : 3) : 1; } }; "
            "const guard = (event) => { if (!event.composedPath().includes(target)) { return; } "
            "if (!same()) { cancelled = true; differ(); event.preventDefault(); event.stopImmediatePropagation(); } "
            "else if (['pointerdown', 'mousedown', 'keydown'].includes(event.type)) { received = true; } }; "
            "const release = () => { clearTimeout(timer); for (const type of types) { window.removeEventListener(type, guard, true); } "
            "if (!same()) { differ(); } return state; }; "
            "release.state = () => { if (!same()) { differ(); } return state; }; release.received = () => received; "
            "const timer = setTimeout(release, 3000); "
            "for (const type of types) { window.addEventListener(type, guard, true); } return release; }",
            by_value=False,
        ),
        "identity_guard_state": InternalScript("call_function_on", "function() { return this.state(); }"),
        # La pression ou la touche est-elle arrivée au contrôle gardé, son nom, son rôle et sa balise étant encore ceux observés ?
        "identity_guard_received": InternalScript("call_function_on", "function() { return this.received(); }"),
    }
)

# Le code du navigateur pour une session qui n'existe pas.
_NO_SESSION = -32001


class CdpError(Exception):
    """Le navigateur a répondu à un appel par une erreur de protocole."""

    def __init__(self, code: int, message: str) -> None:
        # Seul le code entre dans le texte de l'exception ; le message reste un attribut pour qu'afficher
        # l'exception ne répète rien.
        super().__init__(code)
        self.code = code
        self.message = message


class DisallowedMethodError(Exception):
    """Un appel que ce module refuse d'envoyer : une erreur de programmation, jamais une erreur d'outil."""


class UnknownScriptError(DisallowedMethodError):
    """call_internal a reçu un nom qui n'est pas dans la table des scripts."""


Event = tuple[str, dict[str, Any], str | None]
EventHandler = Callable[[str, dict[str, Any], str | None], Awaitable[None] | None]
EventPredicate = Callable[[str, dict[str, Any], str | None], bool]


def _unreachable(message: str | None = None) -> ToolError:
    return ToolError("browser_unreachable", message or i18n.say("err_cdp_unreachable"))


class EventWaiter:
    """Attend le premier événement qui satisfait un prédicat.

    Il écoute dès sa création, si bien qu'un appelant peut commencer à attendre avant d'envoyer l'appel qui
    déclenche l'événement. L'attendre rend ``(méthode, paramètres, session_id)`` ; il lève ``TimeoutError`` à
    l'échéance et ``browser_unreachable`` si la connexion se ferme.
    """

    def __init__(self, connection: CdpConnection, predicate: EventPredicate, timeout: float) -> None:
        loop = asyncio.get_running_loop()
        self._connection = connection
        self._predicate = predicate
        self._deadline = loop.time() + timeout
        self._future: asyncio.Future[Event] = loop.create_future()
        # Un échec que personne n'attend ne doit pas être signalé comme jamais récupéré.
        self._future.add_done_callback(lambda f: f.cancelled() or f.exception())

    def _offer(self, method: str, params: dict[str, Any], session_id: str | None) -> None:
        if self._future.done():
            return
        try:
            matched = self._predicate(method, params, session_id)
        except Exception as exc:  # noqa: BLE001 - un prédicat défectueux ne doit pas arrêter le lecteur
            _log.debug("event predicate failed with %s", type(exc).__name__)
            return
        if matched:
            self._future.set_result((method, params, session_id))

    def _fail(self) -> None:
        if not self._future.done():
            self._future.set_exception(_unreachable())

    def cancel(self) -> None:
        self._connection._waiters.discard(self)
        self._future.cancel()

    def __await__(self) -> Generator[Any, None, Event]:
        return self._wait().__await__()

    async def _wait(self) -> Event:
        try:
            async with asyncio.timeout_at(self._deadline):
                return await self._future
        finally:
            self._connection._waiters.discard(self)


class CdpConnection:
    """Une connexion WebSocket au navigateur ; chaque appel passe par ``send``."""

    def __init__(self, *, internal_scripts: Mapping[str, InternalScript] | None = None) -> None:
        # La table peut être remplacée ici, et seulement ici, pour que les tests exécutent leurs propres scripts ;
        # rien dans la configuration ne l'atteint.
        table = INTERNAL_SCRIPTS if internal_scripts is None else internal_scripts
        for name, script in table.items():
            if not isinstance(name, str) or not isinstance(script, InternalScript):
                raise TypeError("the script table maps names to InternalScript values")
        self._scripts: Mapping[str, InternalScript] = MappingProxyType(dict(table))
        self._ws: ClientConnection | None = None
        self._reader: asyncio.Task[None] | None = None
        self._ids = itertools.count(1)
        self._pending: dict[int, asyncio.Future[dict[str, Any]]] = {}
        self._session_calls: dict[int, str] = {}
        self._ended: set[str] = set()
        self._handlers: list[EventHandler] = []
        self._waiters: set[EventWaiter] = set()
        self._tasks: set[asyncio.Future[Any]] = set()
        self._closed = False

    @property
    def closed(self) -> bool:
        return self._ws is None or self._closed

    async def connect(self, ws_url: str) -> None:
        if self._ws is not None:
            raise RuntimeError("the connection is already open")
        try:
            # proxy=None : la bibliothèque passerait sinon par le mandataire nommé dans l'environnement, et
            # livrerait ainsi le navigateur.
            self._ws = await connect(
                ws_url,
                proxy=None,
                max_size=None,
                compression=None,
                ping_interval=None,
                open_timeout=bounds.unless_open("protocol_timeout_s", OPEN_TIMEOUT_S),
                logger=_frame_log,
            )
        except (OSError, TimeoutError, WebSocketException) as exc:
            _log.debug("cdp connection failed with %s", type(exc).__name__)
            raise _unreachable() from None
        # Le lecteur vit autant que la connexion : il n'appartient à aucun appel, pas même à celui qui l'a ouverte.
        context = contextvars.copy_context()
        context.run(CURRENT_CALL.set, None)
        self._reader = asyncio.create_task(self._read_loop(), context=context)

    async def close(self) -> None:
        """Fermer cette connexion ; le navigateur lui-même reste en marche."""
        self._closed = True
        ws = self._ws
        if ws is not None:
            await ws.close()
        if self._reader is not None:
            self._reader.cancel()
            await asyncio.wait({self._reader})
        for task in list(self._tasks):
            task.cancel()
        self._fail_all()

    def add_event_handler(self, callback: EventHandler) -> None:
        """Appeler ``callback(method, params, session_id)`` pour chaque événement.

        Une fonction de rappel s'exécute dans le lecteur et doit rendre vite ; si elle rend un objet attendable,
        cet objet s'exécute comme une tâche séparée, de sorte qu'elle peut elle-même appeler ``send``.
        """
        self._handlers.append(callback)

    def remove_event_handler(self, callback: EventHandler) -> None:
        self._handlers.remove(callback)

    def wait_event(self, predicate: EventPredicate, *, timeout: float) -> EventWaiter:
        waiter = EventWaiter(self, predicate, timeout)
        if self.closed:
            waiter._fail()
        else:
            self._waiters.add(waiter)
        return waiter

    async def send(
        self,
        method: str,
        params: Mapping[str, Any] | None = None,
        *,
        session_id: str | None = None,
        timeout: float = DEFAULT_TIMEOUT_S,
        _script: InternalScript | None = None,
    ) -> dict[str, Any]:
        """Envoyer un appel et rendre son ``result``.

        ``_script`` est privé à ``call_internal`` : une méthode de script est refusée sans lui, et son texte doit
        être celui de la table.
        """
        payload = dict(params) if params is not None else {}
        self._check_call(method, payload, _script)
        if method in ACTING_METHODS:
            refuse_if_abandoned()
        return await self._exchange(method, payload, session_id, timeout)

    async def attach(self, target_id: str) -> str:
        """Ouvrir une session à plat sur une cible et rendre son identifiant."""
        result = await self.send("Target.attachToTarget", {"targetId": target_id, "flatten": True})
        session_id = result.get("sessionId")
        if not isinstance(session_id, str) or not session_id:
            raise CdpError(0, "no session identifier in the answer")
        return session_id

    async def call_internal(
        self,
        name: str,
        *,
        session_id: str,
        object_id: str | None = None,
        arguments: Sequence[Mapping[str, Any]] | None = None,
        context_id: int | None = None,
        timeout: float = DEFAULT_TIMEOUT_S,
    ) -> dict[str, Any]:
        """Exécuter le script ``name`` de la table ; les valeurs voyagent comme arguments de protocole, jamais dans le texte.

        ``context_id`` est le monde où tourne un script évalué ; un script de fonction tourne là où vit son objet.
        """
        script = self._scripts.get(name) if isinstance(name, str) else None
        if script is None:
            raise UnknownScriptError(f"unknown internal script: {name!r}")
        if script.kind == "evaluate":
            if object_id is not None or arguments:
                raise DisallowedMethodError("an evaluated script takes no object and no arguments")
            params: dict[str, Any] = {"expression": script.text, "returnByValue": script.by_value}
            if context_id is not None:
                params["contextId"] = context_id
            method = "Runtime.evaluate"
        else:
            if not isinstance(object_id, str) or not object_id:
                raise DisallowedMethodError("a function script runs on an object")
            params = {
                "functionDeclaration": script.text,
                "objectId": object_id,
                "arguments": _protocol_arguments(arguments),
                "returnByValue": script.by_value,
            }
            method = "Runtime.callFunctionOn"
        return await self.send(method, params, session_id=session_id, timeout=timeout, _script=script)

    # --- contrôles ------------------------------------------------------------------

    def _check_call(self, method: str, params: dict[str, Any], script: InternalScript | None) -> None:
        if not isinstance(method, str) or method not in ALLOWED_METHODS:
            raise DisallowedMethodError(f"method not allowed: {method!r}")
        script_method = _SCRIPT_METHODS.get(method)
        if script_method is None:
            if script is not None:
                raise DisallowedMethodError("an internal script goes with a script method only")
            if method in _ADDRESS_METHODS:
                _check_address(method, params.get("url"))
            return
        kind, text_field, allowed_params = script_method
        if script is None:
            raise DisallowedMethodError(f"{method} is only sent through call_internal")
        if not any(script is known for known in self._scripts.values()):
            raise DisallowedMethodError("the script is not in the table")
        if script.kind != kind:
            raise DisallowedMethodError(f"a {script.kind} script cannot be sent with {method}")
        text = params.get(text_field)
        if not isinstance(text, str) or text != script.text:
            raise DisallowedMethodError("the script text is not exactly the table's text")
        if not set(params) <= allowed_params:
            raise DisallowedMethodError(f"unexpected parameter for {method}")

    # --- transport ------------------------------------------------------------------

    async def _exchange(
        self, method: str, params: dict[str, Any], session_id: str | None, timeout: float
    ) -> dict[str, Any]:
        ws = self._ws
        if ws is None or self._closed:
            raise _unreachable()
        if session_id in self._ended:
            raise CdpError(_NO_SESSION, "session ended")
        message_id = next(self._ids)
        message: dict[str, Any] = {"id": message_id, "method": method, "params": params}
        if session_id is not None:
            message["sessionId"] = session_id
        text = json.dumps(message, allow_nan=False)
        future: asyncio.Future[dict[str, Any]] = asyncio.get_running_loop().create_future()
        self._pending[message_id] = future
        if session_id is not None:
            self._session_calls[message_id] = session_id
        _log.debug("cdp call %s #%d", method, message_id)
        try:
            await ws.send(text)
            if timeout == DEFAULT_TIMEOUT_S:
                timeout = bounds.of("protocol_timeout_s", int(DEFAULT_TIMEOUT_S))
            response = await asyncio.wait_for(future, timeout)
        except TimeoutError:
            _log.debug("cdp call %s #%d timed out", method, message_id)
            raise _unreachable(i18n.say("err_cdp_timeout")) from None
        except (ConnectionClosed, OSError) as exc:
            _log.debug("cdp call %s #%d lost the connection (%s)", method, message_id, type(exc).__name__)
            raise _unreachable() from None
        finally:
            self._pending.pop(message_id, None)
            self._session_calls.pop(message_id, None)
        error = response.get("error")
        if error is not None:
            code = error.get("code") if isinstance(error, dict) else None
            text_message = error.get("message") if isinstance(error, dict) else None
            code = code if isinstance(code, int) and not isinstance(code, bool) else 0
            _log.debug("cdp call %s #%d failed with code %d", method, message_id, code)
            raise CdpError(code, text_message if isinstance(text_message, str) else "")
        result = response.get("result", {})
        return result if isinstance(result, dict) else {}

    def end_session(self, session_id: str) -> None:
        """La cible n'est plus (page plantée, onglet fermé) : ses appels en cours finissent tout de suite, aucun autre ne part."""
        self._ended.add(session_id)
        for message_id, session in list(self._session_calls.items()):
            future = self._pending.get(message_id)
            if session == session_id and future is not None and not future.done():
                future.set_result({"error": {"code": _NO_SESSION, "message": "session ended"}})

    async def _read_loop(self) -> None:
        ws = self._ws
        assert ws is not None
        try:
            async for raw in ws:
                self._dispatch(raw)
        except ConnectionClosed:
            pass
        except Exception as exc:  # noqa: BLE001 - tout ce qui arrête le lecteur ferme la connexion
            _log.debug("cdp reader stopped with %s", type(exc).__name__)
        finally:
            self._closed = True
            self._fail_all()

    def _dispatch(self, raw: str | bytes) -> None:
        try:
            message = json.loads(raw)
        except ValueError:
            _log.debug("cdp message is not JSON")
            return
        if not isinstance(message, dict):
            return
        if "id" in message:
            message_id = message["id"]
            future = self._pending.get(message_id) if isinstance(message_id, int) else None
            if future is not None and not future.done():
                future.set_result(message)
            return
        method = message.get("method")
        params = message.get("params", {})
        session_id = message.get("sessionId")
        if not isinstance(method, str) or (session_id is not None and not isinstance(session_id, str)):
            return
        if not isinstance(params, dict):
            params = {}
        _log.debug("cdp event %s", method)
        for waiter in list(self._waiters):
            waiter._offer(method, params, session_id)
        for handler in list(self._handlers):
            try:
                outcome = handler(method, params, session_id)
            except Exception as exc:  # noqa: BLE001 - un gestionnaire ne doit pas affamer les autres
                _log.warning("cdp event handler failed with %s", type(exc).__name__)
                continue
            if inspect.isawaitable(outcome):
                task = asyncio.ensure_future(outcome)
                self._tasks.add(task)
                task.add_done_callback(self._task_done)

    def _task_done(self, task: asyncio.Future[Any]) -> None:
        self._tasks.discard(task)
        if not task.cancelled() and task.exception() is not None:
            _log.warning("cdp event task failed with %s", type(task.exception()).__name__)

    def _fail_all(self) -> None:
        for future in self._pending.values():
            if not future.done():
                future.set_exception(_unreachable())
        for waiter in list(self._waiters):
            waiter._fail()
        self._waiters.clear()


def _check_address(method: str, url: object) -> None:
    # Le module des onglets les refuse d'abord, avec une erreur d'outil ; ceci est la dernière ligne, pour un
    # appelant qui l'aurait oublié.
    if isinstance(url, str) and is_blank(url):
        return
    try:
        origin_of_url(url)  # type: ignore[arg-type]
    except OriginError:
        raise DisallowedMethodError(f"{method} only loads http, https or about:blank addresses") from None


def _protocol_arguments(arguments: Sequence[Mapping[str, Any]] | None) -> list[dict[str, Any]]:
    result = []
    for argument in arguments or ():
        if not isinstance(argument, Mapping) or len(argument) != 1:
            raise DisallowedMethodError("each argument is {'value': ...} or {'objectId': ...}")
        if "value" in argument:
            result.append({"value": argument["value"]})
        elif isinstance(argument.get("objectId"), str):
            result.append({"objectId": argument["objectId"]})
        else:
            raise DisallowedMethodError("each argument is {'value': ...} or {'objectId': ...}")
    return result

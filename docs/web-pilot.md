# Pilote web facultatif — lot 2

**Recette hors ligne sur données fictives.** Une instance par hôte DNS, sur
HTTPS au port standard, dans un seul processus. Aucune écoute automatique.
La distribution alpha ne dépend d’aucun autre projet Cortex.

## Installer et vérifier

Depuis CortexIdentity avec Python 3.12 ou ultérieur et les dépendances en cache,
construire la roue puis l’installer dans un environnement dédié.

~~~sh
uv build --offline --wheel web --out-dir web/dist
uv venv web/.venv
uv pip install --offline --python web/.venv/bin/python web/dist/cortexidentity_web-0.1.0a3-py3-none-any.whl
uv pip check --python web/.venv/bin/python
~~~

Pour la recette de développement, employer l’environnement de la racine.
La dernière commande attend le chemin du binaire Chromium local dans
`CHROMIUM`. Elle utilise un profil temporaire, une page locale et des réponses
simulées. Aucun serveur requis.

~~~sh
uv run --offline pytest -q tests/test_web.py tests/test_web_pilot.py
uv run --offline mypy web
node tests/web_browser.mjs "$CHROMIUM"
~~~

Les signatures ES256 viennent d’authentificateurs éphémères. Les tests exercent
la bibliothèque WebAuthn, les défis, l’origine, la vérification utilisateur,
la liaison au compte, la concurrence et les refus. Chromium vérifie la suppression
du texte après refus, absence de réponse, changement de session, événement
hors ligne et sortie de page. Son horloge virtuelle ne mesure aucune latence réelle.

## Raccorder le site

Importer `Pilot` depuis `cortexidentity_web.pilot`, `Adapter` depuis
`cortexidentity_web.http` et `Operation` depuis `cortexidentity_web.identity`.
Créer `pilot = Pilot("a.test")` depuis une configuration fixe. Ne jamais choisir
le domaine depuis une requête. Chaque site crée sa propre instance.

1. Un administrateur vérifie le compte hors bande. Appeler
   `pilot.bootstrap(subject)` avec un identifiant opaque et transmettre les
   options exclusivement à l’utilisateur prévu sur un canal contrôlé.
   Le navigateur appelle `usePasskey(options, "enroll")`. Retourner la réponse
   sur ce même canal à `pilot.enroll(subject, proof)`. Ne jamais exposer
   bootstrap comme inscription publique. Une nouvelle tentative administrative
   remplace le défi initial avant la première réussite.
2. Monter `Adapter(pilot, visible=visible, operation=operation, allowed=allowed, commit=commit)`
   à la racine sur les routes ci-dessous. Le site fournit quatre fonctions.
   `visible(session)` revalide les droits sur toute la vue actuellement affichée.
   Cette version suppose une seule vue protégée par session. `operation(session)`
   construit côté serveur l’intention exacte présentée à l’utilisateur, y compris
   la version de la proposition immuable. Le canal account est réservé.
   `allowed(session, operation)` vérifie les droits locaux et la révision.
   Seul True autorise. `commit(operation)` doit effectuer une écriture
   conditionnelle atomique sur cette révision et refuser tout conflit.
3. Servir le fichier client.mjs de la roue comme module JavaScript de même
   origine. Déclencher `ceremony("login")`, `ceremony("confirm")`,
   `ceremony("add")` ou `ceremony("recover")` depuis une action explicite
   après affichage de sa portée. Prévoir un navigateur prenant en charge les
   conversions JSON WebAuthn. La vérification utilisateur est obligatoire.
   Le serveur ne reçoit aucune biométrie et ne distingue pas Face ID du code.
4. Le serveur lit le cookie opaque et appelle `pilot.session(token)` puis
   vérifie ses droits avant toute lecture. Pour une tâche en attente,
   `pilot.deliver(token, operation, allowed, emit)` recontrôle la session
   originale et les droits à chaque fragment. Garder les rappels synchrones,
   courts et sans file supplémentaire. Les écritures et sorties locales
   partagent le verrou de révocation. Aucune garantie sur un envoi déjà parti.
5. Placer les données dans un élément initialement hidden. Appeler
   `watch(element, reference)` avec la référence non secrète de la session
   qui a autorisé la vue. La fonction renvoyée vide la vue, notamment avant
   `logout()`. Le contrôle interroge /status une seconde après chaque succès
   et masque après deux secondes sans réponse. Ces valeurs sont provisoires.
   Le navigateur peut suspendre ses minuteries. Ne conserver aucune autre
   copie dans le DOM, le stockage web ou les caches.

## Routes et frontières

Toutes les routes exigent POST, HTTPS, Host et Origin exacts, un corps
application/json de 1 à 65 536 octets et X-Cortex-Request égal à 1. Le client
envoie un objet vide pour les demandes sans preuve. Aucun CORS. Ne pas ajouter
de permission CORS au mandataire. Bloquer les accès directs, nettoyer les
en-têtes transmis, vérifier le pair réseau et imposer TLS côté infrastructure.
Protéger aussi les pages du site par CSP restrictive, interdiction de cadrage,
no-store et absence de journaux de corps, cookies, identités ou preuves.

| Routes | Effet |
| --- | --- |
| /login/options puis /login | Défi lié au cookie temporaire et clé découvrable. Nouvelle session opaque, fermeture de l’ancienne. |
| /confirm/options puis /confirm | Assertion dédiée à une opération. Une tentative consomme le défi. |
| /add/options puis /add puis /enroll | Nouvelle preuve de la clé courante puis inscription liée à cette session. |
| /recover/options puis /recover | Nouvelle preuve avec la clé à conserver, retrait des autres clés et fermeture de toutes les sessions locales du compte. |
| /status et /logout | Contrôle de la vue sans renouvellement, ou fermeture de session. |

Cookies __Host- avec Secure, HttpOnly, SameSite Strict et Path=/.
Défis de 60 secondes maximum. Session de 300 secondes au total et 120 secondes
d’inactivité. Une preuve acceptée renouvelle l’activité. Pour une interaction
utilisateur vérifiée par le site, utiliser `session(token, touch=True)`.
Les sondes automatiques doivent conserver la valeur par défaut.

## Perte et limites

Inscrire à l’avance une clé de secours indépendante. En cas de perte,
se connecter avec cette clé, lancer recover, se reconnecter puis inscrire une
nouvelle clé de secours. L’administration peut retirer une clé précise avec
`pilot.remove(subject, identifier)` en fournissant son identifiant binaire.
La perte de toutes les clés bloque le compte. Aucun contournement par courriel.
Une clé synchronisée peut rester utilisable sur plusieurs appareils.
Le champ device vaut unverified et ne prouve aucune identité matérielle.
Retirer aussi le pair perdu au niveau réseau.

Sans le [registre chiffré du lot 3](iphone-trial.md), les compteurs et retraits sont volatils. Un redémarrage
perd tous ces états. Ne jamais réouvrir automatiquement les inscriptions.
Avant déploiement, vérifier le stockage protégé, les limites de débit,
reprise des invalidations, décision sur les secours et la propagation,
puis qualification physique. Aucun SSO, aucun contrôle Tailscale ni
déploiement TLS dans cette roue. Le lot 3 doit mesurer séparément le blocage
serveur et le masquage sur deux sites privés.

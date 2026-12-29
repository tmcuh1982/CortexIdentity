# Lot 3 — registre protégé et recette iPhone

**Statut — essai physique partiel sur A, qualification de B en attente.**

## Relevé du site A — 26 et 28 décembre 2026

Sur iPhone physique dans Chrome, l’utilisateur a confirmé l’inscription,
la connexion avec Face ID, une correction acceptée puis un second essai
refusé. La vue a disparu après la révocation programmée. Mesures affichées
sur ce passage : **0,08 ms** pour le blocage serveur et **532,15 ms**
pour l’accusé de masquage. La même clé a permis de se reconnecter après
redémarrage sans réinscription.

Pendant la coupure, la vue a disparu sans mesure. Le passage en arrière-plan
peut aussi expliquer le masquage. Au retour, le navigateur a signalé un
refus ou une interruption de la demande de défi. Ce message seul ne prouve
pas la cause du refus. Le banc A a été arrêté et le port 9443 contrôlé libre.
Restent notamment le test d’un appareil exclu, l’annulation volontaire
d’une assertion, la revue des journaux et la qualification indépendante de B.

## Périmètre du banc
Ce banc macOS est réservé à deux sites fictifs. Il ne modifie ni Tailscale,
ni les règles réseau, ni les certificats. Il ne lance rien à l’import.
Les fichiers web/iphone.* restent hors de la roue autonome.

## Persistance facultative du pilote

La roue 0.1.0a3 fournit [Registry](../web/cortexidentity_web/registry.py).
Sans registre explicite, Pilot reste éphémère. Sous un compte POSIX dédié,
fournir deux répertoires privés distincts (0700), sur des stockages de
confiance, et une clé aléatoire de 32 octets propre au site, conservée à part.
Le code suivant suppose que l’hôte fournit les chemins Path et la clé.

~~~python
from cortexidentity_web.pilot import Pilot
from cortexidentity_web.registry import Registry

with Registry(data_path, witness_path, site_key, create=first_start) as registry:
    pilot = Pilot("a.test", registry=registry)
    serve_site(pilot)
~~~

Utiliser create uniquement à l’initialisation explicite. Une erreur de reprise
ne doit jamais déclencher une création. Un seul écrivain, une seule instance
par registre, SQLite local et verrou exclusif. Les deux fichiers sont créés
en 0600. Protéger également les répertoires parents et les sauvegardes.

- AES-256-GCM protège les identifiants de comptes établis, les clés publiques,
  leurs compteurs et les identifiants retirés. Chaque écriture utilise un
  nonce aléatoire de 12 octets et lie le format et l’origine HTTPS au contenu.
  Les clés privées WebAuthn restent sur les authentificateurs.
- Les défis, sessions, preuves, tâches, droits métier et données affichées
  ne sont pas restaurés. Le site doit reconstruire sa politique indépendamment.
  Le compte reste établi même après retrait de sa dernière clé.
- Deux emplacements chiffrés alternent. Le témoin enregistre d’abord
  l’empreinte de la prochaine copie. Après écriture, elle devient courante.
  Une interruption après écriture permet la reprise de la copie exacte
  après authentification. Une copie absente ou divergente bloque la reprise.
  Une erreur d’écriture rend l’instance inutilisable. Un retrait en erreur
  reste **non confirmé**. Isoler le site, conserver les fichiers et reprendre
  le retrait sous contrôle avant toute réouverture.
- Garder le témoin courant à l’écart des restaurations. Une restauration
  simultanée des deux fichiers peut annuler des retraits. Deux répertoires
  sur le même disque ne suffisent pas à assurer cette indépendance.
  La protection suppose l’intégrité du témoin et du processus. Elle ne
  couvre ni la compromission du compte système, ni la perte de la clé,
  ni la révocation distribuée. Les tailles des fichiers restent visibles.

## Préparer A et B

1. Prévoir deux nœuds macOS de test indépendants, chacun avec son propre
   nom DNS Tailscale, son certificat de confiance et sa clé TLS privée
   en 0600 hors dépôt. Le banc écoute uniquement sur l’adresse IPv4
   Tailscale locale, port 443 par défaut ou 9443 avec --port 9443, TLS 1.3. Vérifier la disponibilité du port,
   le certificat et le DNS depuis le réseau privé. Ne pas lancer en root.
   Ne pas activer de proxy, de redirection, de Serve ni de Funnel.
2. Restreindre les règles Tailscale au seul iPhone autorisé vers ce port
   sur les deux nœuds. Vérifier l’identité dans l’administration du réseau
   et relever localement son ID stable dans la sortie de tailscale status
   --json. Ne pas copier cette sortie dans le rapport. Prévoir un autre
   appareil exclu. Le banc exige le pair iOS désigné en ligne, puis vérifie
   l’adresse de transport et le StableID par tailscale whois à chaque requête.
   Un échec du contrôle refuse la requête.
3. Utiliser un profil macOS de test avec le trousseau déverrouillé et une
   CLI tailscale de confiance. La première création ajoute une clé aléatoire
   au service cortexidentity.web.trial.v1 du trousseau local, par domaine.
   Préparer deux répertoires privés par site hors Git. Aucun mot de passe,
   jeton, cookie ou contenu de clé dans les arguments ou le rapport.
4. Depuis la racine du dépôt avec l’environnement de développement installé,
   renseigner les variables locales ci-dessous avec le nom DNS sans point
   final, l’ID vérifié, les chemins PEM et les chemins des bases à créer.
   Le même exemple s’applique séparément sur A et B.

~~~sh
uv run --offline python -m web.iphone --help
uv run --offline python -m web.iphone \
  --host "$SITE_HOST" --peer "$PHONE_ID" \
  --certificate "$CERT_PATH" --private-key "$TLS_KEY_PATH" \
  --data "$DATA_DIR/site.db" --witness "$WITNESS_DIR/head.db" \
  --create --initial
~~~

Si le compte local ne peut pas réserver 443, ajouter `--port 9443` dès
la création et à chaque reprise. Autoriser uniquement le port retenu dans
les règles réseau. Ouvrir aussitôt dans Safari `https://nom-du-site:9443/`
pour ce choix, ou `https://nom-du-site/` pour 443. Le RP ID reste le nom DNS.
Le registre et les réponses WebAuthn sont liés à l’origine exacte, port inclus.
Conserver deux noms DNS distincts pour A et B. Les cookies sont communs
aux ports du même hôte. Réserver chaque hôte aux services de confiance. Refuser toute alerte TLS. Choisir « Inscrire la première clé »
pendant la fenêtre du banc. Le défi est valable 60 secondes à partir de la demande. Cette inscription est armée une fois
par l’opérateur pour le compte fixture sur le seul appareil approuvé.
Si l’inscription est interrompue après création des bases, redémarrer
avec --initial seul. Après réussite, **retirer les deux options**.
Le banc ne remplace jamais une clé du trousseau existante. En cas de
création partielle, préserver les éléments et diagnostiquer hors ligne.

## Recette et relevé sans identifiants

Une seule consultation chronométrée par lancement. Arrêter avec Ctrl+C.
La boucle cesse d’accepter les requêtes après cinq minutes environ.
En reprise uniquement, ajouter `--minutes 15` pour quinze minutes si une clé
fixture est enregistrée. Les délais de session et de défi restent inchangés.
Vérifier ensuite l’absence d’écoute du banc avec
`lsof -nP -iTCP:443 -iTCP:9443 -sTCP:LISTEN`. La correction fictive revient à sa
version initiale au lancement suivant. Les clés et retraits persistent.

| Étape | Critère | Résultat terrain |
| --- | --- | --- |
| Appareil exclu | Aucune page accessible sur A et B | À relever |
| Connexion à A | B exige sa propre clé. Refuser une assertion puis réessayer | À relever |
| Correction | Annuler, puis accepter une fois. Le second envoi est refusé | À relever |
| Consultation A | Afficher, laisser Safari au premier plan et attendre la révocation programmée après 8 s. Le texte disparaît | 0,08 ms / 532,15 ms dans Chrome |
| Autonomie B | Arrêter A, se connecter à B et refaire la consultation | Serveur … ms / accusé … ms |
| Coupure | Sur un nouveau passage, couper le réseau pendant la vue. Masquage sans résultat positif de révocation | À relever |
| Reprise | Redémarrer sans les deux options. Les sessions anciennes échouent et la clé enregistrée permet une nouvelle connexion | À relever |
| Sortie | Aucune écoute résiduelle, aucun secret dans les journaux, suppression des seules données de test selon la politique locale | À relever |

Le serveur mesure sur une horloge monotone le délai entre le début de la
déconnexion et le refus de résolution, puis le délai jusqu’à réception
de l’accusé unique après vidage du DOM. Ce second temps inclut la sonde,
le navigateur et le réseau. Il ne mesure pas directement les pixels.
Une mesure indisponible ne valide rien. Aucun seuil de délai n’est encore
approuvé. Le choix de Face ID ou d’un autre moyen de vérification reste
local à iOS. Une clé synchronisée ne prouve pas l’identité physique du pair.

Le banc utilise un serveur WSGI de développement séquentiel. Il n’est
pas destiné à la production. Le filtrage réseau, les certificats, les
habilitations du trousseau, les journaux système et les reprises après
sinistre nécessitent une vérification opérationnelle séparée.

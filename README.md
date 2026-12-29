# CortexIdentity 0.16.0

CortexIdentity gère en mémoire les sessions des robots des résidences PL et BE.
Le noyau fonctionne hors ligne. L’option `gateway` ajoute TLS mutuel et WebAuthn. Un seul
processus de confiance partage une instance d’`Authority` entre les appareils.

> **Essais sur données fictives uniquement.** La [recette 0.16.0](docs/recette-0.16.0.md)
> signale deux blocages pour la mise en service PL–BE, le chiffrement du stockage
> actif et la reprise du journal métier. La liaison réelle reste à qualifier.

## Essayer le noyau en local

Avec Git et uv, depuis un répertoire de travail vide, installer les dépendances
verrouillées puis exécuter les tests de session sur données fictives.
La première installation peut nécessiter un accès réseau.

```sh
git clone https://github.com/tmcuh1982/CortexIdentity.git
cd CortexIdentity
uv sync --locked
uv run --offline pytest -q tests/test_identity.py
```

Pour suivre une session pas à pas, reprendre [l’exemple Python](#compatibilité-et-cycle-de-vie)
dans `uv run python`. Il montre comment ouvrir une conversation publique, confirmer
une identité fictive puis interrompre la session. En production, le serveur vérifie
l’identité avant tout appel à `verify`. CortexPolicy décide des droits et le
composant de restitution contrôle le canal de sortie.

## Adaptateur web facultatif

Le [pilote du lot 2](docs/web-pilot.md) fournit une roue Python autonome,
un adaptateur WSGI et un client navigateur. WebAuthn, plusieurs clés et
la récupération par clé de secours sont testés hors ligne. Le [lot 3](docs/iphone-trial.md)
ajoute un registre chiffré facultatif et le banc iPhone via Tailscale.
Réserver le pilote aux données fictives. Le premier [relevé iPhone sur A](docs/iphone-trial.md) est partiel.

### Prototype web autonome

La [recette web](docs/web-security.md) utilise deux sites WSGI fictifs et
un fournisseur simulé. Depuis ce dépôt, exécuter `uv run --offline pytest -q tests/test_web.py`.
Le prototype reste hors de la roue robot et ne lance aucun serveur.

## Guides

| Objectif | Point de départ |
| --- | --- |
| Comprendre les changements de version | [Historique](CHANGELOG.md) |
| Installer les cinq dépôts ensemble | [Profil de livraison](#profil-de-livraison-0160) |
| Raccorder un téléphone ou un robot | [Passerelle et téléphone](#passerelle-et-téléphone) |
| Préparer les essais physiques | [Wireless PL](docs/wireless-pl-0.14.0.md) puis [liaison PL–BE](docs/intersite-0.16.0.md) |
| Vérifier une contribution | [Développement](#développement) |

Les chemins vers `CortexMemory` et `CortexReachy` sont relatifs au document
qui les cite et supposent des dépôts voisins sur le disque.

## Parcours métier et synchronisation

Le [guide de la phase 14](docs/parcours-0.15.0.md) décrit le branchement
facultatif de `Business` sur `ProductionHost`. Après connexion, l’hôte
obtient les opérations avec `host.workflows(conversation)`. Les listes
locales et communes ont des droits distincts. Les messages et les rappels
passent exclusivement par le téléphone. Les préférences et la version de
personnalité sont partagées entre les sites selon la session.

Les résumés de production indiquent le site, la source, la date locale,
le fuseau et la portée. Les ajouts différés sont désactivés par défaut.
Leur préparation exige une session valide et un consentement distinct.
Une coupure ne permet aucune nouvelle écriture.

## Reprise après incident et confidentialité

La [procédure de reprise](docs/reprise-0.13.0.md) décrit les supports,
les clés et la restauration conjointe. Utiliser `integration.recovery.Archives`
avec CortexMemory Vault. Garder les témoins actuels hors des archives.
La restauration exige une purge confirmée et refuse toute révocation encore
en attente. La copie doit dater d’au plus 24 h avant l’incident et la
validation doit aboutir en moins de 4 h. Le planificateur de l’hôte appelle
`maintenance` pour la sauvegarde, la rotation à 30 jours et l’exercice
tous les 90 jours.

**Migration du profil de production.** Passer à `ProductionHost` le paramètre
`privacy=PrivacyControls(...)` de `integration.production`. Les sondes
`independent_storage`, `outbound_blocked`, `cloud_disabled`,
`content_logging_disabled` et `private_cache` contrôlent l’environnement.
`purge_derivatives` confirme la purge des copies secondaires. Sans ces
contrôles, l’ouverture est refusée. Relier la veille et le réveil à
`host.sleep()` et `host.resume()`. Aucune session ne reprend automatiquement.
Les interfaces de simulation et la copie SQLite historique restent disponibles.

### Stockage actif et reprise locale du journal

Avant de créer les fichiers, appeler `privacy.require_storage()`. Pour Memory,
utiliser `with privacy.open_store(path, vault=vault) as store:`. Fournir deux
sondes supplémentaires à `PrivacyControls`. La sonde `encrypted_volume` doit
vérifier le chiffrement des volumes portant les fichiers actifs et temporaires.
La sonde `keys_available` doit confirmer l’accès aux clés requises. Une erreur
ou toute réponse autre que `True` bloque l’ouverture. L’hôte contrôle aussi le
coffre Memory et le journal métier configuré au démarrage, au réveil et lors
des contrôles de disponibilité. Un appel direct à `Store` contourne le contrôle
préalable. SQLite reste lisible sur le volume monté. Ces sondes ne configurent
pas FileVault.

Avec un seul écrivain, conserver les fichiers cachés `.pending` près du
journal. Après une interruption, rouvrir avec la même clé et le témoin courant,
sans `create=True`. Si le journal principal ne correspond plus au témoin,
seule la copie chiffrée portant son empreinte exacte peut être publiée après
validation. En cas de refus, conserver les fichiers et le témoin pour diagnostic.
Une interruption avant validation par le témoin peut laisser une copie orpheline.
Cette reprise locale suppose un témoin durable et ne couvre pas la perte du
volume. Pour une sauvegarde conjointe, fournir le journal à
`Archives.save` et sa clé avec le témoin courant à `Archives.recover`.
Voir la [configuration macOS et la procédure de reprise](docs/reprise-0.13.0.md).
Après toute modification du journal, renouveler la sauvegarde. Une archive
dont le journal est antérieur au témoin est refusée.

## Profil de livraison 0.16.0

Le [profil de livraison](delivery/pyproject.toml) assemble les cinq dépôts
dans un environnement Python 3.14 dédié. Le noyau autonome conserve ses
dépendances et les simulateurs historiques. Les adaptateurs de l’hôte
restent dans `integration/`, hors de la roue Identity.

### Préparer et contrôler les distributions

Placer CortexMemory, CortexPolicy, CortexReachy et CortexMux à côté de
CortexIdentity. Depuis la racine de CortexIdentity, sans `PYTHONPATH` ajouté,
utiliser les commandes suivantes. La synchronisation peut nécessiter un accès
au registre Python pour remplir le cache. Les tests utilisent des données
fictives et des transports simulés. Node est requis pour le client WebAuthn.

```sh
uv sync --project delivery --locked --no-editable
delivery/.venv/bin/python -B -m integration.release
delivery/.venv/bin/python -B -m delivery.check
```

La commande de livraison compare les sources, les modules installés et le
[manifeste](delivery/manifest.json). Elle exécute les tests Identity,
l’intégration, les scénarios 0.11.0 à 0.16.0, les suites Policy, Reachy
et Memory et le client téléphone. Les tests Python ignorés, désélectionnés
ou marqués en échec attendu bloquent la livraison. Le transport HTTP simulé
exerce la façade CortexMux installée. Les tests unitaires propres à Mux
restent dans son environnement de développement.

Le verrou fixe notamment CortexMux 1.4.1, Pydantic 2.14.4, HTTPX 0.29.0
et WebAuthn 2.8.0. Les chemins éditables du verrou assurent la résolution
commune avec Policy et Reachy. Conserver `--no-editable` pour installer les
distributions. Pour une installation d’exécution séparée, utiliser un autre
`UV_PROJECT_ENVIRONMENT` et ajouter `--no-dev`. Conserver les adaptateurs,
le manifeste et `delivery/uv.lock` avec l’hôte.

Après modification des sources, reconstruire les distributions locales
avec `--reinstall` si nécessaire. Examiner la sortie de
`delivery/.venv/bin/python -B -m integration.release --candidate` avant tout
remplacement du manifeste. Le démarrage contrôle les versions, les chemins
de chargement, le verrou et les empreintes SHA-256 des fichiers Python
Cortex et des adaptateurs sélectionnés. Protéger ces fichiers côté hôte.
Le manifeste ne porte pas de signature et ne couvre pas les pilotes ou les
données non Python. Ce contrôle suppose un environnement de confiance.

### Ouvrir une conversation

Utiliser [ProductionHost](integration/production.py) dans le processus
de confiance, avec une seule instance par autorité. La
[recette exécutable](integration/recette_0120.py) illustre le raccordement.

1. Fournir `GatewayAuthority`, les instances de Memory et Policy, le retrait
   réseau `withdraw`, le modèle local épinglé, le nom de l’administrateur et
   un `PrivateChannel`. Ce dernier vérifie la disponibilité du service et du
   destinataire, soumet le défi WebAuthn, applique la politique privée et
   remet la note au téléphone du titulaire. Ne jamais utiliser un haut-parleur
   comme destination privée. Le constructeur raccorde la cible `station`
   et les cibles supplémentaires avant la première session. Ne pas initialiser
   un autre raccordement en parallèle. Si un registre existant attend une
   liste différente de cibles, maintenir le service fermé et reprendre les
   invalidations avec sa configuration d’origine avant migration contrôlée.
2. Appeler `host.open(device, memory_key, controls=..., local_consent=...,
   accept_peer=..., speak=...)`. L’hôte prépare la station à l’arrêt,
   vérifie le canal privé et le catalogue Ollama local sans envoyer de note,
   puis obtient le pair TLS auprès du transport et contrôle la station.
   Un refus exige une nouvelle ouverture. La clé Memory reste côté serveur.
3. Ne transmettre au dialogue que les opérations de la conversation.
   `login` demande une preuve téléphonique. `summary` passe par la route
   locale fixée. `read_private` exige l’identifiant et la révision exacte.
   `close` arrête la station. Les rappels de restitution sont choisis par
   l’hôte. Aucun modèle libre, accès direct à Reachy ou ordre administratif
   ne figure dans cette interface. Ne jamais exposer les objets Python
   ni effectuer de résolution libre d’attributs depuis une requête.
4. Réserver `host.revoke_device(console=..., target=...)` à l’administration.
   La console doit avoir une session de l’administrateur configuré.
   Une nouvelle confirmation WebAuthn lie l’action à la cible exacte.
   Les autres opérations administratives restent hors du dialogue et
   de cette interface. Garder l’autorité brute et les services de provisionnement
   dans le périmètre de confiance.

Ce profil fournit le raccordement logiciel. Il ne lance aucun serveur,
ne déploie aucune règle réseau et ne vaut pas qualification du matériel.

## Qualification du premier robot et de la liaison PL–BE

**PL et PL–BE restent non qualifiés sur le terrain.** Suivre le [protocole Wireless PL](docs/wireless-pl-0.14.0.md)
avant toute ouverture intersite. La [procédure PL–BE](docs/qualification-0.11.0.md)
décrit les manipulations terrain. Le [protocole signé 0.16.0](docs/intersite-0.16.0.md)
distingue l’avis d’achat après essai du client BE et l’ouverture après
répétition sur les deux robots avec contre-signature du propriétaire.

`python -m cortexidentity.intersite --template pilot` produit le formulaire
intersite. Les résultats d’une simulation ne valident aucune étape terrain.
La commande vérifie les dossiers sans contacter de service ni modifier les droits.

Les résumés de production reconnaissent aussi des questions françaises ciblées
sur le lieu, l’heure et la couleur. La sélection exige une seule note autorisée
avec le sujet et le prédicat attendus. La recherche littérale reste disponible
pour les autres formulations.

Pour le premier Wireless, utiliser `ProductionHost(wireless=station, ...)`
avec une instance de `cortexidentity.bench.WirelessStation`. Elle fournit
les contrôles et le retrait réseau. Omettre les paramètres directs `withdraw`
et `controls` pour ce parcours. L’hôte vérifie le site PL, la pièce, le
certificat provisionné et le manifeste. La station exige un relevé matériel
après chaque arrêt et refuse une configuration modifiée, un changement
de démarrage ou un accès réseau inattendu.

La commande `python -m cortexidentity.wireless` du profil de livraison prépare
et vérifie un dossier signé pour T05, T06, T13, T14, T15 et T17. Le formulaire
déclaratif historique ci-dessous reste un précontrôle. Seul le dossier PL
avec les pièces expurgées et l’approbation du responsable est recevable pour
la décision de terrain. Le [simulateur lié à CortexReachy](integration/simulate_pl.py)
permet de vérifier le raccordement logiciel sans pilote réel.

### Raccordement de la station

Dans le processus de confiance synchrone, importer `Controls` et
`StationFleet` depuis `cortexidentity.station`. Avant la première connexion,
créer `fleet = StationFleet(withdraw)` et appeler
`auth.bind_revocations(memory, policy, extra={"station": fleet})` en conservant
les autres cibles éventuelles. Reprendre les mêmes noms après redémarrage.
Le service `withdraw(device)` doit retirer l’accès réseau même sans station
en mémoire et retourner exactement `True` après confirmation. Toute absence
d’accusé laisse une révocation à reprendre avec `auth.retry_revocations()`.

1. Avant capture, fournir les huit fonctions sans argument de `Controls`.
   Les six premières arrêtent micro, caméra, mouvements et voix, purgent les
   tampons et ferment le transport. Elles doivent être répétables et confirmer
   chaque action par `True`. Les deux dernières vérifient à nouveau les
   commandes physiques et la disponibilité du réseau autorisé.
2. Appeler `station = fleet.prepare(device.name, controls)` au démarrage.
   Cette opération impose les six arrêts. Après consentement physique local
   et vérification de la liaison, appeler `station.arm(local_consent=True)`,
   puis passer `station=station` au constructeur de `GatewayRobot` avec le
   pair TLS. Sans station, le parcours historique reste destiné au banc de test.
3. Relier directement l’arrêt physique, le changement de locuteur, la veille
   et les pertes de liaison à `station.stop()`. L’hôte doit aussi contrôler
   `station.check()` avant chaque capture ou action locale. Les vérifications
   de la passerelle sont coopératives. Elles ne remplacent ni un arrêt
   matériel indépendant ni la surveillance des événements entre deux appels.
4. Une fermeture termine la station. Préparer une nouvelle station, une
   nouvelle connexion et une nouvelle authentification pour reprendre.
   Si une coupure échoue, maintenir le matériel isolé et réessayer l’arrêt.

### Procès-verbal hors ligne

Depuis un répertoire privé hors Git avec CortexIdentity installé, générer
puis remplir les fichiers selon la procédure. Évaluer PL avant tout essai BE.

```sh
python -m cortexidentity.qualification --template PL > pl.json
python -m cortexidentity.qualification < pl.json
python -m cortexidentity.qualification --template PL-BE > liaison.json
python -m cortexidentity.qualification < liaison.json
```

Le contrôle renvoie 0 pour un relevé de terrain conforme, 1 pour un échec
ou une simulation, 2 pour un relevé invalide ou incomplet. Les fichiers
vierges sont volontairement incomplets. La commande ne contacte aucun service
et ne donne aucun droit. Elle vérifie les valeurs déclarées uniquement.

## Résumé domestique isolé

Dans le processus de confiance synchrone, appeler
`integration.household.summarize(robot, query, scope, model, emit)` avec un
`LinkedRobot` ou un `GatewayRobot` authentifié. L’adaptateur est hors de la roue
et nécessite CortexMux, HTTPX et les dépôts voisins. L’hôte fournit
`cortexidentity.household.LocalModel(tag=nom_versionné, digest=empreinte)`
à partir de sa configuration approuvée. Le tag doit comprendre une version
explicite et l’empreinte doit contenir 64 caractères hexadécimaux minuscules.
Ne jamais accepter ce choix, le canal de restitution ou des chemins depuis
le dialogue. Réserver `respond` et ses fonctions libres aux simulations.

- La requête de recherche reste dans CortexMemory. Seuls les textes de douze
  notes au maximum, dans une seule portée `home` ou `shared`, peuvent partir
  vers le modèle. La limite est de 2 048 caractères par note. Un dépassement
  interrompt le résumé. La politique vérifie aussi le site d’origine.
- Le modèle peut sélectionner jusqu’à trois indices distincts. L’hôte relit
  les versions avant l’envoi, au retour et avant de prononcer chaque extrait
  avec sa provenance. Il ne restitue aucun texte généré. Utiliser une sortie
  immédiate en texte brut sans interpréteur, outil ou file différée.
- Chaque appel repart de la mémoire autorisée. Aucune reprise d’historique,
  de résumé libre, de cache conversationnel ou d’état du fournisseur.
  Une recherche vide ne produit aucune sortie. Une panne produit uniquement
  « Résumé local indisponible. » si le contexte reste autorisé. En cas de
  refus, interrompre le tour. Ne pas journaliser entrées, sorties ou exceptions.

### Fournisseur et profil Hermes

Chaque tour crée une façade CortexMux sans fournisseurs automatiques. Le seul
client interroge `http://127.0.0.1:11434/api/tags`, vérifie le tag et son
empreinte, puis autorise au plus un POST à `/api/generate`. Les proxys
d’environnement, redirections et replis sont désactivés. Le client demande
`keep_alive=0`. L’exploitant doit dédier le serveur Ollama au foyer, désactiver
ses services cloud, interdire les sorties réseau et contrôler ses journaux,
caches et modèles. Le client ne peut attester ni le binaire derrière la boucle
locale ni la purge de ses données. Une révocation arrête les sorties suivantes
sans effacer les données déjà transmises.

Sans option Hermes, la consigne est fixe. Avec
`hermes=(chemin_application, préfixe_python)` (deux `Path`), le chargeur
`load_soul_md` de Hermes lit cette seule consigne dans un processus macOS
éphémère. Le bac à sable refuse par défaut les accès, dont le réseau et la
lecture d’un témoin extérieur. Seuls des répertoires applicatifs et Python
de confiance, exempts de données privées, doivent être fournis. Le processus
ne reçoit ni recherches ni notes. L’hôte exige une correspondance exacte de
la consigne et interrompt le résumé si le contrôle échoue. Aucun agent complet,
historique, apprentissage, outil, extension ou sous-agent n’est requis.
La qualification porte sur ce composant avec Python 3.11 et les dépendances
dans `venv/lib/python3.11/site-packages` de l’application. Elle ne qualifie
pas un profil personnel ni un agent généraliste.

### Recette hors ligne T07 et T13

Avec le profil de livraison Python 3.14 installé, exécuter les
tests de la façade réelle avec transport HTTP fictif. Le second contrôle
utilise une installation macOS de Hermes et un préfixe Python 3.11 dédiés.
Il échoue si le système interdit l’installation du bac à sable.

```sh
delivery/.venv/bin/python -B -m pytest -q integration/test_household.py
PYTHONPATH=src .venv/bin/python -B -m integration.check_hermes "$HERMES_APP" "$PYTHON311_PREFIX"
```

## Révocation coordonnée

Pour raccorder les services, le processus de confiance appelle
`auth.bind_revocations(memory, policy)` avant de servir la première requête.
Cette interface est disponible sur `ProvisionedAuthority`, `PhoneAuthority`
et `GatewayAuthority`. `LinkedRobot` la raccorde automatiquement. Les deux
robots partagent les mêmes instances. Une autorité autonome sans raccordement
conserve le comportement local historique.

| Appel du serveur | Effet avec services raccordés |
|---|---|
| `auth.revoke_device(device)` | Ferme définitivement l’identité matérielle, annule ses sessions et preuves, puis demande à Memory de retirer la clé, les files et les projections. Les droits de la personne sur l’autre appareil restent inchangés. |
| `auth.revoke(person)` | Annule toutes ses sessions et preuves, y compris les appairages en cours. Retire ses droits dans Memory et Policy. Une nouvelle identification reste possible après confirmation des services. Les droits doivent être reconfigurés séparément. |
| `auth.suspend_person(person)` | Applique les mêmes invalidations et interdit l’identification jusqu’à `resume_person`. La reprise ne rétablit aucun droit. |
| `auth.revoke_passkey(person)` | Sur la passerelle, ajoute à la suspension le retrait de l’inscription WebAuthn du trousseau. |

Utiliser un seul de ces points d’entrée pour chaque décision. Éviter de doubler
l’appel avec l’ancien orchestrateur de Policy. La suspension temporaire d’un
appareil, un changement de site et une rotation de clé restent des opérations
distinctes de la révocation définitive. L’hôte doit coordonner ces changements
de configuration et fermer les anciennes sessions des services concernés.

### Files supplémentaires et accusés

Si l’hôte gère des files de notifications, des tâches ou des transports,
les déclarer au premier raccordement, par exemple avec
`auth.bind_revocations(memory, policy, extra={"notifications": queue})`.
Chaque service supplémentaire implémente `revoke_device(device)` et
`revoke_person(person)`. Les noms sont stables et opaques. Les noms `memory`,
`policy` et `passkeys` sont réservés. Le serveur fixe un délai aux appels
externes. Chaque méthode est synchrone et renvoie `None` uniquement après
purge effective. Tout autre résultat ou exception laisse le travail en attente.

La fermeture locale précède les appels externes. Le verrou d’identité est
libéré pendant ces appels. Les autres services sont sollicités même si l’un
échoue. Les tâches contrôlées par `SessionGuard` s’arrêtent au prochain contrôle.
L’hôte doit revalider la session avant chaque sortie, y compris dans une file
indépendante. Ne pas exposer directement `Service.speak` au robot. Une file
injoignable peut conserver un fragment jusqu’à la reprise. Aucun composant
ne peut retirer du son déjà joué.

### Reprise après incident

1. Utiliser `RegistryStore` pour garantir la reprise après arrêt. Le registre
   et son témoin couvrent ensemble l’état local, les noms de services et
   les invalidations en attente. Un ancien magasin 0.7 sans ces champs
   démarre en mode autonome jusqu’au premier raccordement. Les instantanés
   JSON et les simulations sans magasin ne conservent pas le travail en attente.
2. En cas de `RevocationPending`, garder les sorties concernées fermées.
   Consulter `auth.pending_revocations` dans le processus de confiance. Appeler
   `auth.retry_revocations()` après rétablissement du service. Le pilote
   n’exécute pas de tâche de fond. Une tentative concurrente peut aussi
   signaler une révocation en cours. Ne pas journaliser les identifiants
   personnels ni les erreurs brutes des services.
3. Après redémarrage, raccorder les mêmes services nommés avant toute
   ouverture. `bind_revocations` reprend les invalidations non acquittées.
   Les sessions restent bloquées pendant cette récupération. Une panne entre
   l’effet externe et son accusé durable peut répéter cet effet. Les opérations
   des services doivent donc pouvoir être rejouées sans danger.
4. Si `StorageError` est levée, arrêter le service et suivre la procédure de
   reprise du registre. Vérifier les décisions non acquittées avant réouverture.
   L’audit d’une décision locale ne suffit pas à confirmer la purge externe.

Pour rejouer le [scénario transversal T06 et T14](integration/recette_070.py)
depuis CortexIdentity avec les environnements voisins installés, utiliser la
commande suivante. Le fournisseur fictif de CortexMux est le seul enregistré.

```sh
PYTHONPATH=src:../CortexMemory/src:../CortexPolicy/src:../CortexReachy/src:../CortexMux/src:../CortexMux:.. ../CortexMux/.venv/bin/python -B -m integration.recette_070
```

## Passerelle et téléphone

Installer avec `uv sync --locked --extra gateway`. Les imports historiques
restent utilisables sans cette option. Le serveur de confiance importe
`GatewayAuthority` et `server_context` depuis `cortexidentity.gateway`,
puis `Passkeys` et `MacKeychain` depuis `cortexidentity.passkeys`.
Le [test complet](tests/test_gateway.py) montre le parcours avec des
certificats éphémères, une signature ES256 et deux extrémités TLS en mémoire.

### Entrée des robots

1. Préparer une autorité de certification dédiée aux robots, un certificat
   client distinct par appareil et une clé privée conservée sur chaque robot.
   La passerelle utilise un certificat serveur et sa clé PEM chiffrée. Placer
   son mot de passe dans le trousseau macOS du compte de service, sous le
   service `local.cortexidentity.v1`, compte `tls-server-key`. Ne pas passer
   le secret en argument de commande. Employer un registre durable et un
   témoin propres à cette passerelle, séparés des simulations.
2. Construire `vault = MacKeychain()` puis
   `context = server_context(ca=ca, certificate=cert, encrypted_key=key, vault=vault)`
   avec trois chemins `Path`. Le serveur utilise directement ce contexte pour
   accepter les robots en TLS 1.3 avec certificat client obligatoire. Ne pas
   modifier le contexte après création. Le client valide le certificat et le
   nom du serveur. Aucun port n’est ouvert par la bibliothèque.
3. Construire `provider = Passkeys(host, vault)` avec le nom DNS exact du
   service téléphonique, puis
   `auth = GatewayAuthority(context=context, provider=provider, store=store)`.
   Utiliser une seule instance du fournisseur par domaine et trousseau.
   Provisionner chaque appareil avec `provision_device`. Sa référence de clé
   est l’empreinte SHA-256 du certificat client DER, en 64 caractères
   hexadécimaux minuscules, vérifiée lors du provisionnement administratif.
4. Appeler `auth.connect(peer, device, observed_site)` après la négociation.
   `peer` est le transport serveur TLS directement accepté. Refuser toute
   identité provenant d’un en-tête ou du corps HTTP. Garder le jeton côté
   serveur. Au début de chaque requête du robot, appeler
   `auth.resolve_peer(peer, device, token)`. Le contrôle vérifie également
   l’expiration du certificat et l’état du registre sur une connexion existante.
   Les méthodes internes de session, dont `resolve`, ne constituent pas une
   interface réseau. Les raccourcis `start` et `verify` sont refusés.
5. Pour une perte, révoquer l’appareil avec `revoke_device`, fermer ses
   connexions côté passerelle et révoquer son accès au réseau. Vérifier
   l’accusé de CortexMemory. Pour un renouvellement, utiliser `rotate_key` avec la nouvelle
   empreinte et rouvrir une session publique. L’ancienne empreinte reste retirée.

### Entrée du téléphone

Servir [le module navigateur](integration/passkeys.mjs) sur une page HTTPS de
premier niveau, sur une entrée distincte de celle des robots. L’origine attendue
est exactement `https://<host>` sur le port standard. Le serveur conserve la
demande et sa liaison à la session. Protéger la page et les échanges contre
les requêtes intersites. Ne jamais journaliser les options ou les réponses.

- **Inscription administrative.** Après contrôle indépendant de la personne
  inscrite au registre, appeler `provider.begin_enrollment(person)`. Envoyer
  les options JSON au navigateur. Lors du geste explicite de la personne,
  appeler `usePasskey(optionsJSON, "enroll")`, puis transmettre le résultat à
  `provider.finish_enrollment(person, response)` depuis le serveur de confiance.
  La demande est à usage unique et expire après 60 secondes. Le serveur fixe
  la personne. Ne pas proposer d’inscription libre par nom.
- **Identification et confirmation.** Conserver côté serveur le `Challenge`
  issu de `begin_pairing` ou `begin_confirmation`. Afficher au téléphone
  l’appareil, le site et, le cas échéant, l’action, la ressource et le
  destinataire vérifiés. Après acceptation, utiliser les options JSON de
  `provider.options(request)` avec `usePasskey(optionsJSON, "approve")`.
  Passer la réponse à `auth.exchange(device, token, request.code, response)`.
  Terminer avec `finish_pairing` ou `consume_confirmation` selon le parcours.
  Conserver les contrôles de politique et de restitution décrits ci-dessous.
- **Stockage et perte.** Une clé d’accès par personne. Le trousseau conserve
  l’identifiant, la clé publique, la référence utilisateur aléatoire et le
  compteur sous `credentials:<host>`. La clé privée WebAuthn reste gérée par
  l’authentificateur. `auth.revoke_passkey(person)` suspend la personne avant
  de supprimer son inscription. En cas d’échec du trousseau, maintenir la
  suspension, réessayer la suppression et contrôler la nouvelle inscription
  avant toute réactivation. Refuser l’accès sur erreur, sans repli simulé.

La vérification utilise [py_webauthn](https://duo-labs.github.io/py_webauthn/authentication.html)
avec présence et vérification de l’utilisateur obligatoires. Le module navigateur
utilise les conversions JSON de [WebAuthn](https://www.w3.org/TR/webauthn-3/).
Un navigateur incompatible doit refuser le parcours. La vérification ne prouve
pas que la clé d’accès est limitée à un téléphone physique particulier.

### Parcours intégré avec CortexReachy et CortexMemory

[L’adaptateur GatewayRobot](integration/gateway.py) appartient au serveur
de confiance. Il étend `LinkedRobot` et utilise le transport TLS accepté
pour chaque contrôle. Ces deux adaptateurs restent dans le dépôt, hors du
paquet installé. Ils nécessitent la version de CortexMemory qui fournit
`Service.session_binding(request)` et `Service.start(..., expires_at=...)`.
Mettre à jour la copie de CortexMemory utilisée par le serveur avant de
lancer les adaptateurs. Les appels antérieurs à `Service.start` restent valides.

1. Provisionner le même appareil et le même site dans les deux services.
   Conserver la clé retournée par `memory.provision(device)` côté serveur.
   L’identité du robot sur le réseau est vérifiée par certificat. Configurer
   les droits avec `configure_resident` et enregistrer la personne dans
   Identity. L’inscription WebAuthn relève du serveur de confiance.
2. Après négociation TLS, construire
   `GatewayRobot(device, memory_key, auth, policy, memory, peer=peer)`.
   Créer un adaptateur par connexion acceptée et le fermer par `close()`
   à la déconnexion. Ne jamais exposer directement ses méthodes administratives.
   `reset()` revient au public. La fermeture tardive d’une ancienne tâche
   préserve le jeton de la conversation qui l’a remplacée.
3. Appeler `robot.login(person, approve)`. Le rappel privé
   `approve(challenge, options_json)` présente au téléphone l’action exacte,
   utilise le module navigateur et retourne la réponse WebAuthn sérialisée.
   Seule la personne vérifiée par Identity est transmise à `memory.elevate`.
   Les chemins d’identification simulée sont refusés sur `GatewayRobot`.
4. Pour une réponse domestique, `robot.respond(query, scope, model, emit)`
   vérifie la liaison au transport, l’appareil, le site, la personne et la
   politique avant la lecture, l’appel du modèle et chaque fragment de sortie.
5. Pour une lecture privée, appeler
   `robot.read_private(key, version, approve=approve, authorize=authorize, available=available, deliver=deliver)`.
   Utiliser l’UUID du souvenir et sa version exacte. Le serveur injecte
   une décision privée explicite `authorize(principal, operation)`, une sonde
   `available()` et la fonction `deliver(memory)` du téléphone validé.
   L’opération `read_private` lie la référence `<uuid_hex>_<version>` au
   titulaire et au canal téléphone. La preuve est consommée avant la lecture
   protégée de CortexMemory. L’adaptateur contrôle à nouveau le titulaire,
   la révision, le canal disponible, la décision, la session et le délai
   avant remise. Après consommation, tout échec exige une nouvelle approbation.
   Le souvenir ne passe ni dans le modèle ni dans la voix.

L’ouverture publique fixe un plafond UTC pour Memory à partir du temps
monotone restant dans Identity. La rotation liée à l’appairage des deux
adaptateurs conserve ce plafond via `preserve_deadline=True`. La première
expiration ou divergence constatée ferme les deux contextes. Les horloges
restent distinctes. Les appels autonomes à `finish_pairing` conservent le
comportement historique par défaut. Le serveur doit maintenir le contrôle
jusqu’à la sortie physique si la livraison est différée.

Le [test intégré](integration/test_gateway_robot.py) exerce deux certificats,
des signatures WebAuthn, les règles de foyer et une lecture privée SQLite
en mémoire de test. La fonction de remise y remplace le téléphone physique.

### Qualification avant mise en service

Les tests hors ligne n’utilisent ni le trousseau du poste, ni un réseau, ni un
robot réel. Lancer aussi `node --test integration/passkeys.test.mjs` pour le
client avec navigateur simulé. L’hôte doit fournir les routes HTTPS, la gestion
des connexions et le canal privé. Le simulateur `LinkedRobot` reste distinct.

Pour les essais autorisés sur matériel, vérifier l’accès du compte de service
au trousseau et son refus lorsqu’il est verrouillé, puis l’inscription et
l’approbation sur téléphone. Tester les deux sites, le refus intersite, le
changement de locuteur, la révocation depuis le serveur sur connexion ouverte
et après reconnexion, puis le redémarrage. Vérifier séparément la coupure de
l’accès réseau. Conserver un procès-verbal sans secrets. En cas d’échec, couper
les entrées domestiques, révoquer les accès et conserver le registre courant.

## Contrôles pendant une tâche

Le serveur crée un `SessionGuard` par tâche protégée avec le jeton d’origine.
La fonction `allowed` reçoit un `Principal` fraîchement résolu. Elle vérifie
l’accord de la politique et la concordance avec la session mémoire. Seul
`True` autorise la suite. Les contrôles externes s’exécutent hors du verrou
de l’autorité, avec une seconde résolution au retour.

- `stream(read, model, emit)` contrôle la session avant lecture, avant envoi
  du contexte filtré au modèle et avant chaque fragment émis. Le modèle reçoit
  les seules données autorisées, sans jeton ni objet d’administration.
- `check()` permet au traitement de vérifier sa validité entre deux étapes.
  `cancel()` arrête la tâche seule. Un refus est définitif pour cette tâche.
  Recréer une session pour la même personne ne réactive aucun travail antérieur.
- `deliver_phone` exige une politique privée explicite, un téléphone disponible
  et une preuve liée à l’opération. Un téléphone absent au premier contrôle
  laisse la preuve utilisable jusqu’à son échéance. Après consommation, un
  échec impose une nouvelle confirmation. Aucun repli vocal.
- L’arrêt est coopératif. Une fonction externe déjà lancée doit contrôler
  elle-même ses points d’arrêt. Aucun contrôle ne peut retirer un fragment
  déjà remis. Une file externe doit revérifier la session au moment de jouer
  chaque fragment et supprimer les entrées invalidées.

### Simulation avec les dépôts voisins

[L’adaptateur LinkedRobot](integration/reachy.py) étend le simulateur
CortexReachy. Il reste dans ce dépôt, hors du paquet installé, pour éviter
une dépendance circulaire. Le robot historique reste disponible sans changement.
Le [scénario à deux sites](integration/test_reachy.py) montre le provisionnement
avec la même clé fictive dans les deux services et `configure_resident` pour
les droits. Depuis la racine de CortexIdentity, avec les environnements voisins
déjà installés, lancer séparément les tests d’intégration hors ligne.

```sh
delivery/.venv/bin/python -B -m pytest -q integration
```

1. `reset()` ferme les anciens contextes et démarre les deux sessions publiques.
   `pair(person, phone)` utilise la preuve téléphonique avant de transmettre à
   CortexMemory la personne résolue par CortexIdentity. Si l’élévation échoue,
   les deux sessions sont fermées. `simulate_phone(person)` est interdit ici.
2. `respond` utilise `recall` pour les portées foyer et commune. Les contrôles
   portent sur le robot, le site, la personne, la session mémoire d’origine
   et les droits CortexPolicy. La méthode publique `Service.session_binding`
   fournit un instantané vérifié sans exposer de clé ni de jeton.
3. Utiliser `reset()` au changement de locuteur et `revoke_person()` pour la
   révocation coordonnée dans les trois services. Utiliser `auth.revoke_device`
   pour retirer un seul robot.
4. `confirm_phone` et `deliver_phone` simulent la remise privée par une fonction
   du serveur. CortexPolicy ne donne aucun droit de lecture vocale privée.
   L’hôte fournit séparément la décision privée sur la ressource et le
   destinataire. Les tests utilisent une référence fictive, sans agenda réel.

Les appels CortexMemory et CortexReachy restent séquentiels, avec deux
conversations entrelacées. La concurrence entre threads est testée séparément
sur le noyau d’identité. Les scénarios T03, T05, T06, T09, T12 et T17 couvrent
ce périmètre simulé. Le matériel et les transports réels restent à qualifier.

## Appairage et confirmation sur téléphone simulé

Choisir `PhoneAuthority` pour les scénarios avec validation téléphonique. Cette
variante reprend le registre et refuse systématiquement `verify`. Les appels à
`SimulatedPhone.approve` représentent des gestes explicites sur le téléphone
fictif. Les réserver au banc de test, hors du dialogue et des outils du modèle.

```python
from cortexidentity import Operation, PhoneAuthority, SimulatedPhone

phone = SimulatedPhone("demo")
auth = PhoneAuthority(provider=phone, simulated_keys={"ref-pl": "fictive-pl"})
auth.provision_device("robot-pl", "PL", "salon", "ref-pl")
auth.register_person("demo")
public = auth.start("robot-pl", key="fictive-pl")

pair = auth.begin_pairing("robot-pl", public, "demo")
response = phone.approve(pair)
proof = auth.exchange("robot-pl", public, pair.code, response)
token = auth.finish_pairing("robot-pl", public, proof)
assert auth.resolve("robot-pl", token).person == "demo"

# Le serveur construit cette intention à partir de références opaques.
op = Operation(action="read", resource="event_1", recipient="demo", channel="phone")
request = auth.begin_confirmation("robot-pl", token, op)
response = phone.approve(request)
proof = auth.exchange("robot-pl", token, request.code, response)
auth.consume_confirmation("robot-pl", token, proof, op)
```

1. Le serveur transmet au téléphone la demande liée au robot et au site.
   Le code aléatoire opaque est destiné à un transfert simulé. Le code seul
   ne prouve aucune identité. L’appairage est limité à la session courante.
2. Le fournisseur de confiance implémente `PhoneProvider.validate(request,
   response)`. Il vérifie la réponse pour la demande exacte et renvoie la
   personne vérifiée ou `None`. Le simulateur représente un téléphone associé
   à une personne et ne conserve que sa dernière approbation en attente.
3. `exchange` revérifie la session et la demande au retour du fournisseur.
   La preuve est à usage unique. Code, réponse et preuve partagent la même
   échéance, au plus 60 secondes depuis la demande et au plus tard à la fin
   de la session. `finish_pairing` remplace le jeton public.
4. La confirmation exige une session identifiée et lie la personne, la session,
   le robot, l’action, la ressource, le destinataire et le canal téléphone.
   Utiliser une référence distincte pour chaque contenu ou version à valider.
   `consume_confirmation` réussit une seule fois ou lève `PermissionError`
   pour une preuve invalide. Les données mal formées sont rejetées par Pydantic.
5. Une nouvelle demande remplace la précédente sur le même robot. Interruption,
   clôture, changement de site, suspension et révocation invalident les preuves
   concernées, y compris celles en attente sur une session publique.

Le serveur doit refuser l’opération en cas d’erreur du fournisseur. Il doit
vérifier les droits avec CortexPolicy avant tout accès et au moment de la
restitution, puis consommer la confirmation immédiatement avant l’effet
sensible. CortexIdentity ne lit aucune donnée privée et ne livre aucun contenu.
La consommation est atomique dans cette instance, sans transaction avec la
livraison externe. Les codes, réponses et preuves restent hors du registre
et des journaux. Aucun téléphone réel ni clé d’accès réelle n’est utilisé.

## Simulation avec registre

Utiliser `ProvisionedAuthority` pour simuler une identité déjà vérifiée par le serveur. Son registre est vide
par défaut. Seul le serveur de confiance provisionne les appareils et inscrit
les personnes. Les clés de cet exemple sont fictives.

```python
from cortexidentity import ProvisionedAuthority, RegistrySnapshot

keys = {"ref-pl": "fictive-pl", "ref-be": "fictive-be"}
auth = ProvisionedAuthority(simulated_keys=keys)
auth.provision_device("robot-pl", "PL", "salon", "ref-pl")
auth.provision_device("robot-be", "BE", "bureau", "ref-be")
auth.register_person("demo")
public = auth.start("robot-pl", key="fictive-pl")
# Le serveur a déjà vérifié l’identité de la personne fictive.
token = auth.verify("robot-pl", public, "demo")
assert auth.resolve("robot-pl", token).site == "PL"
auth.suspend_person("demo")
auth.revoke_device("robot-be")

data = auth.snapshot().model_dump_json()
snapshot = RegistrySnapshot.model_validate_json(data)
restored = ProvisionedAuthority(simulated_keys=keys, snapshot=snapshot)
```

- `start(device, site=None, *, key=...)` refuse tout appareil inconnu,
  suspendu ou révoqué et toute clé absente ou incorrecte. Les clés fictives
  sont distinctes. Chaque référence est réservée à un seul appareil.
- Le registre détermine le site et le fuseau (`Europe/Warsaw` pour PL,
  `Europe/Brussels` pour BE). Après authentification de l’appareil, un site
  annoncé différent suspend l’appareil et invalide sa session.
- Pour un déménagement, appeler `suspend_device(device)` puis, après contrôle
  administratif, `confirm_site(device, site, room)`. La confirmation réactive
  l’appareil et exige une nouvelle session. Chaque changement incrémente la
  version de configuration. `revoke_device(device)` est définitif dans ce
  registre. Une réinstallation exige un nouvel identifiant et une nouvelle clé.
- `verify` exige une personne inscrite et active. `suspend_person(person)`
  ferme toutes ses sessions et interdit les nouvelles identifications jusqu’à
  `resume_person(person)`. Les rôles et appartenances restent dans CortexPolicy.

### Instantanés de simulation

`RegistrySnapshot` version 1 contient les appareils, leurs références de clé,
leurs états et versions, ainsi que les personnes et leurs états. Il exclut les
clés, les sessions et les jetons. Réserver ces données au serveur de confiance.
Valider le dernier instantané fiable et fournir séparément les clés au démarrage.
Une clé indisponible bloque l’appareil concerné. En cas de registre invalide,
refuser le démarrage provisionné sans basculer vers le mode historique.

L’instantané JSON seul ne garantit pas la fraîcheur des révocations et ne
contient pas les références de clés retirées par rotation. Le réserver aux
simulations en mémoire. Pour reprendre après un arrêt, utiliser le registre
ci-dessous. Ne jamais combiner `snapshot=` et `store=`.

## Registre durable et reprise

`ProvisionedAuthority` et `PhoneAuthority` acceptent un `RegistryStore` facultatif.
Sans ce paramètre, les simulations existantes restent entièrement en mémoire.
Le serveur conserve les clés fictives hors du registre. Il fournit à chaque
ouverture le même lien entre référence et clé. Une référence ne doit jamais
désigner une autre clé. Utiliser uniquement des identifiants techniques opaques.

```python
from pathlib import Path
from tempfile import TemporaryDirectory
from cortexidentity import ProvisionedAuthority, RegistryStore

with TemporaryDirectory() as folder:
    root = Path(folder)
    main, witness = root / "registry.db", root / "witness.db"
    keys = {"ref1": "fictive-1", "ref2": "fictive-2"}
    with RegistryStore(main, witness, create=True) as store:
        auth = ProvisionedAuthority(simulated_keys=keys, store=store)
        auth.provision_device("robot", "PL", "salon", "ref1")
        auth.register_person("demo")
        auth.rotate_key("robot", "ref2")
        auth.suspend_person("demo")
        store.backup(root / "backup.db")

    with RegistryStore(root / "backup.db", witness) as store:
        auth = ProvisionedAuthority(simulated_keys={"ref2": "fictive-2"}, store=store)
        public = auth.start("robot", key="fictive-2")
        assert not auth.resolve("robot", public).authenticated
        assert auth.snapshot().persons[0].status == "suspended"
```

### Démarrage et sauvegarde

- Réserver `create=True` au premier provisionnement sur deux chemins neufs.
  Le serveur ouvre les fichiers SQLite en accès exclusif et lie le magasin
  à une seule autorité. Fermer le magasin avant de le rouvrir. Aucun partage
  réseau de ces fichiers. Utiliser un répertoire privé hors Git.
- Chaque changement du registre est enregistré avant le retour de l’appel,
  y compris une suspension déclenchée par un site incohérent. Seuls les états
  administratifs et les références sont persistés avec l’audit. Les sessions,
  codes, réponses et preuves disparaissent au redémarrage. Ouvrir une nouvelle
  session publique puis refaire l’appairage.
- Le témoin SQLite contient l’empreinte SHA-256 de la révision et du registre.
  Le protéger sur un support indépendant, hors du périmètre restauré. L’exemple
  utilise un seul répertoire temporaire pour les tests. Restaurer les deux
  fichiers à la même date ancienne contournerait le contrôle. Cette empreinte
  ne protège pas contre un administrateur capable de modifier les deux fichiers.
- Appeler `store.backup(destination)` vers un fichier neuf après tout changement
  administratif et au moins quotidiennement. La copie SQLite cohérente contient
  l’audit. Conserver les sauvegardes chiffrées hors du Mac, au plus 30 jours.
  La planification, le chiffrement et la purge des copies restent à la charge
  de l’exploitation. Les fichiers de simulation sont en clair.

### Reprise et incidents

1. Arrêter les traitements domestiques. Essayer une copie isolée de la dernière
   sauvegarde avec le témoin courant, sans `create=True`. Une version antérieure
   à la dernière modification du registre est refusée, même si sa structure est
   valide. Le témoin ne contrôle pas les lignes d’audit.
2. En cas de `StorageError`, ne pas acquitter le changement demandé. L’autorité
   qui échoue à écrire se bloque. Une panne entre la validation du témoin et
   celle du registre empêche la réouverture. Si aucune copie ne concorde, garder
   les accès fermés et reconstruire sous contrôle administratif depuis les
   décisions vérifiées, avec de nouvelles clés. Ne pas supprimer le témoin
   pour forcer la reprise. Vérifier toute révocation interrompue.
3. Vérifier les suspensions, les révocations, les sites et les références
   retirées avant reprise. Tester le refus des anciens jetons, puis le démarrage
   public. Refaire cet exercice avant lancement et chaque trimestre.
4. En cas de perte, couper l’accès réseau, appeler `revoke_device`, vérifier
   la purge dans CortexMemory, retirer la clé du fournisseur et sauvegarder.
   Examiner l’audit. Une réinstallation exige un autre identifiant, une nouvelle
   référence et une nouvelle clé dans les deux services.
5. Pour une rotation planifiée, précharger une nouvelle référence et appeler
   `rotate_key(device, key_ref)`. La session et les preuves sont invalidées,
   la suspension éventuelle reste active et l’ancienne référence est retirée
   définitivement du registre durable. Synchroniser CortexMemory avant remise
   en service et retirer l’ancienne clé du fournisseur. Le simulateur ne gère
   aucun trousseau réel.

### Audit technique

La table `audit` du fichier principal contient un UUID par événement, l’heure
UTC, l’identifiant d’appareil connu ou une valeur nulle, le nom de l’opération,
la décision et un motif générique. Elle couvre le démarrage et les décisions
d’identité prises sous verrou. Elle ne contient ni identifiant de personne,
ni paramètres libres, ni contenu de demande. Le registre lui-même contient
les identifiants administratifs. Les événements de 30 jours ou plus sont
supprimés au démarrage et à chaque écriture. Examiner une copie protégée
hors ligne. Les décisions de CortexPolicy et la livraison externe relèvent
de leurs services respectifs.

## Compatibilité et cycle de vie

`Authority()` conserve le contrat 0.2.0 des simulations CortexReachy existantes.
Dans ce mode, le serveur garantit seul l’identité, le site et l’éligibilité des
personnes. Les contrôles du registre nécessitent
`ProvisionedAuthority` ou sa spécialisation `PhoneAuthority` et la transmission de la clé fictive à chaque ouverture.

```python
from cortexidentity import Authority

auth = Authority()
public = auth.start("robot-pl", "PL")
# Le serveur de confiance a déjà vérifié la personne fictive.
token = auth.verify("robot-pl", public, "demo")
principal = auth.resolve("robot-pl", token)
assert principal.authenticated
public = auth.interrupt("robot-pl")
assert not auth.resolve("robot-pl", public).authenticated
auth.end("robot-pl")
```

- `start(device, site)` ouvre chaque conversation en mode public. Le serveur
  doit avoir authentifié l’appareil et validé son site. Une nouvelle ouverture
  invalide le jeton précédent de cet appareil.
- `verify(device, token, verified_person)` accepte uniquement une session
  publique active. Après vérification externe de la personne, la rotation
  invalide le jeton public. Aucune affirmation vocale ne vaut preuve.
- Une session publique dure au plus 300 secondes sur horloge monotone.
  La session expire dès la borne atteinte. Une lecture ne prolonge rien.
- `resolve(device, token)` refuse par `PermissionError` les sessions inconnues,
  expirées ou remplacées et les jetons d’un autre appareil. Le serveur doit
  conserver le jeton d’origine de chaque tâche et le vérifier à nouveau avant
  lecture, transmission au modèle et restitution. Un `Principal` déjà obtenu
  est un instantané immuable. Sa propriété `authenticated` indique uniquement
  la présence d’une identité vérifiée et ne figure pas dans la sérialisation.
- En cas de doute, d’interruption ou de changement de locuteur, le serveur
  arrête les sorties et tâches en attente et appelle `interrupt(device)`.
  Cette opération remplace une session active par une session publique sur le
  même site. Si la session est absente ou expirée, elle lève `PermissionError`.
  Refuser toute opération privilégiée et repasser par `start` avec la clé en mode provisionné après validation
  de l’appareil et du site.
- `end(device)` ferme la session de façon idempotente. `revoke(person)` ferme
  toutes les sessions courantes de cette personne, y compris sur l’autre site.
  Une nouvelle authentification externe reste possible.

## Frontières et limites

Les transitions locales sont sérialisées au sein d’une même instance.
Les services externes confirment séparément leurs invalidations.
Le verrou ne couvre ni les opérations des autres services ni plusieurs processus.
Un redémarrage perd toutes les sessions. La bibliothèque ne recueille aucune
donnée biométrique et ne commande pas directement les files externes.

Réserver les opérations administratives au serveur de confiance. Ne jamais
exposer ces opérations ou les jetons au modèle. Ne journaliser ni secrets ni
souvenirs. Refuser par défaut si la session ou les droits sont invérifiables.
CortexPolicy décide des droits. Le composant de restitution contrôle le canal
et interrompt les sorties. Le site décrit l’appareil uniquement.

## Développement

Conserver les dépôts voisins sous leur nom d’origine. Utiliser Python 3.14.
Consulter [AGENTS.md](AGENTS.md) et le
cahier des charges (`../CortexMemory/docs/cahier-des-charges.md`).

```sh
uv sync --locked
uv run pytest
uv run mypy src
uv run ruff check .
uv run ruff format --check .
```

## Proposer un changement

[Demander une évolution ou signaler un bug](https://github.com/tmcuh1982/CortexIdentity/issues/new/choose) ne nécessite aucun fork. Pour proposer du code, consultez le [guide de contribution](CONTRIBUTING.md) et la [feuille de route](ROADMAP.md). Le projet reste sous [licence MIT](LICENSE).

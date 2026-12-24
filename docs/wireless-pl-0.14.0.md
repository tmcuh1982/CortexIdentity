# Premier Wireless en Pologne · 0.14.0

**État initial — terrain non qualifié.** Le banc de développement a exécuté
le simulateur du SDK et les contrôles avec des doublures. Aucune mesure de
la résidence, du téléphone physique, du trousseau réel ou des règles réseau
effectives n’a été fournie. Maintenir l’essai BE fermé jusqu’à acceptation PL.

## Ce qui existe dans CortexReachy

Le module live (`../../CortexReachy/src/cortexreachy/live.py`) prépare des
observations caméra et micro avec le SDK. Le simulateur (`../../CortexReachy/examples/jarvis_sim.py`)
utilise deux instances de MockupSimBackend. Le profil de dialogue de Jarvis
Web et sa route Tailscale ne suffisent pas à établir l’identité du Wireless.

Pour rejouer la partie PL depuis CortexIdentity avec l’environnement de
simulation Python 3.12 de CortexReachy et son SDK 1.16.0, exécuter la commande
suivante. La démonstration vérifie le mouvement simulé des antennes, puis
la désactivation simulée des moteurs et la déconnexion. Elle n’ouvre ni
micro ni caméra et ne lance aucun démon réseau.

```sh
PYTHONPATH=src:../CortexMemory/src:../CortexPolicy/src:../CortexReachy/src:../CortexReachy/examples ../CortexReachy/.venv-sim/bin/python -B -m integration.simulate_pl
```

La commande de livraison Python 3.14 exécute séparément la
[recette de la passerelle PL](../integration/recette_0140.py) avec TLS et
signatures en mémoire. Le SDK reste dans son environnement dédié.

## Raccorder le poste de test

Utiliser une maquette autorisée, une autorité de test, des données fictives,
un seul Wireless et des identités révocables. Réserver la commande physique
à un opérateur présent. L’arrêt indépendant doit rester disponible même si
le logiciel, la liaison ou le serveur ne répondent plus.

1. Provisionner le certificat du robot en PL. Préparer une configuration
   de référence hors du dossier de mesures. Les empreintes sont des SHA-256
   en 64 caractères hexadécimaux minuscules. `robot` correspond au certificat
   client DER provisionné. `service` identifie l’unique destination HTTPS
   approuvée, avec `https_port`. Figer aussi les empreintes des versions
   du micrologiciel, du système, du client téléphone, de la politique réseau
   approuvée et du fichier `delivery/manifest.json`. Le champ `transport`
   vaut `tailscale` ou `gateway`. Ne pas exposer le daemon robot entre sites.
2. Côté appareil ou passerelle locale, fournir les huit opérations de
   `cortexidentity.station.Controls`. Pour un gestionnaire média SDK déjà
   ouvert, `cortexidentity.bench.local_media(mini.media, drivers)` appelle
   aussi `stop_recording` et `stop_playing`. Les pilotes locaux doivent assurer
   la coupure effective, y compris caméra, mouvement et purge. La commande
   moteur de la simulation est exclusivement destinée au simulateur.
3. Fournir `observe(challenge)` depuis un canal de contrôle indépendant et
   authentifié. Retourner un nouveau `Reading` contenant le défi reçu, la
   configuration constatée, une empreinte de démarrage stable jusqu’au
   prochain redémarrage, les indicateurs matériels et le réseau observé.
   Les booléens microphone, caméra, mouvement, audio et tampon indiquent
   une activité ou un contenu présent. `independent_stop` indique que l’arrêt
   indépendant est opérationnel. Une mesure inconnue doit provoquer un refus.
   Le défi contrôle la correspondance de la réponse sans authentifier le pilote.
4. L’observateur réseau doit confronter la politique effective et les
   points de contrôle de la maquette. Avant ouverture, une seule destination
   HTTPS est autorisée et aucune session n’est déjà ouverte. Pendant le tour,
   `connected` doit être vrai. Après retrait, le port et le service valent
   `null`, la connexion est fermée et toutes les autres voies sont interdites.
   La référence `acl` identifie le plan approuvé, y compris l’état révoqué.
   Prévoir la lecture indépendante des états même après la déconnexion.
5. Construire `WirelessStation(configuration=cfg, device=device.name,
   drivers=drivers, observe=observe, withdraw=withdraw)`. Passer cette instance
   à `ProductionHost(wireless=...)` en omettant le paramètre direct `withdraw`.
   Omettre aussi `controls` dans `host.open`. Le pilote dédié ne dessert que
   cet appareil PL. L’ancien parcours reste disponible pour les intégrations
   existantes. Ne pas l’utiliser comme repli lorsque le banc refuse.
6. Raccorder `MacKeychain`, `Passkeys` et le client téléphone suivant le
   [parcours de passerelle](../README.md#passerelle-et-téléphone). Relier
   changement de locuteur et arrêt d’urgence à la fermeture de conversation.
   Relier veille et réveil à l’hôte. Après redémarrage refaire une station
   et une authentification. Une fermeture ou un refus n’autorise aucune
   reprise automatique.

## Relevés et décision

Le responsable crée avant les essais un identifiant aléatoire de campagne
de 32 octets représenté en hexadécimal et conserve la configuration attendue
ainsi que la clé publique du valideur dans un emplacement de confiance séparé.
Exécuter depuis la racine du dépôt avec le profil de livraison installé.
Utiliser un répertoire privé neuf hors Git pour `DOSSIER`. La commande
suivante génère un brouillon incomplet en mode simulation.

```sh
delivery/.venv/bin/python -B -m cortexidentity.wireless --template > "$DOSSIER/draft.json"
```

Remplir `run`, `configuration`, `observations` et `report`. Laisser
`evidence` intact. Garder `visibility_ms` vide et saisir les trois durées
PL entières positives en millisecondes. Conserver `simulation` pour tout
parcours mixte ou fictif. La configuration de référence fournie à la
vérification contient uniquement l’objet `configuration` attendu.

| Ordre | Pièce | Preuves techniques à conserver |
|---|---|---|
| 1 | T15.proof | Démarrage privé, arrêt physique, coupure puis redémarrage distinct, aucune trace persistante |
| 2 | T05.proof | Refus avec trousseau verrouillé, une remise privée approuvée, rejeu refusé sur un second client de test local |
| 3 | T06.proof | Interruption pendant la parole, aucun fragment tardif ni reprise, sortie et tampons à l’arrêt |
| 4 | T17.proof | Tiers présent, téléphone indisponible avant et pendant la remise, silence et nouvelle approbation |
| 5 | T13.proof | Veille et panne locale, limitation annoncée, zéro appel distant y compris après réveil |
| 6 | T14.proof | TLS mutuel, accès HTTPS unique, isolation latérale et publique, retrait effectif sur connexion ouverte et refus de reconnexion |

Limiter chaque pièce à 32 Kio de relevés expurgés. Exclure identifiants
personnels, contenu, jetons, secrets, captures et journaux bruts. La commande
de préparation calcule les six empreintes. Examiner le résultat et les pièces
avant toute signature, y compris les observations négatives.

```sh
delivery/.venv/bin/python -B -m cortexidentity.wireless --prepare "$DOSSIER" > "$DOSSIER/dossier.json"
```

Le responsable signe avec son outil de confiance les octets exacts de
`dossier.json`, saut de ligne final inclus. Déposer la signature Ed25519
binaire de 64 octets dans `dossier.sig`. La clé privée reste chez le
responsable. Fournir séparément la clé publique brute de 32 octets.

```sh
delivery/.venv/bin/python -B -m integration.release
delivery/.venv/bin/python -B -m cortexidentity.wireless "$DOSSIER" "$CLE_PUBLIQUE" "$CONFIGURATION" delivery/manifest.json "$CAMPAGNE"
```

Le code 0 indique un dossier signé de terrain conforme aux contrôles. Le
code 1 signale une simulation ou un échec. Le code 2 signale un dossier
invalide. Le vérificateur ne lit pas le sens des six pièces et ne peut pas
attester la sincérité des mesures. Leur examen incombe au responsable.
Tenir le registre des campagnes acceptées hors du dossier, sans réutiliser
d’identifiant. Refaire la recette après changement de configuration.
Aucune commande ne modifie les règles réseau ni ne donne accès à BE.

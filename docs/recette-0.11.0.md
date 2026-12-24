# Recette globale de CortexIdentity 0.11.0

18 décembre 2026 · Cahier des charges 0.1 (`../../CortexMemory/docs/cahier-des-charges.md`) · [Recette antérieure](recette-0.7.0.md)

**Décision proposée — poursuivre les essais isolés et maintenir la mise en service fermée.**
Aucune fuite des marqueurs contrôlés, confusion de site ou remise interdite
observée dans les scénarios exécutés. Aucun essai physique, réseau réel ou
fournisseur en ligne. Les critères de lancement ne sont donc pas démontrés
sur le système déployé. Ce rapport ne vaut pas procès-verbal de terrain.

## Périmètre et preuves

Python 3.14, données fictives, TLS en mémoire, authentificateur logiciel,
transports et commandes matérielles simulés. Le scénario historique utilise
un propriétaire, deux résidents et le mode public. La nouvelle recette utilise
le même résident habilité aux deux sites et deux connexions distinctes.

| Ensemble | Version des sources | Résultat |
|---|---|---|
| CortexIdentity | 0.11.0 | 133 tests, mypy et Ruff conformes |
| CortexMemory | 0.1.0.dev0 | 94 tests |
| CortexPolicy | 0.1.0.dev0 | 402 tests, dont le contrat v1 |
| CortexReachy | 0.1.0.dev0 | 21 tests |
| Intégration de CortexIdentity | 0.11.0 | 55 tests dans la suite commune, 4 contrôles supplémentaires explicites |
| CortexMux | 1.4.1 | 826 tests unitaires avec backend Agg |
| Client téléphone | passkeys.mjs | 1 test Node, navigateur simulé |
| Hermes | chargeur de consigne, Python 3.11 | Contrôle macOS réussi, témoin extérieur inaccessible et consigne exacte |

Les 478 tests du lancement commun incluent les 402 de Policy et les 21 de
Reachy, aussi rejoués dans leurs environnements propres. Le chargeur Hermes
utilise un profil temporaire. Aucun agent complet, historique personnel,
agenda réel, trousseau de production ou accès aux résidences.

**Écart de reproductibilité constaté.** CortexMux déclare 1.4.1 dans les
sources et au chargement, mais 1.1.0 dans les métadonnées de son environnement.
Pydantic vaut 2.14.3 dans ce dernier et 2.14.4 dans les quatre autres.
Le lancement commun avec Policy en tête charge 2.14.4. Les essais ne certifient
donc pas une distribution unique installable. Plusieurs dépôts n’ont pas de
révision Git disponible. Conserver les empreintes des distributions avant
toute qualification reproductible.

### Mesures et contrôles ajoutés

- [Scénario historique](../integration/recette_070.py) — 100 écritures PL et
  relectures BE sur 100, p95 local de 2,98 ms. La file reste bloquée après
  révocation par Identity. L’écart transversal T06/T14 de la 0.7.0 ne se
  reproduit plus avec le raccordement actuel.
- [Scénario passerelle](../integration/recette_0110.py) — 100/100, p95 de
  3,22 ms au premier passage. Temps de création et relecture dans le même
  processus, après appairage, hors synthèse, transport intersite et inférence.
  Le 95e temps trié doit rester inférieur à 5 000 ms sur 100 opérations
  connectées réelles. **Seuil intersite non mesuré.**
- 30/30 recherches exactes suivies d’une sélection sourcée par CortexMux
  avec réponse Ollama simulée. La recherche inconnue ne déclenche aucun appel
  ni sortie. Le faux fournisseur choisit l’unique note présentée. Le seuil
  de 27/30 réponses exactes et sourcées à des questions naturelles et le
  refus des inconnues restent à mesurer sur le modèle choisi.
- Trois interruptions au retour du POST simulé, avant restitution. La perte
  réseau BE, la révocation de BE et la révocation de la personne bloquent
  toutes le résumé et la file BE. PL reste utilisable dans les deux premiers
  cas et perd les droits du résident dans le troisième. Le contrôle porte sur
  la prochaine restitution, sans garantie d’effacement des données déjà émises.

## Matrice de conformité

Chaque ligne distingue ce qui est vérifié de ce qui manque. Les scénarios
du pilote Memory (`../../CortexMemory/docs/recette.md`) ne sont pas tous
exposés par [GatewayRobot](../integration/gateway.py).

| Réf. | Preuve hors ligne | Écart ou validation restante |
|---|---|---|
| T01 | Profil et site cohérents dans Pilot | Annonce de version, voix et gestes réels sur les deux appareils |
| T02 | Révision identique dans Memory et extraits PL vers BE | Le format de recall et summarize affiche texte, site et source. Date et portée ne sont pas restituées explicitement |
| T03 | Refus identique dans les scénarios invité, agenda factice | Paraphrases, absence d’indices indirects, notifications et agenda réel déconnecté |
| T04 | Confirmation et isolement de la liste PL simulés | Reformulation de la portée et de la durée, dialogue vocal et opérations spécifiques aux listes |
| T05 | TLS, signature WebAuthn, révision exacte et refus du rejeu interappareil | Téléphone, navigateur, trousseau et transport privé en exploitation |
| T06 | Arrêt entre fragments, purge demandée, aucune reprise de la station | Mesurer l’arrêt effectif du haut-parleur et la vidange du pilote |
| T07 | Marqueurs absents des requêtes vérifiées, reprise par relecture et consigne isolée | Qualifier serveur local, journaux et caches. Maintenir outils, extensions et délégations désactivés |
| T08 | Conflit et déduplication dans Memory | Rejouer sur l’API déployée après perte d’accusé et redémarrage |
| T09 | Coupure et révocations simulées, ancien contexte fermé | Reconnexion réelle et traitement des révocations avant dépôts différés chiffrés |
| T10 | Remise unique et accusé privés en simulation | Confirmation d’arrivée et remise de bout en bout via la passerelle |
| T11 | Témoins, refus de reprises incohérentes, projections et suppression testés séparément | Restauration conjointe incluant résumés, caches, retraits réseau et anciennes sauvegardes |
| T12 | Deux sessions distinctes et droits par résident | Dialogues simultanés avec langues et destinataires différents sous charge réelle |
| T13 | Pannes simulées, aucun repli sur la route domestique | Mise en veille et observation des sorties réseau du serveur Ollama lui-même |
| T14 | Certificat, fermeture, retrait simulé et reprise après accusé absent | Vérifier les règles effectives, l’absence d’exposition publique et latérale et le retrait sur connexion ouverte |
| T15 | Arrêt initial, consentement, arrêt irréversible du tour et reprise privée simulés | Coupure physique indépendante, redémarrage, caméra, mouvements et absence de traces |
| T16 | Passage à l’heure d’hiver, heure inexistante et doublons dans Pilot | Planification durable, redémarrage et changement de site réel |
| T17 | Perte de disponibilité et arrêt pendant l’approbation sans voix privée | Remise différée avec nouvelle preuve sur téléphone réel en présence d’un tiers |
| T18 | Publication et retour arrière dans Pilot | Authentification forte de l’administrateur, convergence et vérification des versions sur les deux corps |

## Plan de correction priorisé

### Phase 11 · P0 · Figer le parcours autorisé et les versions

**Responsables proposés — Identity, hôte, Policy et Mux.** Aligner source,
distribution et dépendances, conserver un manifeste des cinq dépôts et rendre
obligatoires les contrôles d’intégration dans le profil de livraison.
Le constructeur de la passerelle accepte encore une station absente pour
le banc historique. Le modèle libre de respond reste disponible. Fournir
une fabrique de production exigeant station, cible de retrait réseau, TLS,
canal privé et route locale configurés. Conserver les API simulées séparément.
Tester le refus au démarrage si un élément manque. Couvrir aussi les chemins
hérités de Reachy et l’autorisation administrative forte. La présence de
ces API de test ne prouve pas qu’elles sont exposées sur le réseau.

### Phase 12 · P0 · Prouver la reprise et la confidentialité globale

**Responsables proposés — exploitation, Identity, Memory et Mux.** Séparer
physiquement le témoin du registre Identity et les copies chiffrées. Le
[modèle de stockage](../README.md) dépend de cette séparation. Restaurer
ensemble les services après suppression et révocation, rejouer les accusés
manquants avant service et vérifier l’absence des marqueurs dans tous les
supports secondaires. Mesurer perte maximale de 24 h et rétablissement sous
4 h, vérifier purge à 30 jours et programmer une reprise trimestrielle.
Contrôler le serveur local dédié sans sortie distante, y compris au réveil.
Critère de sortie — aucune réactivation, aucune trace privée interdite et
aucun repli. Maintenir l’accès fermé en cas d’incertitude.

### Phase 13 · P0 · Qualifier le premier Wireless en PL

**Responsables proposés — exploitation, passerelle et Reachy.** Raccorder
les pilotes physiques, le vrai téléphone, le trousseau et les règles réseau.
Exécuter la [procédure PL](qualification-0.11.0.md) sur maquette autorisée.
Exiger T05, T06, T13, T14, T15 et T17, sans fuite ni contrôle d’accès manqué.
La commande qualification évalue des déclarations. Associer au relevé la
configuration testée, les preuves techniques expurgées et la validation du
responsable. Aucun essai BE avant acceptation PL.

### Phase 14 · P1 · Compléter les parcours métier

**Responsables proposés — Memory, Policy et Reachy.** Compléter la provenance
T02 avec date, fuseau et portée. Relier les listes, messages, arrivées,
rappels et préférences au parcours authentifié. Conserver les dépôts différés
désactivés tant que consentement, chiffrement, expiration à 24 h et
déduplication ne sont pas validés. Tester T04, T08–T10, T16 et T18 après
redémarrage, changement de site et perte d’accusé.

### Phase 15 · P1 · Décider de l’ouverture intersite

**Responsables proposés — responsable de recette et exploitation.** Sur un
client BE de test autorisé, rejouer T01–T18, les dialogues concurrents et les
coupures. Mesurer le p95, la transcription, le traitement et la synthèse
séparément. Vérifier 30 questions naturelles et un jeu d’inconnues. Exiger
zéro fuite, 100 % des contrôles d’accès, aucune invention et les seuils
précédents avant décision d’achat. Répéter sur les deux robots avant
ouverture aux habitants avec validation du propriétaire.

## Reproduction hors ligne

Depuis CortexIdentity avec les environnements voisins installés. Conserver
l’ordre des chemins pour le contrat de Policy. Les scénarios explicites
utilisent des environnements distincts pour éviter l’ambiguïté des modules
de tests. Vérifier que les quatre contrôles de la nouvelle recette sont
exécutés sans saut de dépendance.

```sh
set -e
export UV_NO_CACHE=1 UV_OFFLINE=1 UV_NO_SYNC=1 PYTHONDONTWRITEBYTECODE=1
uv run pytest
uv run mypy src
uv run ruff check .
uv run ruff format --check .
node --test integration/passkeys.test.mjs
(cd ../CortexMemory && .venv/bin/python -B -m pytest -q -p no:cacheprovider --tb=short)
PYTHONPATH=src:../CortexMemory/src:../CortexPolicy/src:../CortexReachy/src:../CortexMux/src:../CortexMux:.. ../CortexMux/.venv/bin/python -B -m integration.recette_070
PYTHONPATH=src:../CortexMemory/src:../CortexPolicy/src:../CortexReachy/src:../CortexMux/src:../CortexPolicy/.venv/lib/python3.14/site-packages:../CortexMux/.venv/lib/python3.14/site-packages PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 .venv/bin/python -B -m pytest -q -p no:cacheprovider ../CortexReachy/tests ../CortexPolicy/tests integration --tb=short
PYTHONPATH=src:../CortexMemory/src:../CortexPolicy/src:../CortexReachy/src:../CortexMux/src:../CortexPolicy/.venv/lib/python3.14/site-packages:../CortexMux/.venv/lib/python3.14/site-packages PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 .venv/bin/python -B -m pytest -q -p no:cacheprovider -s integration/recette_0110.py --tb=short
(cd ../CortexMux && MPLBACKEND=Agg .venv/bin/python -B -m pytest -q -p no:cacheprovider tests/unit)
```

Le contrôle Hermes se rejoue séparément sur macOS avec les chemins applicatifs
de confiance du [README](../README.md#recette-hors-ligne-t07-et-t13).

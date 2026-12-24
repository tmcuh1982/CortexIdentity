# Recette de CortexIdentity 0.7.0 · 18 décembre 2026

**Décision proposée — maintenir le pilote hors ligne.** Une file de parole de
CortexMemory reste utilisable après la seule révocation d’un robot dans
CortexIdentity. Le parcours protégé de LinkedRobot refuse bien de continuer.
La propagation à toutes les sorties doit être garantie avant mise en service.

Référentiel Reachy à deux résidences (`../../CortexMemory/docs/cahier-des-charges.md`),
version 0.1. Recette sur les sources locales du jour, non figées par un commit
commun. Aucun accès aux profils personnels, à un agenda réel, au réseau des
résidences, au matériel ou au trousseau du poste. Aucun changement de code
applicatif. Les résultats décrivent les parcours exercés.

## Résultats reproductibles

| Suite | Version locale | Résultat |
|---|---|---:|
| CortexIdentity | 0.7.0 | 95 |
| Adaptateur LinkedRobot | dépôt Identity | 12 |
| CortexPolicy | 0.1.0.dev0 | 309 |
| CortexReachy | 0.1.0.dev0 | 21 |
| CortexMemory | 0.1.0.dev0 | 92 |
| CortexMux, tests unitaires | 1.4.1 | 826 |
| Client JavaScript, navigateur simulé | dépôt Identity | 1 |

Les 1 355 tests Python et le test JavaScript réussissent. Les 342 tests
Policy, Reachy et LinkedRobot ont aussi été exécutés ensemble en imposant les
sources des quatre dépôts via PYTHONPATH. Ils ne sont comptés qu’une fois.
mypy et les deux contrôles Ruff passent dans Identity. Le moteur graphique
macOS a interrompu le premier essai Mux. La suite intégrale des tests unitaires
a réussi avec Agg. Les essais de fournisseurs réels sont exclus.

**La recette supplémentaire à cinq dépôts échoue.** Elle est séparée des suites
ci-dessus. [Le script](../integration/recette_070.py) utilise deux sites, un
propriétaire, deux résidents aux droits distincts et une session publique. Il
emploie SQLite temporaire, le registre durable, des téléphones simulés et la
façade CortexMux avec un seul fournisseur fictif. Il n’ouvre aucun port.

- 100 écritures communes PL suivies de lectures BE, 100 sources et sites
  corrects, recherche inconnue vide. Le 95e percentile vaut **1,74 ms**
  pour le parcours local écriture et relecture. Le pilote Memory seul a mesuré
  **0,277 ms** lors de sa propre exécution. Les périmètres diffèrent.
- La note du foyer contenant un faux ordre arrive dans la requête du fournisseur.
  Le marqueur privé placé chez le propriétaire et la résidente, les clés
  simulées et les deux jetons contrôlés en sont absents. Aucune apparition
  du marqueur dans la réponse fictive ou le fichier principal du registre.
  La réponse du fournisseur est fixe. Ce test ne mesure pas l’obéissance d’un
  modèle aux instructions d’une note.
- Deux éléments de parole du foyer PL sont mis en file. Après
  `auth.revoke_device("PL")`, la méthode `respond` refuse avant l’appel du
  modèle. En revanche, `Service.speak` appelé par l’hôte avec la demande
  mémoire initiale retourne encore un fragment. Après `service.revoke_device("PL")`,
  la même demande est refusée. Le robot BE reste opérationnel. Aucun son n’a
  été émis et aucune lecture de souvenir privé n’a été observée.

Cette observation concerne une révocation partielle dans le processus de
confiance. Elle ne démontre ni accès distant ni fuite de données personnelles.
[Identity](../src/cortexidentity/provisioned.py) et
Memory (`../../CortexMemory/src/cortexmemory/service.py`) disposent de deux cycles
de révocation indépendants. La procédure manuelle du README demande déjà les
deux appels. Le défaut d’intégration est l’absence de garantie que les deux
ont abouti avant la sortie suivante, notamment si l’hôte est interrompu.

## Couverture du cahier des charges

Les tests Memory (`../../CortexMemory/docs/recette.md`) associés à T01–T18
réussissent tous dans leur périmètre simulé. Les contrôles suivants indiquent
ce qui reste à établir pour le système complet.

| Réf. | Preuve obtenue hors ligne | Écart ou validation restante |
|---|---|---|
| T01 | Profils, site et voix configurée dans Pilot | Vérifier les versions réellement chargées et la synthèse des deux corps |
| T02 | Faits communs PL vers BE, provenance et filtrage | Relire un souvenir privé autorisé sur deux téléphones validés, avec date et sans historique brut |
| T03 | Réponse fixe et zéro appel à l’agenda fictif côté robot | Paraphrases, temps de réponse et indices indirects en dialogue réel |
| T04 | Dépôt confirmé et isolation des listes locales | Dialogue vocal complet, gestion des ambiguïtés et confirmation avant écriture |
| T05 | Preuve unique entre robots, signatures WebAuthn et TLS en mémoire | Relier la preuve réelle à la remise privée effective et au bon destinataire |
| T06 | Interruption par fragment dans SessionGuard | **Échec transversal** de la purge après révocation Identity seule, arrêt du son à qualifier |
| T07 | Filtrage SQL, historique, projections et requête Mux observée | Inspecter Hermes isolé, résumés, reprise, outils et sous-agents avec marqueurs |
| T08 | Révisions concurrentes et répétitions idempotentes en stockage | Rejouer les pertes d’accusés via la passerelle |
| T09 | Coupure et refus après reconnexion simulés | Tester les dépôts différés chiffrés, leur expiration et la priorité des révocations |
| T10 | Remise unique et accusé sur téléphone simulé | Confirmation explicite d’arrivée et remise intersite réelle |
| T11 | Suppressions et projections après restauration simulée | Restaurer ensemble les services sur support indépendant, vérifier caches et résumés |
| T12 | Deux threads sur Identity, deux robots entrelacés dans le simulateur | Deux dialogues simultanés de bout en bout avec langues et destinataires distincts |
| T13 | Panne locale simulée dans Pilot, fournisseur fictif unique dans Mux | Vérifier la configuration déployée sans repli distant, y compris après veille du Mac |
| T14 | Certificat et jeton refusés après révocation, routes Memory limitées | **Échec transversal** de révocation partielle, segmentation réseau et fermeture des connexions à valider |
| T15 | Écriture bloquée en mode privé et sessions perdues au redémarrage | Réappliquer le mode avant toute capture, tester micro, caméra, mouvements et traces |
| T16 | Changement d’heure et site vérifiés dans Pilot | Persister les rappels et vérifier la déduplication après redémarrage |
| T17 | Téléphone absent, preuve non consommée avant disponibilité initiale, aucun repli vocal | Tester la perte du téléphone pendant la remise et la reprise avec nouvelle preuve si nécessaire |
| T18 | Publication et restauration simulées, souvenir inchangé | Confirmation forte administrateur et convergence des deux robots |

Les 30 recherches littérales du pilote Memory ont retrouvé les sources prévues.
Le seuil de 27 réponses exactes et sourcées sur 30 questions en langage naturel
et le p95 intersite connecté inférieur à cinq secondes restent non mesurés.
Le critère de 100 % des contrôles d’accès ne peut pas être signé.

## Plan de correction par ordre de passage

| Priorité | Responsables et correction | Condition de clôture |
|---|---|---|
| P0.1 | Hôte, Identity, Memory et Reachy. Centraliser la révocation par appareil et par personne. Marquer immédiatement l’accès fermé, invalider sessions, preuves, tâches, files, projections et notifications, puis recueillir les accusés. Reprendre les invalidations inachevées avant réouverture. | Aucun fragment après révocation, même entre deux appels ou après panne. Test négatif pour chaque service indisponible. BE inchangé si seul PL est révoqué. |
| P0.2 | Identity, Reachy et passerelle. Relier le transport TLS et le téléphone WebAuthn à une session mémoire dérivée côté serveur. Exposer un contrôle public de concordance dans Memory. Aligner les échéances sur la plus courte et n’exposer aucune méthode administrative. | T05, T06, T09, T14 et T17 passent dans une chaîne unique, y compris après rotation et sur connexion ouverte. |
| P0.3 | Hôte, Policy et Memory. Lier la décision privée au titulaire, à la révision exacte, au destinataire et au canal. Contrôler à nouveau à la remise. | Changement de contenu, destinataire, appareil, droits ou disponibilité pendant l’action entraîne un refus sans annonce publique. |
| P0.4 | Hermes foyer et Mux. Qualifier une instance isolée, restreindre les routes aux fournisseurs locaux et tracer uniquement les décisions techniques. | Aucun marqueur interdit dans les requêtes, outils, résumés, sorties, journaux ou caches. Aucun appel distant pendant les pannes. |
| P1.1 | Exploitation et Identity. Séparer et protéger le témoin, chiffrer les copies, tester le trousseau et restaurer l’ensemble des services. | Ancienne sauvegarde refusée ou réconciliée avant service. Aucune réactivation. Perte maximale de 24 h et reprise sous 4 h démontrées. |
| P1.2 | Réseau et matériel. Qualifier les règles réseau, l’arrêt physique, le mode privé au démarrage et le téléphone réel sur le premier robot. | T06, T14, T15 et T17 réussissent sur matériel avant ouverture intersite. |
| P1.3 | Memory et Reachy. Finaliser rappels, arrivée, dépôts différés, personnalisation et retour arrière. | T09, T10, T12, T16 et T18 rejoués après panne et changement de site. |
| P2 | Responsable de recette. Figer les versions et relancer la matrice sur les deux sites. | Satisfaire les seuils de confidentialité, de qualité et de latence avant le second achat. |

Deux interfaces expliquent la priorité P0.2. [LinkedRobot](../integration/reachy.py)
ouvre une session avec une clé fictive et appelle la méthode interne
`Service._verify`. [GatewayAuthority](../src/cortexidentity/gateway.py) refuse
`start` et exige `connect` avec un transport TLS. Les deux parcours ont été
testés séparément. La session Memory conserve son échéance publique lors de
l’élévation, tandis qu’Identity renouvelle les cinq minutes. Le premier refus
doit fermer les deux contextes. Pour P0.3, la remise actuelle utilise une
fonction d’autorisation fournie par l’hôte et une référence fictive.

## Rejouer depuis CortexIdentity

Utiliser les environnements locaux déjà installés, y compris les dépendances
de développement. La dernière commande retourne 1 tant que la file reste
accessible après la révocation isolée. Ne jamais utiliser de données réelles.

```sh
export UV_OFFLINE=1 UV_NO_SYNC=1 UV_NO_CACHE=1 PYTHONDONTWRITEBYTECODE=1
export PYTEST_ADDOPTS="-p no:cacheprovider --tb=short"
uv run pytest -q
uv run mypy src
uv run ruff check .
uv run ruff format --check .
node --test integration/passkeys.test.mjs
(cd ../CortexMemory && .venv/bin/python scripts/recette.py)
(cd ../CortexMux && MPLBACKEND=Agg .venv/bin/python -m pytest -q tests/unit)
export PYTHONPATH=src:../CortexMemory/src:../CortexPolicy/src:../CortexReachy/src
../CortexReachy/.venv/bin/python -m pytest -q ../CortexReachy/tests ../CortexPolicy/tests integration
PYTHONPATH="$PYTHONPATH:../CortexMux/src:../CortexMux:.." ../CortexMux/.venv/bin/python -B -m integration.recette_070
```

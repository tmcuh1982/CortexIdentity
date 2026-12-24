# Recette de sécurité et d’intégration CortexIdentity 0.16.0

18 décembre 2026 · Mac arm64 · Python 3.14.7 · SQLite 3.53.4

**Décision — maintenir les essais sur données fictives. Achat et ouverture PL–BE non validés.** Le stockage actif du Mac et la reprise du journal métier sont deux blocages reproduits. La livraison installée passe les contrôles. Les sources voisines de Memory ont évolué pendant la recette. Le profil de référence doit être réconcilié avant livraison.

## Périmètre et preuves

Référentiel utilisé faute de cahier local dans Identity — cahier CortexMemory (`../../CortexMemory/docs/cahier-des-charges.md`), notamment les sections 4 à 8, [plan des phases 11 à 15](recette-0.11.0.md) et [protocole intersite](intersite-0.16.0.md). Les mesures sont locales. Aucun accès aux robots, aux comptes des habitants, à un agenda réel ou au réseau PL–BE. Pas de test d’intrusion, d’audit des dépendances en ligne ou de validation physique. Les tests de signature utilisent des clés fictives.

| Exécution de référence | Résultat |
|---|---:|
| Identity 0.16.0, y compris 29 tests intersites | 198 |
| Intégration passerelle, Reachy et foyer | 55 |
| Recettes explicites de 0.11 à 0.16 | 78 |
| Policy et Reachy 0.1.0.dev0 | 426 |
| Memory 0.1.0.dev0 | 95 |
| Mux 1.4.1 dans son environnement de développement | 826 |
| Téléphone WebAuthn, Node | 1 |
| **Total sans compter les relances** | **1 679 réussites** |

Les quatre commandes d’AGENTS.md passent. Le contrôle de livraison initial passe sans saut. La suite Mux émet un avertissement pytest-asyncio sur la portée par défaut des boucles. Le contrôle Hermes macOS a réussi dans son propre bac à sable après refus dans le bac imbriqué. Il valide le chargement de la consigne et le refus d’un fichier témoin extérieur, sans utiliser le profil personnel. La qualification Mac Memory avec témoin fichier valide sauvegarde locale, rejet du registre périmé, restauration et plist. Elle ne teste ni le Trousseau en tâche de fond ni un support indépendant. L’ancien scénario 0.7 passe avec le chemin des sources de Mux documenté dans la recette 0.11, nécessaire pour son fournisseur fictif.

### État des distributions

Le manifeste initial et final a pour SHA-256 `faa593496039de297b692142b3686ce0120d8a2de59c931a46beca70f4032ae9`. Le contrôle des modules installés passe. La vérification incluant les sources a correctement refusé leur divergence ultérieure. Les changements observés dans CortexMemory concernent notamment la revue des corrections Obsidian dans `obsidian.py` et `service.py`.

| Empreinte Python Memory selon integration.release | Résultat |
|---|---|
| `e2e8c9ffe66966d59338850545e92ca6c2be3881c0f2763c54571c44f7ab7808` | Roue initiale, 95 tests Memory |
| `a03951b467caa7f8642876d47b258694cc7abf6cd2ae59cfc33097e7e3b3dc93` | Premier instantané candidat, 102 tests Memory |
| `7cf59464232755fbe38375a383134e1014404849c7a6201e037eb4b46593dc7d` | Deuxième instantané candidat, 104 tests Memory, échec de l’import téléphone hors suite |
| `43b066b56a63c176a56324959cc78af163f22920c91219d2251a2d5dc88b1d94` | Dernier instantané figé pour cette recette, 104 tests Memory et import téléphone réussis |

Dans une copie temporaire, reconstruction hors ligne avec le verrou de livraison, manifeste candidat généré dans cette copie et vérification intégrale par `delivery.check`. Les autres groupes restent à 198, 55, 78, 426 et 1. La suite autonome Mux n’est pas incluse dans ces exécutions. Aucun candidat ne vaut approbation. Ne pas remplacer automatiquement le manifeste, dont dépendent les dossiers terrain.

**Écart de conditionnement observé sur le deuxième instantané uniquement.** Malgré une suite verte, le contrôle complémentaire `delivery/.venv/bin/python -B -c 'import cortexmemory.phone_web'` échoue avec `FileNotFoundError`. Le nouveau module de simulation lit `phone.html` dès son import et ce fichier est absent de la copie des sources et de la roue testées. Ce constat est borné à l’instantané, le dépôt voisin étant en cours de modification. [fingerprint](../integration/release.py#L33) ne couvre que les fichiers Python. Inclure les ressources requises dans les empreintes et vérifier les imports depuis les roues hors des sources avant adoption. Ce module de simulation est distinct du client WebAuthn Identity testé avec Node.

**Contre-vérification réussie sur le dernier instantané.** Après ajout du fichier dans le dépôt voisin, la reconstruction isolée avec le même verrou inclut `phone.html`. SHA-256 identique dans la roue installée et les sources, `7ecee7e2ae44b43f5363965baa077cf421101edad99ab6fb3edfe7afa6e2a2dc`. L’import sous Python isolé et toute la recette de livraison passent. L’incident de conditionnement est clos pour cet instantané. La couverture des ressources par le manifeste reste à compléter. Toute modification ultérieure nécessite une nouvelle comparaison.

### Mesures et portée

- [Passerelle](../integration/recette_0110.py) — 100 créations et relectures de souvenirs partagés, p95 de 3,44 ms. Le chronomètre commence avant la création.
- [Listes](../integration/recette_0160.py) — 100 ajouts alternés dans les deux sens, p95 de 75,66 ms entre l’accusé central et la lecture. Les deux chronomètres couvrent des opérations différentes dans le même processus. Le seuil intersite de 5 000 ms reste à mesurer.
- Les 30 questions contrôlées retrouvent la source et le contenu prévus. Quatre inconnues et une ambiguïté ne déclenchent aucun appel au modèle. Ce test utilise trois types de faits, des formulations limitées et une sélection simulée. La série de 30 recherches littérales est distincte. Le seuil de 27/30 sur questions naturelles indépendantes et l’absence d’invention sur le modèle réel restent ouverts.
- Aucun marqueur interdit observé dans les sorties instrumentées des scénarios réussis. Il manque le dénominateur des décisions réelles et l’observation des caches, notifications, pilotes et flux réseau. Impossible d’attester zéro fuite et 100 % des contrôles sur site.

## Écarts reproduits ou constatés dans le code

1. **Stockage actif — bloquant pour les données personnelles.** Le contrôle en lecture seule `fdesetup status` indique FileVault désactivé sur le Mac testé. Dans un répertoire temporaire, création d’une note privée fictive dans un Store avec Vault, sauvegarde puis fermeture. Le marqueur aléatoire est lisible dans le fichier SQLite actif. Il est absent en clair de l’archive, du journal de reprise et du témoin. Store._save (`../../CortexMemory/src/cortexmemory/__init__.py#L243`) enregistre le JSON de révision. Ce test de fichier ne démontre aucun accès distant. Même avec un volume chiffré, un processus autorisé à lire le fichier sur le volume monté peut en lire le contenu. [ProductionHost](../integration/production.py#L122) accepte aussi un Service sans Vault, comme dans la fixture 0.12. Les cinq sondes de confidentialité ne prouvent pas le chiffrement du volume.
2. **Reprise métier — bloquante pour les fonctions persistantes.** [Journal._commit](../integration/journal.py#L140) avance le témoin avant publication. Sur un journal neuf, une erreur d’E/S simulée uniquement au remplacement du fichier principal lors d’une révocation fictive laisse le témoin en avance. La réouverture avec la même clé et le même témoin refuse le journal. Ce refus protège la fraîcheur, mais aucune reprise automatique n’a abouti. [Archives.save](../integration/recovery.py#L71) couvre Identity et Memory uniquement. L’objectif de perte maximale de 24 h et de reprise en moins de 4 h ne peut être garanti pour l’ensemble.
3. **Remise privée — garantie dépendante du téléphone.** Dans [test_arrival](../integration/recette_0150.py#L161), le callback reçoit deux fois le même identifiant après refus d’accusé puis nouvelle confirmation. La transaction empêche une consommation prématurée. Elle ne prouve pas l’affichage unique après perte d’accusé. Même dépendance pour les rappels. Le test ne constate pas deux affichages réels.
4. **Cycle de vie incomplet.** Le journal conserve les entrées de listes sans auteur dans [Entry](../integration/journal.py#L42), les accusés et les empreintes des rappels sans politique de rotation visible. La révocation retire préférences et rappels actifs et invalide les générations. Elle ne règle pas l’export individuel ou l’effacement ciblé des listes communes. La purge locale des enveloppes dépend d’un appel externe à [Outbox.expire](../integration/workflows.py#L387). Les opérations de correction et d’oubli existent dans Memory sans parcours équivalent complet dans Conversation.
5. **Architecture de terrain incomplète.** [ProductionHost.open](../integration/production.py#L228) limite le mode Wireless à un appareil PL. Les connexions BE simulées emploient des contrôles génériques. La commande intersite vérifie signatures, empreintes et résultats déclarés, sans attester la configuration effective des deux robots. Aucun service HTTPS complet avec les opérations proposées, corrélation et santé minimale n’a été qualifié. L’agenda réel doit rester désactivé. Les accès internes à Memory dans [Workflows](../integration/workflows.py#L57) justifient un contrat public versionné entre dépôts.

## Couverture T01 à T18

| Test | Élément vérifié hors ligne | Preuve ou travail restant |
|---|---|---|
| T01 | Personnalité commune et préférences distinctes | Nom, voix, site et version sur les deux appareils physiques |
| T02 | Fait partagé avec origine, source, date, fuseau et portée | Reformulations libres, contradictions et modèle réel |
| T03 | Réponse discrète de l’adaptateur Reachy | Vérifier les trois demandes, propriétaire présent puis absent, avec compteur d’appels côté connecteur |
| T04 | Confirmation, droits séparés, liste PL invisible en BE | Dialogue recette de cuisine puis ajout vocal, durée et consentement |
| T05 | Preuve à usage unique et refus interappareil | Navigateur, téléphone et certificats réels |
| T06 | Interruption, purge et fermeture de session | Délai et derniers fragments du haut-parleur |
| T07 | Filtrage avant Mux et consigne Hermes isolée | Caches, historique, compression et journaux du modèle déployé |
| T08 | Trois répétitions, conflit et redémarrage du journal | Deux modifications concurrentes via l’interface déployée |
| T09 | Coupure BE, révocation, rejet du dépôt et continuité PL | Retrait réseau réel et purge physique de la file locale |
| T10 | Remise privée au bon site, accusé réservé au destinataire | Déduplication persistante au téléphone après perte d’accusé |
| T11 | Suppression, projections, reprise Identity et Memory | Reprise incluant journal, caches, exports et support indépendant |
| T12 | Deux identités et langues, conversations entrelacées | Dialogues audio simultanés et notifications distinctes |
| T13 | Panne locale, veille et refus de repli dans les simulations | Observation des sorties réseau et durées transcription, traitement, synthèse |
| T14 | mTLS en mémoire, contrôles et retrait simulés | Règles PL et BE effectives, refus latéraux et révocation sur connexion ouverte |
| T15 | Arrêt, redémarrage fermé et indicateurs simulés | Coupure matérielle et contrôle des traces après redémarrage |
| T16 | Décalages horaires, heure absente, mauvais site et reprise | Changement d’heure et redémarrage avec perte d’accusé sur les appareils |
| T17 | Perte de canal et nouvelle approbation sans voix | Téléphone verrouillé, tiers présent, notification non révélatrice |
| T18 | Publication forte et retour arrière du profil | Convergence des deux robots et comparaison des souvenirs avant et après |

## Plan de correction priorisé

| Phase proposée | Priorité et responsables | Critère de sortie |
|---|---|---|
| 16 · 0.17.0 | P0 · Exploitation, Memory et Identity — stockage et livraison | Maintenir les données fictives. Revoir la différence Memory, figer les sources, reconstruire les roues et valider les ressources non Python et l’import téléphone. Exiger un volume protégé, un coffre et des clés disponibles avant toute persistance. Tester les refus au démarrage et après réveil. Confirmer le manifeste sur les cinq dépôts. |
| 17 · 0.18.0 | P0 · Identity et Memory — reprise cohérente | Rendre la publication du journal récupérable après chaque interruption sans rétrograder le témoin. Sauvegarder et restaurer ensemble registre, mémoire et journal. Rejouer suppressions et révocations avant réouverture. Prouver sur support indépendant une perte ≤ 24 h et une reprise < 4 h, puis programmer l’exercice trimestriel. |
| 18 · 0.19.0 | P0 · Reachy, téléphone, Policy et Memory — confidentialité | Dédupliquer durablement avant affichage et tester la perte d’accusé avec redémarrage. Vérifier un seul affichage, aucune voix et aucune remise après révocation. Relier consentement, export, oubli, attribution et purge des files à des droits explicites. Garder les dépôts différés désactivés dans l’intervalle. |
| 19 · 0.20.0 | P1 · Dépôts Cortex — intégration | Publier les contrats nécessaires à la place des accès internes. Raccorder le transport authentifié, la santé minimale, les conflits, la corrélation opaque et les opérations mémoire. Tester l’isolation PL et BE, la concurrence et les refus sur le chemin réellement déployé. |
| 20 · 0.21.0 | P1 · Exploitation, Reachy et responsable de recette — terrain | Qualifier le Wireless PL puis le client BE autorisé avec données fictives. Vérifier T01–T18, les 100 opérations sans remplacement, les trois durées, les 30 questions et les inconnues. Exiger zéro fuite, 100 % des contrôles, p95 < 5 s, au moins 27/30 et aucune invention. Obtenir l’avis d’achat signé avant répétition sur deux robots puis la contre-signature du propriétaire avant ouverture. |
| 21 · maintenance | P2 · Exploitation et Mux — suivi | Tester le retour à la version approuvée, surveiller la croissance du journal et la disponibilité du Mac, stabiliser les tests asyncio et vérifier les échéances de conservation. |

Les phases 16 et 17 peuvent avancer en parallèle avec des données synthétiques. La phase 18 peut commencer par le contrat téléphone. Les contrôles de terrain restent obligatoires même après réussite des suites logicielles.

## Reproduction hors ligne

Depuis CortexIdentity avec les environnements déjà installés, sans remplacer le manifeste en cas d’écart.

```sh
export UV_NO_CACHE=1 UV_OFFLINE=1 UV_NO_SYNC=1 PYTHONDONTWRITEBYTECODE=1
uv run pytest
uv run mypy src
uv run ruff check .
uv run ruff format --check .
delivery/.venv/bin/python -B -m integration.release
delivery/.venv/bin/python -B -m delivery.check
delivery/.venv/bin/python -B -m pytest -p no:cacheprovider -q -s integration/recette_0110.py integration/recette_0160.py
delivery/.venv/bin/python -I -B ../CortexMemory/scripts/qualification_mac.py
(cd ../CortexMux && MPLBACKEND=Agg .venv/bin/python -B -m pytest -q -p no:cacheprovider tests/unit)
```

Le contrôle Hermes se rejoue selon le [README](../README.md#recette-hors-ligne-t07-et-t13). Pour examiner un changement de sources, générer le manifeste candidat uniquement dans une copie isolée après reconstruction des roues. Comparer les empreintes et faire approuver la nouvelle livraison avant toute utilisation terrain.

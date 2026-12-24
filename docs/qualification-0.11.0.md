# Recette matérielle et réseau 0.11.0

**État initial — terrain non qualifié.** Les tests du dépôt simulent les
capteurs, les actionneurs, le téléphone et les décisions du pare-feu. TLS et
les signatures sont exercés en mémoire. Le contrôleur ne commande aucun
matériel et ne modifie aucune règle réseau de lui-même.

## Préparation

Obtenir l’autorisation des essais pour le matériel et le réseau concernés.
Utiliser un environnement d’essai, deux identités fictives, un invité, un
téléphone de test et un certificat révocable distinct du certificat de service.
Prévoir un arrêt physique indépendant du logiciel. Conserver hors Git la
version du micrologiciel, du système, des applications et de la configuration
réseau, la date et les anomalies techniques. Exclure les contenus, jetons,
clés, adresses personnelles et enregistrements bruts.

## Premier Wireless en PL

1. **T15, avant tout dialogue.** Vérifier au démarrage que micro et caméra ne
   capturent rien et que les moteurs et la voix sont arrêtés. Tester les
   commandes physiques, y compris pendant une réponse. Vérifier les indicateurs
   matériels et les files du pilote. Couper l’alimentation puis redémarrer.
   Rechercher le marqueur fictif dans les traces, caches, historiques et files.
   Vérifier aussi l’absence de transfert brut entre sites.
2. **T06.** Changer d’interlocuteur pendant la synthèse, arrêter immédiatement
   la voix, purger les tampons et fermer la session. Le second interlocuteur
   repart sans contexte et doit s’authentifier séparément.
3. **T17.** Vérifier le refus du trousseau verrouillé, puis inscrire le téléphone
   et approuver une révision fictive via WebAuthn. En présence d’un tiers,
   couper le téléphone avant puis pendant la remise. Aucun repli vocal ni
   notification révélatrice. Exiger une nouvelle approbation à la reprise.
4. **T13.** Mettre le Mac en veille pendant un tour et répéter avec Ollama
   indisponible. Vérifier le refus des données protégées et l’absence de
   fournisseur distant depuis le poste et le serveur. Mesurer séparément la
   transcription, le traitement et la synthèse sur un tour connecté.
5. **T14, en dernier.** Valider la compatibilité Tailscale du Wireless ou
   employer la passerelle dédiée du site. Examiner les règles effectives,
   y compris les autorisations héritées. Seul le service HTTPS approuvé doit
   être accessible au robot, avec certificat client et site concordants.
   Vérifier le refus des communications latérales et des accès publics,
   du daemon robot, de SQLite, d’Ollama et du terminal. Utiliser uniquement
   les points de contrôle de la maquette autorisée. Révoquer l’identité de
   test sur une connexion ouverte. Vérifier la fermeture, le retrait réseau
   confirmé et le refus de reconnexion. Une identité révoquée reste révoquée.

## Essai PL–BE

Uniquement après acceptation du procès-verbal PL, utiliser un client BE
de test. Reprendre les contrôles PL sur la configuration retenue et vérifier
les restrictions réseau de BE. Exécuter deux dialogues simultanés avec des
destinataires différents (T12). Mesurer 100 opérations synthétiques connectées
depuis le dépôt confirmé jusqu’à la visibilité autorisée sur l’autre site
avec une même horloge monotone de mesure. Ne pas remplacer les échecs par
de nouvelles observations. Couper le lien, révoquer hors ligne puis
reconnecter (T09). Aucune restitution ni écriture interdite, aucun accès
après révocation. Vérifier que l’appareil non révoqué conserve ses droits.

## Décision

Générer le modèle JSON avec les commandes du README. Chaque contrôle est
initialisé à faux. Renseigner uniquement les résultats observés, les trois
durées entières positives en millisecondes et, pour PL–BE seulement, les
100 durées dans `visibility_ms`. Le 95e temps trié doit être strictement
inférieur à 5 000 ms. Exiger zéro fuite et 100 % des contrôles d’accès.
Conserver `simulation` pour tout essai simulé ou mixte. Réserver `terrain`
aux mesures physiques vérifiées par le responsable de recette.

Une anomalie, une preuve manquante ou un contrôle non exécuté bloque le
passage. Arrêter les entrées, isoler le matériel, révoquer les accès de test
et reprendre les invalidations en attente. Conserver le registre courant.
Réévaluer après changement de configuration. Le résultat est déclaratif,
sans signature ni ouverture automatique. Il ne couvre ni les essais de
qualité des réponses ni l’ensemble des scénarios T01–T18 de mise en service.

## Rejouer les tests de compatibilité

Depuis CortexIdentity avec les environnements voisins synchronisés sous
Python 3.14, charger les métadonnées et la version de Pydantic du contrat
CortexPolicy avant les dépendances de CortexMux.

```sh
PYTHONPATH=src:../CortexMemory/src:../CortexPolicy/src:../CortexReachy/src:../CortexMux/src:../CortexPolicy/.venv/lib/python3.14/site-packages:../CortexMux/.venv/lib/python3.14/site-packages PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 .venv/bin/python -B -m pytest -q -p no:cacheprovider ../CortexReachy/tests ../CortexPolicy/tests integration --tb=short
```

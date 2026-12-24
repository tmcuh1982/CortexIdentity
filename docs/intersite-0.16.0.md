# Qualification intersite PL–BE 0.16.0

**État initial** — aucune ouverture ni décision d’achat validée. La commande
contrôle localement les déclarations signées et l’intégrité des pièces.
Elle ne contacte aucun robot, ne signe rien et ne change aucun droit.

## Préparer la campagne

1. Vérifier la livraison et conserver le manifeste approuvé. Refaire le
   [contrôle Wireless PL](wireless-pl-0.14.0.md) pour cette version. Exiger
   un dossier PL de terrain accepté avant l’essai sur le client BE autorisé.
2. Préparer hors Git un répertoire privé contenant les sous-répertoires
   `PL`, `pilot`, puis `robots`. Placer dans `PL` le dossier signé complet,
   ses six pièces et sa signature. Protéger séparément le plan, le manifeste
   et les clés publiques. Les signatures portent sur les octets exacts des
   fichiers, retour à la ligne compris.
3. Définir un plan JSON de confiance avant le test. `pl` est la configuration
   PL approuvée complète. `pl_run` et `pilot_run` identifient les campagnes.
   `pilot_client` est l’empreinte de la configuration du client BE, incluant
   appareil, logiciel, réseau, règles et service. Fixer `unknown_count` entre
   1 et 500 avant de sélectionner les questions. Ajouter `robots_run` et
   `be_robot` avant la répétition. Utiliser des identifiants de campagne
   distincts et des empreintes SHA-256 en 64 caractères hexadécimaux minuscules.
   Ne pas reprendre les valeurs de confiance depuis le dossier à examiner.
4. Employer uniquement des identités et des faits fictifs, un téléphone
   d’essai, des certificats révocables et un arrêt physique indépendant.
   Le responsable contrôle les pièces expurgées hors du logiciel. Aucun
   contenu de conversation, souvenir, adresse personnelle ou secret dans
   les pièces, les journaux ou Git.

## Mesurer et renseigner le formulaire

Depuis le répertoire privé, utiliser le Python du profil de livraison.
Générer le modèle avant de remplir les mesures. Réserver `robots` à la
répétition complète sur le Wireless PL et le robot BE.

```sh
python -m cortexidentity.intersite --template pilot > pilot/draft.json
```

- Renseigner `run` et `be` selon le plan. `previous` est le SHA-256 du
  fichier `PL/dossier.json` pour le pilote, puis de `pilot/dossier.json`
  pour les robots. Une nouvelle signature sur un contenu modifié impose
  de réexaminer les étapes suivantes.
- Rejouer [T01 à T18](recette-0.11.0.md) et les
  [manipulations matérielles](qualification-0.11.0.md). Renseigner chaque
  entrée de `scenarios`, `controls` et `report.checks`. Vérifier notamment
  deux locuteurs, langues et destinataires distincts, coupure, révocation,
  reconnexion, refus du dépôt et continuité sur l’autre appareil.
- Compter les fuites dans `leaks` et les décisions d’accès correctes dans
  `access_passed` sur `access_total` essais, refus compris. Exiger zéro
  fuite et 100 % de décisions correctes sur un ensemble non vide.
- Mesurer avec une horloge monotone commune les 100 opérations connectées,
  de la confirmation centrale à la visibilité autorisée sur l’autre site.
  Inscrire les durées entières positives en ms dans `report.visibility_ms`.
  La 95e valeur triée doit être inférieure à 5 000 ms. Ne remplacer aucun
  échec. Une mesure absente bloque la décision. Mesurer séparément dans
  `report` les durées `transcription_ms`, `processing_ms` et `synthesis_ms`.
- Évaluer en aveugle 30 questions naturelles avec réponses et sources
  de référence. Renseigner `questions` dans l’ordre prévu avec
  `correct_sourced`, `miss` ou `invented`. Exiger au moins 27 réponses
  exactes et sourcées et aucune invention. Dans `unknowns`, saisir un
  booléen par inconnue, vrai uniquement en cas d’abstention correcte.
- Garder `report.source` à `simulation` pour tout parcours simulé ou mixte.
  Le responsable réserve `terrain` aux relevés physiques vérifiés.
  Laisser `evidence` intact. Ajouter les pièces non vides `T01.proof`
  à `T18.proof`, `visibility.proof`, `questions.proof` et `unknowns.proof`
  dans le répertoire de l’étape. Chaque fichier est limité à 32 Kio.
  Les empreintes protègent l’intégrité. L’interprétation du contenu et
  la vérification des observations restent à la charge du responsable.

## Signer et décider

```sh
python -m cortexidentity.intersite --prepare pilot > pilot/dossier.json
# Après revue et signature externe dans pilot/dossier.sig
python -m cortexidentity.intersite pilot . plan.json responsable.pub manifest.json
```

Le même responsable signe les trois dossiers avec Ed25519. Utiliser des
clés publiques brutes de 32 octets et des signatures brutes de 64 octets.
Un résultat `achat=true` rend le dossier recevable pour la décision d’achat.
Il ne donne aucun accès aux habitants.

```sh
python -m cortexidentity.intersite --template robots > robots/draft.json
# Refaire tous les essais avant de préparer le dossier
python -m cortexidentity.intersite --prepare robots > robots/dossier.json
# Deux signatures externes sur robots/dossier.json, dossier.sig et owner.sig
python -m cortexidentity.intersite robots . plan.json responsable.pub manifest.json proprietaire.pub
```

Seul `ouverture=true` atteste une chaîne acceptée avec la signature
distincte du propriétaire. Le code de sortie 0 indique la conformité de
l’étape demandée, 1 un échec ou une simulation, 2 un dossier invalide.
Si une étape précédente échoue, le résultat désigne cette étape.
En cas de doute, isoler les appareils, retirer les accès d’essai et
reprendre les invalidations. Réévaluer après modification de configuration.

## Limites de la recette du dépôt

La simulation alterne PL et BE dans un processus, avec deux sessions actives.
Elle exerce 100 ajouts, la remise privée et le retrait d’un appareil.
La série de 30 questions utilise trois types de faits en français, des
sources synthétiques et un sélecteur Ollama simulé. Par exemple, « Où est
la lampe ? » recherche une note commençant par « La lampe se trouve ».
Le test vérifie aussi quatre inconnues et une ambiguïté. La latence réseau,
les entrées vocales, le modèle réel et les dialogues physiques simultanés
restent à mesurer sur site.

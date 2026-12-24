# Reprise coordonnée et confidentialité en 0.13.0

## Préparer les supports

Réserver ce parcours à un hôte de confiance, à un seul écrivain et à des
bases assez petites pour une sauvegarde en mémoire. Utiliser des répertoires
privés chiffrés, hors Git. L’archive réunit l’image SQLite Identity et la
sauvegarde déjà chiffrée de CortexMemory. Elle ne contient ni le témoin
Identity, ni le journal courant et le témoin de Memory, ni les clés,
les politiques de service ou les sessions.

| Élément | Emplacement attendu |
|---|---|
| Bases actives et espace de restauration | Volume local protégé |
| Témoin Identity | Volume indépendant des bases et des archives |
| Archives datées et authentifiées | Troisième volume indépendant, hors du Mac |
| Journal Memory, témoin et réplique | Selon la procédure Memory (`../../CortexMemory/docs/reprise.md`), hors du lot restauré |
| Clés, approbations, droits et règles réseau | Gestionnaires de confiance, à rétablir séparément dans leur état courant |

`require_separation` compare les identifiants de volume du système de fichiers
pour les chemins Identity et archives. Trois volumes peuvent partager le
même disque. L’exploitant doit confirmer l’indépendance physique, la présence
des bons supports et les protections du stockage Memory. Les bases SQLite
actives et les répertoires de quarantaine nécessitent un disque chiffré.

## Sauvegarder et entretenir

Suspendre les écritures et les dialogues des deux services pendant la copie.
Utiliser un `Store` associé à un `Vault` Memory. Fournir à `Archives` une clé
aléatoire indépendante de 32 octets depuis le gestionnaire de secrets.
Ne jamais la passer en argument de commande. Employer un répertoire dédié
par installation et par clé. Garder les anciennes clés jusqu’à expiration
des copies concernées.

```python
from integration.recovery import Archives

archives = Archives(archive_dir, archive_key)
archive = archives.save(registry_store, memory_store)
```

Le nom aléatoire du fichier participe à l’authentification AES-256-GCM.
Conserver ce nom pendant le transport. Le fichier est publié sans écraser
une copie antérieure. Il faut une nouvelle sauvegarde après toute modification
du registre ou tout accusé de révocation. Une copie quotidienne peut déjà
être inutilisable si le témoin Identity a avancé.

Le planificateur de confiance appelle `integration.recovery.maintenance`
au démarrage et régulièrement, par exemple toutes les heures. Fournir
`last_backup` et `last_drill` en UTC depuis un état durable indépendant,
les fonctions `backup` et `drill` et `rotate=archives.rotate`. Réaliser
d’abord les deux opérations initiales. L’appel déclenche la copie à 24 h
et l’exercice à 90 jours, puis la rotation. Les fonctions doivent enregistrer
la dernière réussite et renvoyer exactement `True` après validation.
Programmer une marge avant 24 h si le déclencheur peut être retardé.
Sur erreur, alerter, vérifier les copies et rejouer les tâches manquées.
La rotation supprime uniquement les fichiers .ciarchive authentifiés âgés
d’au moins 30 jours. Un fichier invalide bloque la rotation. L’horodatage
authentifié prévaut sur la date du système de fichiers.

## Restaurer sans réactiver les anciens droits

1. Fermer les accès, arrêter les écrivains et conserver les originaux. Noter
   en UTC le début réel de l’incident. En exercice, isoler aussi les témoins
   et le journal courant dans une maquette vérifiée et déconnectée. Les
   validations et les accusés peuvent les faire avancer. Ne jamais utiliser
   les témoins en service pour une répétition.
2. Choisir la dernière archive valide. Fournir le témoin Identity actuel,
   le Vault associé au journal Memory actuel et un répertoire parent neuf
   ou réservé à la reprise. Ne jamais recréer un témoin manquant.
3. Fournir `purge_derivatives` pour supprimer et contrôler les anciennes
   projections, historiques, résumés, caches, files et traces des applications.
   Le contrôle doit réussir avant et après la validation. Le code de reprise
   ne connaît pas les chemins privés de ces services.
4. Dans `validate(registry, store)`, rétablir les services à partir des deux
   magasins fournis, recharger les droits courants et les cibles de révocation
   sous leurs noms d’origine. Raccorder les services pour rejouer les retraits
   en attente. Contrôler les oublis, le refus des anciens accès et la cohérence
   des données conservées. Ne pas ouvrir de listener. Renvoyer exactement
   `True` uniquement après tous les contrôles. Les magasins sont fermés
   par la procédure à la sortie du rappel.

```python
result = archives.recover(
    archive,
    parent=staging_dir,
    witness=current_witness,
    vault=current_vault,
    incident=incident_utc,
    validate=validate,
    purge_derivatives=purge_derivatives,
)
```

Seul le nouveau répertoire `result.directory` contient la paire validée
`identity.db` et `memory.db`. Le serveur ne bascule jamais automatiquement.
En cas de refus, conserver la quarantaine protégée et les témoins, notamment
si des accusés ont déjà avancé le registre. Ne jamais démarrer sur une
quarantaine ni remplacer un témoin par une copie ancienne. Examiner les
incohérences hors ligne et retirer les copies temporaires après résolution.

Le contrôle refuse un instant futur, une copie de plus de 24 h à l’incident
ou un délai de reprise atteignant 4 h. `snapshot_age` mesure l’âge de la copie
à l’incident et `elapsed` le délai jusqu’à validation de la paire. Consigner
aussi l’heure de réouverture effective et les opérations effectivement perdues.
Un dépassement interdit la remise en service par ce parcours et requiert
une décision d’exploitation. Après validation, refaire une copie à jour,
rétablir les services avec leurs cibles, vérifier la politique et exiger
de nouvelles connexions et approbations.

## Veille et serveur local

Le processus de production exige six fonctions de confiance dans
`PrivacyControls`. Contrôler la séparation des supports, le blocage des sorties
du serveur dédié, la désactivation du cloud, l’absence de journaux de contenu,
l’isolation du cache et la purge des dérivés. Les contrôles sont synchrones,
répétables et doivent renvoyer exactement `True`. Une configuration déclarée
sans observation indépendante ne suffit pas pour la recette de terrain.

Raccorder la mise en veille à `host.sleep()`. Au réveil, appeler
`host.resume()`, qui invalide encore les anciens tours, rejoue les retraits
et contrôle les sondes, le téléphone et le catalogue local. Recréer chaque
conversation avec consentement local. En cas de perte d’isolation pendant
un tour, suspendre toute activité jusqu’à la reprise contrôlée. Une purge
non confirmée lors d’une révocation laisse la cible station en attente.
Le contrôle coopératif ne peut retirer une donnée déjà envoyée.

La [recette hors ligne](../integration/recette_0130.py) simule les volumes,
les sondes du serveur et les coupures. Elle vérifie les bases, l’historique,
une projection Markdown et un résumé à transport fictif après oubli.
Aucun service système ni planificateur du poste n’est installé par ces tests.

# Parcours PL–BE de CortexIdentity 0.15.0

## Activer le service

Les adaptateurs vivent dans le profil de livraison à cinq dépôts. Conserver
un processus hôte de confiance, un seul écrivain, des opérations sérialisées
et une horloge UTC fiable. Les callbacks de livraison ne doivent pas rappeler
le service. Le robot et le modèle ne reçoivent ni clé ni accès au journal.

```python
from integration.journal import Journal
from integration.production import ProductionHost
from integration.workflows import Business

journal = Journal(path, key, witness, create=first_start)
host = ProductionHost(**configuration, business=Business(journal, deliver))
conversation = host.open(**opening)
conversation.login(person)
session = host.workflows(conversation)
```

Fournir depuis le trousseau une clé Fernet dédiée. Protéger séparément le
témoin de fraîcheur compatible avec CortexMemory. Utiliser `create=True`
uniquement au premier provisionnement. Une ancienne copie, un témoin
absent ou un journal illisible bloquent les opérations. Conserver une
copie chiffrée à jour sur support indépendant. Le couple de sauvegarde
`Archives` ne couvre pas ce fichier supplémentaire. Tester séparément sa
restauration contre le témoin courant, sans réinitialiser ce dernier.
Une interruption entre l’avancement du témoin et le remplacement du fichier
peut nécessiter une intervention de reprise.

Sans `business`, le contrat historique reste disponible. L’activation
ajoute la cible de révocation `workflows` au registre. Un registre déjà
lié à d’autres cibles refuse ce changement. Prévoir un provisionnement
contrôlé avec toutes les cibles et les révocations à jour avant activation.
Ne jamais effacer le registre existant pour contourner ce refus.

## Listes et reconnexion

1. Vérifier les droits CortexPolicy et reformuler le lieu avec
   `session.list_prompt(scope)`. Utiliser `home_list` ou `shared_list`.
   Construire un `Change` avec deux UUID distincts pour l’opération et
   l’article, `expected=0`, la portée et le texte. Seul l’ajout est permis.
2. Après confirmation explicite, appeler `session.apply(change, confirmed=True)`.
   Annoncer la réussite uniquement sur accusé `applied`. Relire avec
   `session.items(scope)`. Ne jamais élargir automatiquement la portée.
3. Pour les essais différés, activer explicitement `deferred=True` sur
   le journal. Préparer en ligne avec `list_prompt(scope, deferred=True)`
   puis `Outbox(directory).put(session, change, confirmed=True, consent=True)`
   après les deux accords. Isoler un répertoire privé de mode 0700 par
   personne, appareil et site. Il ne contient que des enveloppes chiffrées.
4. Après coupure, terminer les révocations et se réauthentifier. Appeler
   `outbox.flush(session)` par lots de 20 au plus. Les opérations sont
   indépendantes. Rejouer le même lot après une réponse perdue. Le serveur
   contrôle le contexte, les droits et les générations de révocation.
   Un envoi déjà traité conserve son accusé. Un identifiant réutilisé avec
   un contenu différent produit un conflit avec curseur nul.
5. Signaler les expirations et conflits. Les enveloppes appliquées ou
   expirées sont retirées. Les conflits isolés en `.conflict` exigent une
   décision explicite. Planifier `outbox.expire(now)` même hors connexion,
   signaler le nombre de suppressions et purger le répertoire à la révocation.
   Le délai serveur de 24 h part de la préparation et reste indépendant
   des dates du système de fichiers.

## Téléphone et présentation

Configurer les droits de livraison dans Policy et Memory avec
`configure_resident`. La messagerie exige Vault et une boîte activée.
`send(Deposit(...))` exige une confirmation. `arrive()` demande une
preuve WebAuthn pour une remise au site courant. `receipt(id)` est
réservé au destinataire sur ce site. Pour les rappels, fournir à
`schedule(id, local, text)` une date locale avec décalage valide.
Préciser le décalage lors du changement d’heure. Appeler `claim(id)`
à échéance sur le site d’origine. Le canal doit autoriser explicitement
`confirm_arrival`, `schedule` et `claim`.

Le callback privé `deliver(person, notice)` doit dédupliquer durablement
par personne, type et identifiant avant affichage, puis renvoyer exactement
`True`. Une perte d’accusé peut provoquer une seconde tentative avec le
même identifiant. Aucun repli vocal. Ne journaliser ni texte ni enveloppe.

Utiliser `preferences()` et `update_preferences(..., expected=version,
confirmed=True)` pour le profil personnel. La langue est une préférence
enregistrée. Les introductions de Reachy restent en français. L’administrateur
publie une version immuable avec `host.publish_profile` et revient à une
version connue avec `host.select_profile`. Chaque opération exige une
preuve fraîche sur la console. Vérifier `session.profile()` aux deux sites.

## Recette

Exécuter `delivery/.venv/bin/python -B -m delivery.check` depuis la racine.
Les scénarios de [recette](../integration/recette_0150.py) simulent PL et BE,
la réouverture du registre et du journal, les refus et les pertes d’accusés.
Ils ne qualifient ni le transport physique ni les délais intersites.

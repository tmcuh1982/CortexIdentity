# Changelog

## Non publié

- Premier relevé physique du site A sur iPhone, avec masquage et reconnexion après redémarrage. Qualification du site B en attente.

- Banc iPhone — Distinction entre indisponibilité réseau, validation locale
  et refus serveur. Option de reprise de quinze minutes sans réinscription.

- CortexIdentity Web 0.1.0a3 — Port HTTPS 9443 facultatif pour le banc
  iPhone sans privilèges. Vérification stricte du port pour Host et Origin,
  ainsi que pour les assertions WebAuthn. Le port par défaut reste 443.

- Lot 3 web — CortexIdentity Web 0.1.0a2 ajoute un registre SQLite chiffré
  avec témoin de reprise séparé. Les clés, compteurs et retraits persistent.
  Les sessions et les défis disparaissent au redémarrage.
- Banc macOS facultatif pour deux sites Tailscale indépendants avec contrôle
  du pair iOS, TLS 1.3 et mesure du blocage et de l’accusé de masquage.
  Première recette réalisée hors ligne.

- Lot 2 web — Distribution autonome cortexidentity-web 0.1.0a1,
  vérification WebAuthn et adaptateur WSGI. Ajout et retrait de clés,
  récupération par clé de secours et fermeture des anciennes sessions.
  Tests hors ligne des refus, de la concurrence et du masquage dans Chromium.
  Les imports du premier banc restent disponibles via web.identity.

- Prototype web hors ligne distinct de la distribution robot. Deux applications
  WSGI fictives vérifient les droits locaux et interrompent la restitution après
  révocation. Les confirmations simulées sont liées à la session et à la version.
- Ajout des tests de conformité, dont la concurrence et la panne d’un site.

## 0.16.0 — 18 décembre 2026

- Qualification PL–BE hors ligne avec vérification du dossier Wireless PL,
  du pilote BE et de la répétition sur deux robots. Les pièces T01–T18
  et les mesures sont liées par empreintes et signatures Ed25519.
  L’ouverture exige la contre-signature du propriétaire.
- Contrôles des 100 temps de visibilité, des trois durées de traitement,
  de la qualité des 30 réponses, des inconnues, des accès et des fuites.
- Recherche ciblée de questions françaises sur les faits domestiques.
  Essais hors ligne avec deux identités, dialogues entrelacés, transfert
  bidirectionnel et révocation pendant une coupure.
- Mise à jour du profil de livraison et des empreintes Cortex. Aucun
  résultat simulé ne constitue une validation physique ou réseau.

## 0.15.0 — 18 décembre 2026

- Ajout de la date, du fuseau et de la portée aux sources restituées
  par l’hôte de production.
- Parcours facultatifs liés à la session pour les listes, la messagerie
  CortexMemory, les arrivées confirmées, les rappels et les préférences.
  Publication et retour arrière de la personnalité avec WebAuthn.
- Journal chiffré avec témoin indépendant et révocation coordonnée.
  File facultative pour les ajouts confirmés, expiration à 24 h, reprise
  après perte d’accusé et isolement des conflits.
- Mise à jour du profil verrouillé et de la recette hors ligne PL–BE.
  Le protocole matériel reste à qualifier sur site.

## 0.14.0 — 18 décembre 2026

- Ajout du banc Wireless PL avec vérification de la configuration, des
  indicateurs après arrêt et du retrait réseau. Les interfaces historiques
  restent disponibles.
- Ajout de T05 au formulaire de qualification. Préparation et vérification
  hors ligne d’un dossier PL avec six pièces, empreinte du manifeste,
  référence de campagne et signature Ed25519 du responsable.
- Ajout de la recette PL au profil de livraison et d’un essai séparé avec
  le simulateur du SDK Reachy Mini de CortexReachy. Aucune qualification
  physique ni ouverture intersite n’est acquise par ces simulations.

## 0.13.0 — 18 décembre 2026

- Ajout des archives chiffrées conjointes Identity et Memory, du contrôle
  des volumes et de la reprise isolée avec témoins courants, oubli réappliqué
  et accusés de révocation obligatoires.
- Ajout du contrôle des délais de reprise, de la rotation à 30 jours et
  des échéances de sauvegarde quotidienne et d’exercice à 90 jours.
- ProductionHost exige désormais les sondes PrivacyControls. La veille
  ferme les conversations et le réveil vérifie à nouveau la route locale.
  Une purge non acquittée suspend la validation de la révocation.
- Extension du profil de livraison avec la recette de restauration,
  les projections et les résumés. La planification système, la séparation
  physique et les sondes réelles restent à raccorder par l’exploitation.

## 0.12.0 — 18 décembre 2026

- Ajout de ProductionHost, qui raccorde le retrait réseau et exige une
  station, un pair TLS vérifié, un téléphone et une route Ollama épinglée
  pour ouvrir une conversation. Les interfaces de simulation restent disponibles.
- Séparation de la révocation administrative avec confirmation WebAuthn
  à usage unique pour l’appareil visé.
- Ajout du verrou de livraison, du manifeste des cinq dépôts et du contrôle
  des versions, chemins et empreintes. Alignement sur CortexMux 1.4.1 et
  Pydantic 2.14.4 dans cet environnement distinct.
- Recette hors ligne obligatoire dans le profil de livraison, avec tests
  de refus au démarrage et de dérive des distributions. Les procès-verbaux
  de qualification sont désormais liés à la version 0.12.0.

## 0.11.0 — 18 décembre 2026

- Ajout des contrôles de station facultatifs pour GatewayRobot. Démarrage
  privé, consentement local, arrêt des entrées et sorties, purge et fermeture
  de la session sur interruption.
- Ajout d’une cible de révocation pour les stations et le retrait réseau,
  avec reprise des accusés manquants.
- Ajout du protocole PL puis PL–BE et de la commande hors ligne
  `cortexidentity.qualification`. Les simulations ne valident pas le terrain.
- Tests sur données fictives avec TLS en mémoire, coupures pendant la parole
  et la remise privée, révocation et seuil de latence intersite. Les pilotes
  matériels, le téléphone et le réseau réels restent à qualifier.

## 0.10.0 — 18 décembre 2026

- Ajout du résumé par sélection d’extraits pour LinkedRobot et GatewayRobot.
  L’hôte contrôle la session, les droits et les révisions jusqu’à la restitution.
- Intégration facultative de CortexMux avec une seule route Ollama locale,
  empreinte imposée et contrôle des requêtes. Aucun repli distant.
- Chargement facultatif de la consigne Hermes dans un profil temporaire
  sous macOS. Les notes restent hors du processus Hermes.
- Recette hors ligne des refus, pannes, reprises, changements de droits et
  marqueurs privés. Les interfaces historiques et dépendances du noyau restent
  compatibles. Le serveur Ollama déployé reste à qualifier.

## 0.9.0 — 18 décembre 2026

- Ajout de l’adaptateur hôte `GatewayRobot` dans `integration/`. Le parcours
  commun vérifie le certificat TLS et la réponse WebAuthn avant l’élévation
  de la session CortexMemory. Les simulateurs historiques restent accessibles.
- Utilisation de l’interface publique `Service.session_binding` de CortexMemory.
  Plafond commun à l’ouverture, conservation de l’échéance lors de l’appairage
  lié et fermeture conditionnelle des anciens contextes.
- Restitution privée d’une révision précise au titulaire sur téléphone après
  confirmation unique. Contrôles de session, disponibilité et droits jusqu’à
  la remise, avec refus en cas de changement pendant la lecture.
- Tests hors ligne sur deux sites, transport TLS en mémoire, trousseau et
  téléphone simulés. Ajout de HTTPX aux dépendances de développement pour
  charger CortexReachy pendant la recette.

## 0.8.0 — 18 décembre 2026

- Révocation coordonnée des appareils et des personnes via `bind_revocations`.
  Raccordement automatique pour LinkedRobot et maintien du mode autonome.
- Correction de l’écart T06/T14 de la recette 0.7.0. La révocation du robot
  invalide aussi la file vocale et les projections du service Memory raccordé.
- Conservation dans RegistryStore des services attendus et des invalidations
  sans accusé, y compris la suppression d’une clé d’accès. Blocage à la reprise
  jusqu’au raccordement et à la confirmation des opérations interrompues.
- Ajout des opérations `retry_revocations` et `pending_revocations`, des tests
  de panne, de concurrence, de reprise et de maintien de l’autre résidence.

## 0.7.0 — 17 décembre 2026

- Ajout des modules facultatifs `gateway` et `passkeys`. Les simulateurs et
  leurs imports restent disponibles sans installer l’option.
- Authentification des appareils par TLS 1.3 mutuel, empreinte de certificat
  liée au registre, rotation et révocation sur les connexions existantes.
- Inscription et validation WebAuthn, contrôle de l’origine et de l’utilisateur,
  compteur persistant et suspension avant suppression de la clé d’accès.
- Adaptateur explicite au trousseau macOS et module JavaScript pour le
  navigateur. Aucune écoute réseau automatique.
- Tests avec certificats et signatures éphémères, transport en mémoire,
  trousseau et navigateur simulés. Qualification sur matériel à effectuer.

## 0.6.0 — 17 décembre 2026

- Registre SQLite facultatif pour les autorités provisionnées et téléphoniques.
  Les suspensions, révocations et références retirées survivent au redémarrage.
  Les sessions et les preuves restent éphémères.
- Rotation administrative des références de clés fictives avec invalidation
  des sessions et maintien des suspensions.
- Sauvegarde SQLite et contrôle de la révision par témoin séparé. Refus des
  anciennes copies et blocage de l’autorité en cas d’échec de persistance.
- Audit technique UTC avec purge glissante à 30 jours lors des écritures.
- Tests de reprise et procédures de perte, réinstallation et restauration.
  Le chiffrement des fichiers et la conservation indépendante du témoin
  relèvent de l’exploitation.

## 0.5.0 — 17 décembre 2026

- Ajout de `SessionGuard` pour contrôler la session d’origine et la politique
  avant lecture, avant transmission et avant chaque fragment de réponse.
- Remise privée simulée avec confirmation unique et contrôle de disponibilité.
- Adaptateur facultatif `LinkedRobot` pour CortexReachy, CortexMemory et
  CortexPolicy. Appairage coordonné, retour au public et refus des contextes
  divergents. L’adaptateur reste hors du paquet Python.
- Tests hors ligne de révocation en cours de traitement, de coupure, de
  changement de locuteur et de conversations sur les deux sites.

## 0.4.0 — 17 décembre 2026

- Ajout de `PhoneAuthority`, du contrat `PhoneProvider` et de `SimulatedPhone`.
  Conservation des interfaces `Authority` et `ProvisionedAuthority`.
- Appairage par code temporaire, validation explicite et rotation du jeton
  public. Durée totale de 60 secondes au maximum par demande.
- Confirmation sur téléphone liée à une opération précise, à la personne et à
  la session du robot. Consommation atomique à usage unique.
- Invalidation des demandes et preuves lors des transitions de session et
  révocations. Tests hors ligne sur deux sites, y compris en concurrence.
- Simulation uniquement. Les décisions de politique et la restitution privée
  restent à intégrer dans les composants consommateurs.

## 0.3.0 — 17 décembre 2026

- Ajout de `ProvisionedAuthority` avec registres en mémoire des appareils et
  personnes, vérification des clés fictives et refus par défaut.
- Site, pièce, fuseau et version par appareil. Suspension sur incohérence de
  site, confirmation administrative et révocation définitive dans le registre.
- Suspension et réactivation des personnes avec fermeture des sessions sur les
  deux sites lors de la suspension.
- Contrat JSON `RegistrySnapshot` version 1 sans clés ni sessions. Aucun stockage
  automatique. Maintien de l’API historique `Authority` pour les simulations.
- Tests hors ligne du provisionnement, des transitions concurrentes et de la
  restauration des états administratifs.

## 0.2.0 — 17 décembre 2026

- Ajout de `Authority.interrupt(device)` pour revenir au public sur le même site
  avec un nouveau jeton et de `Principal.authenticated` pour distinguer les états.
- Sérialisation des transitions entre threads dans une même instance et retrait
  des sessions expirées au contrôle. Durée fixe de cinq minutes par émission.
- Séparation des modèles et de l’autorité, avec conservation des imports publics,
  des signatures existantes et des champs sérialisés de `Principal`.
- Tests hors ligne des refus, interruptions, rotations concurrentes et
  révocations entre résidences.

## 0.1.0.dev0

Sessions locales de cinq minutes, liées à un appareil et à un site. Rotation après identification, révocation individuelle et retour au mode public. Authority.verify suppose que le serveur a déjà vérifié la personne. Aucun contrôle biométrique ou téléphone réel.

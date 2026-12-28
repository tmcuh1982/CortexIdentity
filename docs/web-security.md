# Sécurité web réutilisable

**Projet responsable — CortexIdentity · Lots 1 à 3 vérifiés hors ligne · Aucun déploiement demandé**

## Besoin et cas d’usage

Permettre à deux applications web indépendantes de vérifier une identité, de demander une confirmation sensible et de réagir à une révocation. Une application doit pouvoir fonctionner seule, remplacer son fournisseur et conserver ses propres données. Première cible retenue pour la recette, deux sites fictifs A et B sans service robot.

## Analyse de la version 0.16.0

| Composant observé | Acquis | Limite pour le web |
| --- | --- | --- |
| [Authority](../src/cortexidentity/authority.py) et [registre](../src/cortexidentity/registry.py) | Sessions en mémoire, identité vérifiée, interruption, expiration | Contexte appareil et résidence. Une instance ne synchronise pas plusieurs processus. |
| [PhoneAuthority](../src/cortexidentity/phone.py) | Défi temporaire, opération, ressource, destinataire, consommation unique | Le canal est fixé à `phone`. Un site ne doit pas inventer un robot ou une résidence. |
| [Passkeys](../src/cortexidentity/passkeys.py) | Enrôlement administratif, vérification WebAuthn, stockage via Vault | Une clé par personne, origine HTTPS construite à partir du domaine. Ne pas reprendre directement le port de démonstration ni assouplir la vérification d’origine. |
| [GatewayAuthority](../src/cortexidentity/gateway.py) | Certificat du pair, session liée à l’appareil | Conserver ce parcours pour les équipements provisionnés. Un navigateur ordinaire n’est pas un robot mTLS. |
| [Révocations](../src/cortexidentity/revocation.py) | Invalidations et cibles distinctes | Prévoir aussi des destinataires web, des reprises après panne et des accusés indépendants. |

CortexMemory a vérifié sur iPhone une connexion privée Tailscale, TLS 1.3, une clé d’accès, le refus et la validation de corrections fictives, puis la purge et le masquage pendant la consultation. Reprendre ces scénarios comme critères de recette. Le QR, l’inscription temporaire et le serveur de démonstration ne constituent pas une gestion permanente des comptes. Aucun import du projet de démonstration.

## Préparation du lot 3

Le [registre et le banc iPhone](iphone-trial.md) assurent la reprise locale
des clés et préparent deux essais indépendants sur réseau privé. Les mesures
physiques et les accusés interservices restent à qualifier.

## Pilote du lot 2

Le [guide du pilote](web-pilot.md) décrit la roue autonome, les routes WSGI,
les preuves WebAuthn et la recette Chromium. Les limites du banc simulé
ci-dessous concernent le lot 1. La qualification physique reste ouverte.

## Exécuter le lot 1

Depuis le dépôt avec les dépendances de développement installées, lancer
`uv run --offline pytest -q tests/test_web.py` et `uv run --offline mypy web`.
Les [tests](../tests/test_web.py) utilisent HTTPX en mémoire. Les fabriques
[site_a et site_b](../web/sites.py) créent deux applications WSGI sur
`a.test` et `b.test`. Chaque instance possède son fournisseur, sa table
de sessions, ses permissions et son enregistrement fictif. Seul
`GET /record` est exposé. La connexion et les corrections sont des appels
Python du banc. Ne pas publier ces applications.

### Contrat Python du prototype

- [WebAuthority](../web/cortexidentity_web/identity.py) reçoit une origine fixe et un vérificateur.
  Après authentification, le serveur seul appelle `open_verified(identity)`.
  Il garde la provenance de l’identité et distingue émetteur et sujet.
  Le cookie opaque fourni par le banc à `resolve` diffère de la référence
  administrative. La session expire à 300 secondes, sans prolongation.
- `Site.check` exige une permission locale explicite par compte et opération.
  Le serveur construit l’opération. `begin_confirmation` remplace le défi
  en attente de cette session. Le premier essai de `consume_confirmation`
  retire le défi sous verrou, même en cas de refus. Le vérificateur reçoit
  le défi complet et la preuve. Seul True est accepté dans le délai.
  La session est relue au retour. Le site revérifie droits et version
  avant de modifier la donnée. La correction fictive est fixe.
- `revoke(target, scope)` ferme une session par référence ou bloque localement
  un compte, un appareil ou une clé, avec suppression des défis concernés.
  Les autres sites ne reçoivent aucun événement. Chaque fragment est contrôlé
  avant émission. Une réponse commencée peut donc être tronquée.
  La vue simulée Page vide le texte au prochain contrôle en cas de refus
  ou de coupure. Aucun effacement des octets déjà transmis n’est possible.

### Portée des résultats

La recette reprend les cas de refus, correction et masquage du rapport
iPhone de CortexMemory du 26 décembre 2026. Aucune biométrie ni signature
réelle ici. FakeProvider associe une preuve aléatoire au défi en mémoire.
Le banc injecte le cookie et simule HTTPS. Il ne valide ni TLS, ni Tailscale,
ni les attributs de cookie, ni une page réelle. Aucun journal applicatif.
Les contrôles sont coopératifs dans un processus. Une révocation entre
le dernier contrôle et une sortie externe reste possible. Le redémarrage
perd aussi les blocages. Le pilote devra assurer la persistance, la liaison
transactionnelle des écritures, les délais d’inactivité, le contrôle du
canal de masquage et la reprise des invalidations. Les exigences ci-dessous
décrivent la cible, y compris les fonctions encore absentes.

## Décision proposée

Conserver le noyau hors ligne et la passerelle actuelle. Créer un adaptateur web facultatif, installable séparément. Chaque site garde son serveur, son cookie, sa base, ses secrets et son autorité métier. Le partage d’une identité entre sites est optionnel.

~~~text
Navigateur → HTTPS → serveur du site A ou B → autorisation locale → ressource
                          │                          │
                          ├─ adaptateur d’identité   └─ contrôle avant restitution
                          └─ fournisseur OIDC choisi par le site
Équipement provisionné → mTLS → passerelle robot existante
~~~

- **Site autonome.** Enrôlement contrôlé et clé d’accès sur le domaine du site ou fournisseur OIDC propre. Aucune connexion obligatoire à une instance centrale. Un site configuré pour le SSO ne bascule jamais automatiquement en mode autonome lors d’une panne.
- **Sites avec connexion commune.** Déléguer le SSO à un fournisseur OpenID Connect éprouvé. Un client par site et environnement, flux code avec PKCE S256, redirections exactes, contrôle de state et nonce. Vérifier signature, émetteur, audience, expiration et émetteur autorisé du client. Lier le compte local au couple émetteur et sujet, jamais à l’adresse électronique seule. Garder les jetons sur le serveur. Ne pas accepter un jeton d’identité comme droit d’accès à une API.
- **Site privé.** Ajouter filtrage réseau Tailscale par appareil et port, DNS et certificat valides. Vérifier le pair via une source de confiance. Bloquer les accès directs contournant la passerelle et ignorer les en-têtes d’identité fournis par le client. Pour un site public, garder les pages publiques séparées de l’administration privée.
- **Droits et restitution.** L’identité ne confère aucun rôle global. Le site vérifie l’appartenance au périmètre et le droit sur chaque objet, avant lecture, modification, envoi à un modèle et restitution. CortexPolicy peut fournir une décision via un adaptateur. Sans lui, une politique locale explicite est requise. Une décision absente ou périmée entraîne un refus.

## Contrat minimal à prototyper

| Opération côté serveur | Résultat et contraintes |
| --- | --- |
| `resolve(session, application)` | Identité vérifiée, contexte d’authentification, échéance et référence de session propres au site. Aucun droit métier embarqué. |
| `begin_confirmation(session, operation)` | Défi WebAuthn aléatoire valable au plus 60 secondes. Associer côté serveur application, personne, session, appareil vérifié si requis, action, ressource, version, destinataire et canal. Le navigateur ne fournit pas les droits. |
| `consume_confirmation(session, proof, operation)` | Vérification utilisateur obligatoire, origine et RP ID attendus, défi consommé atomiquement une fois. Recontrôler la session, les permissions et la version avant écriture. Si le fournisseur ne garantit pas la liaison à l’opération, exiger une cérémonie WebAuthn dédiée au site. |
| `revoke(target, scope)` | Distinguer déconnexion locale, retrait d’une clé, révocation d’un appareil et suspension globale. Vérifier les événements signés, dédupliquer, confirmer et réessayer les invalidations. Ne transmettre aucun contenu métier. |

Cookie opaque limité à l’hôte, Secure, HttpOnly, SameSite adapté au flux, rotation après connexion ou élévation. Protéger les mutations contre le CSRF. Aucun jeton dans le stockage web ou les journaux. Prévoir CSP restrictive, réponses sensibles non mises en cache et délais absolus et d’inactivité par site.

Pour les actions sensibles, revalidation serveur obligatoire en temps réel. En cas d’indisponibilité, refuser. Après révocation, annuler les défis et travaux différés, interdire les sorties puis notifier la page. Contrôle de secours périodique et masquage en cas de perte du canal. Le masquage ne supprime pas les copies déjà effectuées. Une révocation distribuée n’est confirmée qu’après accusés des cibles requises.

Prévoir plusieurs clés par personne, enrôlement supplémentaire après preuve récente, retrait individuel, récupération après perte et révocation des anciennes sessions. Ne jamais collecter de biométrie. Journaliser uniquement événements techniques minimaux, références opaques, résultat et horodatage.

## Tâche de réalisation et critères d’acceptation

1. **Premier lot dans CortexIdentity uniquement.** Documenter les interfaces, écrire deux consommateurs fictifs hors ligne et une suite de conformité. Prouver qu’une connexion à A fonctionne et que son cookie, son jeton et sa confirmation sont refusés par B. Vérifier le fonctionnement autonome de B quand A est arrêté. Conserver les tests robot inchangés.
2. **Pilote web facultatif.** Tester connexion, refus, expiration, changement de version, double soumission concurrente, mauvaise origine, récupération et perte du téléphone. Exiger une seule écriture par opération confirmée et zéro restitution après révocation constatée. Tester une page ouverte et une tâche en attente. Aucun réseau dans les tests unitaires.
3. **Qualification distincte.** Sur données fictives, tester deux sites HTTPS privés, un téléphone réel et un appareil non autorisé. Mesurer séparément le délai de blocage serveur et le délai de masquage. Simuler une coupure, la reprise des invalidations et le redémarrage. Vérifier les journaux et l’absence de secrets. Aucune migration des projets consommateurs sans décision propre à chacun.

Décisions à valider avant le pilote : premier site volontaire, domaines, fournisseur OIDC éventuel, règles de récupération et délai maximal de propagation. Ne pas modifier le profil de livraison multi-projet pour ce premier lot.

Références : [OpenID Connect Core](https://openid.net/specs/openid-connect-core-1_0.html), [RFC 9700](https://www.rfc-editor.org/rfc/rfc9700.html), [déconnexion par canal serveur](https://openid.net/specs/openid-connect-backchannel-1_0.html), [WebAuthn](https://www.w3.org/TR/webauthn-3/).

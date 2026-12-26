# Pistes pour CortexIdentity

## Sécurité web réutilisable

- [x] Lot 1 — [Contrat et recette hors ligne](docs/web-security.md) sur deux sites fictifs autonomes. Isolation, expiration, confirmation unique et révocation pendant la consultation.
- [x] Lot 2 — [Pilote installable](docs/web-pilot.md), WebAuthn par origine, cookies et CSRF, plusieurs clés, récupération par clé de secours, tâches en attente et masquage dans Chromium.
- [x] Lot 3 logiciel — [Persistance et banc iPhone](docs/iphone-trial.md). Chiffrement, témoin indépendant, reprise après interruption, filtrage du pair et mesures séparées.
- [ ] Avant ouverture — Définir les règles de secours, le délai de propagation et le besoin éventuel de SSO OIDC. Qualifier la séparation physique du témoin et la reprise des révocations distribuées.
- [ ] Lot 3 terrain — Qualifier deux domaines HTTPS privés sur Tailscale, un iPhone et un appareil exclu. Mesurer les délais et vérifier les reprises après coupure et redémarrage.

## Autres pistes

Ces propositions restent à discuter, sans engagement de calendrier.

- Documenter le parcours d’appairage avec un téléphone simulé.
- Tester la révocation d’une session pendant une opération sur deux sites.

[Consulter les demandes](https://github.com/tmcuh1982/CortexIdentity/issues) ou [proposer une priorité](https://github.com/tmcuh1982/CortexIdentity/issues/new/choose) en précisant comment vérifier le résultat.

# Pistes pour CortexIdentity

## Sécurité web réutilisable

- [x] Lot 1 — [Contrat et recette hors ligne](docs/web-security.md) sur deux sites fictifs autonomes. Isolation, expiration, confirmation unique et révocation pendant la consultation.
- [ ] Lot 2 — Adaptateur facultatif installable, WebAuthn par origine, cookies et CSRF, plusieurs clés et récupération. Tester les tâches en attente et le masquage dans un navigateur. Décider du fournisseur OIDC éventuel et du délai maximal de propagation.
- [ ] Lot 3 — Qualifier deux domaines HTTPS privés sur Tailscale, un iPhone et un appareil exclu. Mesurer les délais et vérifier les reprises après coupure et redémarrage.

## Autres pistes

Ces propositions restent à discuter, sans engagement de calendrier.

- Documenter le parcours d’appairage avec un téléphone simulé.
- Tester la révocation d’une session pendant une opération sur deux sites.

[Consulter les demandes](https://github.com/tmcuh1982/CortexIdentity/issues) ou [proposer une priorité](https://github.com/tmcuh1982/CortexIdentity/issues/new/choose) en précisant comment vérifier le résultat.

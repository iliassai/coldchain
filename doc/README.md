# Documentation Cold Chain

## Documents de référence à jour

- [README du dépôt](../README.md) : vue d'ensemble, installation, routes API, MQTT, tests.
- [Premier lancement local](first-run.md) : installation, `.env`, base SQLite, seed, frontend, simulateur HTTP, MQTT.
- [Contrat OpenAPI](api/openapi.yaml) : API V1 réellement implémentée (sans capteurs ni silence).
- [Smoke test API](api/smoke-test.md) : comptes de démo, connexion CSRF, vérifications par rôle, ingestion, incidents, exports.
- [Test manuel end-to-end](manual-test.md) : parcours UI + incident + admin Django.
- [Opérations](operations.md) : santé, logs, sauvegarde/restauration SQLite, rotation des secrets, limites de la démo.
- [Déploiement simple](../deploy/README.md) : VPS + domaine + Caddy + gunicorn + systemd + cron + Mosquitto + SQLite.
- [Politique de sécurité](security-policy.md) : périmètre V1, authentification broker, limites assumées de la maquette.
- [Progression / journal des décisions](progress.md) : état vérifié et décisions de périmètre.
- [Passation agent](next-agent-handoff.md) : résumé pour la suite.

## Documents historiques

Ces documents sont conservés pour traçabilité mais **ne décrivent plus l'état actuel** (capteurs, credentials, F11/silence, PostgreSQL et écrans de gestion ont été retirés — voir `progress.md`) :

- [Cahier des charges complet](cahier-des-charges-coldchain-v1.md) et [version courte](cdc-coldchain-version-courte.md) — documents de référence initiaux.
- [Rapport de cohérence](coherence-report-tp-cdc.md)
- [Architecture backend](backend-architecture.md) et [plan d'implémentation backend](backend-implementation-plan.md)
- [Passation backend précédente](next-session-backend.md)
- [Frontend : préparation](frontend-readiness.md), [plan](frontend-implementation-plan.md), [kickstart](frontend-kickstart.md)
- [Email encadrant](email-encadrant.md)
- `cahier-des-charges-coldchain-v1.md`, `cdc-coldchain-version-courte.*` et `temp/` restent la référence professorale d'origine et ne sont pas modifiés.

# Next-agent handoff (Cold Chain, état final 2026-12-19)

## État actuel

- **Backend** : dépôt `coldchain`, branche `feat/cold-chain-backend-v1` (modifications de simplification/déploiement à commiter/fusionner dans `master`). Python via `.venv/bin/python`.
- **Frontend** : dépôt séparé `coldchain-frontend`, branche `main` (modifications à commiter).
- **Périmètre Option A appliqué** : pas de capteurs/credentials, pas de F11/silence ; le réfrigérateur est l'unité de mesure ; gestion comptes/rôles/chat ID/réfrigérateurs/seuils/audit uniquement dans l'admin Django ; SQLite uniquement ; MQTT privé authentifié par mot de passe sans TLS pour la maquette.
- **Déploiement** : `deploy/README.md` contient la procédure VPS complète (Caddy, gunicorn + WhiteNoise, systemd, Mosquitto, timer notifications, `.env.production.example`, firmware ESP8266). Aucun Docker/PostgreSQL.

## Commandes utiles (depuis `coldchain/`)

```bash
.venv/bin/python manage.py check
.venv/bin/python manage.py makemigrations --check --dry-run
.venv/bin/python manage.py test                  # 30 tests OK
.venv/bin/python manage.py migrate
.venv/bin/python manage.py collectstatic --noinput
.venv/bin/python manage.py runserver 127.0.0.1:8000
```

Frontend (depuis `coldchain-frontend/`) :

```bash
bun run typecheck && bun run test && bun run lint && bun run build   # 5 tests OK
```

Seed local (SQLite + `DJANGO_DEBUG=true` + `COLDCHAIN_ALLOW_DEMO_SEED=true`) : `manage.py seed_demo_data` crée `admin/n1/n2/n3@coldchain.test` / `ColdChainDemo2026!`, 3 frigos et un incident ouvert. Ne jamais l'utiliser en production.

## Vérifié

- 30 tests backend, 5 tests frontend, typecheck/lint/build OK.
- E2E local réussi sur base SQLite temporaire avec gunicorn `DEBUG=false` et Mosquitto privé (auth + ACL) : rôles/CSRF, ingestion HTTP/legacy/MQTT, incident/timeline/acquittement/commentaire/résolution, exports CSV, 403/404/405/409 attendus, static admin WhiteNoise servie.
- Les routes supprimées (écriture frigo, création seuil par API, audit API) ne répondent plus.

## Reste à faire / précautions

1. **Déploiement réel** : suivre `deploy/README.md` sur le VPS (DNS A, ports 80/443/1883, modifier domaine/emails/secrets dans Caddyfile et `.env`). Vérifier `caddy validate`, les services systemd, puis un cycle réel avec le firmware ESP8266 dans la chambre.
2. **Telegram réel** : configurer `TELEGRAM_BOT_TOKEN` et les chat IDs dans **Admin → Operator profiles** ; l'E2E local a simulé l'état `SENT` en base pour tester acquittement/commentaire.
3. **Secrets** : révoquer/renouveler les secrets présents dans d'anciens commits Git et nettoyer l'historique avant publication ; `.env`, `secrets.h`, `mosquitto.passwd`, `db-v2.sqlite3` ne doivent jamais être commités.
4. **Git** : commiter les modifications backend sur `feat/cold-chain-backend-v1` puis fusionner dans `master` ; commiter le frontend sur `main`.
5. **Ne pas modifier** les CDC historiques (`doc/cahier-des-charges-coldchain-v1.md`, `doc/cdc-coldchain-version-courte.*`, `temp/`).

## Références

- [`README.md`](../README.md)
- [`deploy/README.md`](../deploy/README.md)
- [`doc/progress.md`](progress.md)
- [`doc/first-run.md`](first-run.md)
- [`doc/api/openapi.yaml`](api/openapi.yaml)
- [`doc/api/smoke-test.md`](api/smoke-test.md)
- [`doc/operations.md`](operations.md)
- [`doc/security-policy.md`](security-policy.md)

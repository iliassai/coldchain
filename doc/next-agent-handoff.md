# Next-agent handoff (Cold Chain, état au 2026-12-20)

## État actuel

- **Backend** : dépôt `coldchain`, branche `master` (dernier commit avant validation capteur : `06f69fc fix(mqtt): make measured_at optional for sensor payloads`). Python via `.venv/bin/python`.
- **Frontend** : dépôt séparé `coldchain-frontend`, branche `main`, commit `b406812 fix(ui): auto-refresh operator views without blanking data` poussé. Les écrans opérateur sondent l'API (Overview 5 s, détail frigo 5 s + historique 15 s, incidents 10 s, détail incident 5 s) sans effacer les données pendant le rechargement.
- **Firmware** : `firmware/esp8266-dht11` ; DHT11 par défaut sur **D2 / GPIO4** (`DHT_PIN 4`). Logs série limités aux changements d'état (Wi-Fi/MQTT/DHT), clé d'idempotence avec nonce aléatoire par boot (`esp8266-<chip>-<nonce>-<sequence>-<uptime>`), même clé pour retenter une lecture en échec. Compilé et téléversé sur le montage réel.
- **Périmètre Option A appliqué** : pas de capteurs/credentials, pas de F11/silence ; le réfrigérateur est l'unité de mesure ; gestion comptes/rôles/chat ID/réfrigérateurs/seuils/audit uniquement dans l'admin Django ; SQLite uniquement ; MQTT privé authentifié par mot de passe sans TLS pour la maquette.
- **Déploiement** : `deploy/README.md` contient la procédure VPS complète (Caddy, gunicorn + WhiteNoise, systemd, Mosquitto, timer notifications, `.env.production.example`, firmware ESP8266). Aucun Docker/PostgreSQL.

## Commandes utiles (depuis `coldchain/`)

```bash
.venv/bin/python manage.py check
.venv/bin/python manage.py makemigrations --check --dry-run
.venv/bin/python manage.py test                  # 31 tests OK
.venv/bin/python manage.py migrate
.venv/bin/python manage.py collectstatic --noinput
.venv/bin/python manage.py runserver 127.0.0.1:8000
```

Frontend (depuis `coldchain-frontend/`) :

```bash
bun run typecheck && bun run test && bun run lint && bun run build   # 5 tests OK
```

Seed local (SQLite + `DJANGO_DEBUG=true` + `COLDCHAIN_ALLOW_DEMO_SEED=true`) : `manage.py seed_demo_data` crée `admin/n1/n2/n3@coldchain.test` / `ColdChainDemo2026!`, 3 frigos et un incident ouvert. Ne jamais l'utiliser en production.

## Vérifié le 2026-12-20 (matériel réel + Telegram réel)

- **Tests** : 31 tests backend OK, 5 tests frontend OK, typecheck/lint/build OK.
- **Chaîne physique ESP8266 + DHT11** : mesures `23.00 °C / 49.00 %RH` reçues par MQTT avec `is_test=False` ; le DHT11 est câblé sur **D2/GPIO4**.
- **Scénario complet** :
  1. plage frigo `0–50 °C` → mesure normale, aucun incident ;
  2. plage frigo `2–8 °C` (créée via l'admin Django) + reset capteur → incident `TEMPERATURE_OUT_OF_RANGE` `OPEN` ;
  3. `dispatch_incident_notifications` → notification Telegram **réellement envoyée** (`SENT`, bot `@RemzIoTBot`, chat `9130245629`) ;
  4. connexion `n1@coldchain.test` (TECH) → acquittement (`ACKNOWLEDGED`) + commentaire, visibles dans la timeline ;
  5. plage frigo `0–50 °C` + nouvelle mesure → incident `RESOLVED` avec mesure de résolution ;
  6. `n3@coldchain.test` (CEO) → incident dans la liste `RESOLVED`, timeline `resolved`, exports `incidents.csv` et `measurements.csv` en `200 text/csv` ;
  7. journal d'audit : `threshold_policy.created`, `incident.opened`, `incident.acknowledged`, `incident.commented`, `incident.resolved`.
- **Logs série** : après reset propre, séquence unique `DHT ok at boot`, `Wi-Fi connecting…`, `Connecting to MQTT broker…`, `MQTT connected.`, `Publishing…`, `Wi-Fi connected…` ; aucun spam de retry. Les éventuels octets illisibles au tout début viennent du boot ROM ESP8266 (74880 bauds) et non du firmware.
- **Idempotence** : un reset génère une nouvelle clé grâce au nonce par boot ; une même lecture retentée garde la même clé.
- **E2E local antérieur** (base SQLite temporaire, gunicorn `DEBUG=false`, Mosquitto privé) toujours valide pour rôles/CSRF/ingestion HTTP/legacy/403/404/405/409/statics WhiteNoise.

## Reste à faire / précautions

1. **Déploiement réel (bloqué)** : il manque l'accès SSH au VPS, son IP et le domaine définitif. Ensuite suivre `deploy/README.md` (DNS A, ports 80/443/1883, modifier domaine/emails/secrets dans Caddyfile et `.env`, `caddy validate`, services systemd, collectstatic, migrate, créer les comptes via l'admin, pointer `MQTT_HOST` du firmware vers le domaine/IP public et refaire un cycle réel).
2. **Telegram en production** : le token et le chat ID actuels sont configurés dans le `.env` local et en base ; les remettre dans le `.env` du VPS et dans **Admin → Operator profiles**, avec un chat ID par rôle si besoin.
3. **Secrets** : révoquer/renouveler les secrets présents dans d'anciens commits Git et nettoyer l'historique avant publication ; `.env`, `secrets.h`, `mosquitto.passwd`, `db-v2.sqlite3` (+ WAL/SHM) ne doivent jamais être commités. Le `.env` local ne doit pas être copié tel quel en production.
4. **Git** : commiter les modifications backend/firmware/docs sur `master` et pousser ; le frontend est déjà poussé (`b406812`).
5. **Ne pas modifier** les CDC historiques (`doc/cahier-des-charges-coldchain-v1.md`, `doc/cdc-coldchain-version-courte.*`, `temp/`).
6. **Base locale** : elle contient les mesures/incidents réels du test capteur et les politiques de seuil créées via l'admin ; ce n'est pas la base de production.

## Références

- [`README.md`](../README.md)
- [`deploy/README.md`](../deploy/README.md)
- [`doc/progress.md`](progress.md)
- [`doc/first-run.md`](first-run.md)
- [`doc/api/openapi.yaml`](api/openapi.yaml)
- [`doc/api/smoke-test.md`](api/smoke-test.md)
- [`doc/operations.md`](operations.md)
- [`doc/security-policy.md`](security-policy.md)
- [`E2E_SENSOR_TEST.md`](../E2E_SENSOR_TEST.md)

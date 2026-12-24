# Cold Chain

Application Django de supervision de la chaîne du froid : un ESP8266 avec un DHT11 publie la température et l'humidité d'un réfrigérateur par **MQTT** vers un broker privé ; Django ingère les mesures, détecte les sorties de plage, ouvre/résout des incidents, notifie les opérateurs par Telegram et expose une API pour le frontend React.

```text
DHT11 → ESP8266 → Wi-Fi → broker Mosquitto → adaptateur Django (mqtt_ingest) → service d'ingestion → SQLite
                                                                                       ↑
                                                                        POST /api/v1/ingest/measurements/ (simulateur HTTP)
Frontend React (dépôt séparé) → /api/v1/ → Django
```

**Périmètre V1 (décisions de décembre 2026)** : le **réfrigérateur est l'unité de mesure** ; il n'y a pas d'entité capteur, pas de credential capteur et pas de détection de silence/perte de mesures (F11 retiré, non demandé par le professeur). La gestion des comptes, profils, rôles, réfrigérateurs, plages de température et le journal d'audit se fait dans l'**administration Django**. La base est **SQLite** en développement et pendant l'hébergement temporaire de démonstration (voir `deploy/README.md`).

## Structure du dépôt

- `accounts/` : compte utilisateur email (`User`), profil opérateur unique (`OperatorProfile`, rôles `TECH`, `MANAGER`, `CEO`), chat ID Telegram. Le superutilisateur Django est l'`ADMIN`.
- `monitoring/` : réfrigérateurs, politiques de seuil effectives dans le temps, mesures, incidents, notifications, acquittements, commentaires ; ingestion HTTP et MQTT ; exports CSV.
- `audit/` : journal d'audit en ajout seul (`AuditEvent`), consultable en lecture seule dans l'admin Django.
- `DHT/` : routes historiques (`/api/post`, `/api/get`, `/dashboard/`) et table `Dht11` conservée pour compatibilité.
- `firmware/esp8266-dht11/` : sketch Arduino du capteur MQTT (secrets dans `secrets.h` ignoré par Git).
- `deploy/` : fichiers de déploiement simple (Caddy, systemd, Mosquitto, cron, `.env` de production, procédure).
- `doc/` : documentation ; le frontend React vit dans un dépôt séparé.

## Prérequis

- Python 3.15 (voir `mise.toml`) ou Python compatible avec `requirements.txt`
- Git
- Pour le frontend : Bun

### Installation (mise + uv)

```bash
mise install
mise exec -- uv pip install -r requirements.txt
```

Alternative avec `venv` + `pip` :

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

## Configuration locale

```bash
cp .env.example .env
```

Variables principales :

| Variable | Rôle |
| --- | --- |
| `DJANGO_SECRET_KEY` | Secret Django ; remplacer par une valeur aléatoire hors développement |
| `DJANGO_DEBUG` | `true` en local |
| `DJANGO_ALLOWED_HOSTS` | Hôtes autorisés (séparés par des virgules) |
| `DJANGO_SECURE_COOKIES` | `true` derrière HTTPS |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | Origines HTTPS de confiance |
| `DJANGO_DB_NAME` | Fichier SQLite (défaut `db-v2.sqlite3`) |
| `COLDCHAIN_ALLOW_DEMO_SEED` | `true` pour autoriser `seed_demo_data` en local |
| `INGEST_TOKEN` | Jeton partagé pour l'ingestion HTTP (`Authorization: Ingest <token>`) |
| `MQTT_BROKER_HOST`, `MQTT_BROKER_PORT`, `MQTT_TOPIC_PREFIX` | Connexion de l'adaptateur MQTT |
| `MQTT_ALLOW_ANONYMOUS`, `MQTT_USERNAME`, `MQTT_PASSWORD` | Authentification broker |
| `TELEGRAM_BOT_TOKEN` | Jeton du bot Telegram (facultatif) |

## Base, admin et serveur

```bash
set -a
source .env
set +a
.venv/bin/python manage.py migrate
.venv/bin/python manage.py createsuperuser
.venv/bin/python manage.py runserver 127.0.0.1:8000
```

- Admin Django : `http://127.0.0.1:8000/admin/`
  - **Accounts → Users / Operator profiles** : comptes, rôles, chat ID Telegram.
  - **Monitoring → Refrigerators** : créer/modifier/désactiver les réfrigérateurs.
  - **Monitoring → Threshold policies → Add threshold policy** : créer une plage (globale ou par réfrigérateur) ; la politique ouverte précédente du même périmètre est clôturée automatiquement. L'admin peut aussi clôturer une politique existante en renseignant `effective_to`.
  - **Monitoring → Incidents → Simulate test reading** : simuler des lectures de test sans toucher aux données réelles.
  - **Audit → Audit events** : journal d'audit en lecture seule avec filtres.

Données de démonstration locales (SQLite uniquement, `DJANGO_DEBUG=true` et `COLDCHAIN_ALLOW_DEMO_SEED=true`) :

```bash
.venv/bin/python manage.py seed_demo_data
```

Comptes créés : `admin@coldchain.test` (`ADMIN`), `n1@coldchain.test` (`TECH`), `n2@coldchain.test` (`MANAGER`), `n3@coldchain.test` (`CEO`) — mot de passe `ColdChainDemo2026!`.

## API

Contrat : [`doc/api/openapi.yaml`](doc/api/openapi.yaml). Vérifications par rôle : [`doc/api/smoke-test.md`](doc/api/smoke-test.md).

| Méthode | Route | Utilité |
| --- | --- | --- |
| GET | `/api/v1/health/live/` | Vivacité du processus |
| GET | `/api/v1/health/ready/` | Vérifie l'accès à SQLite |
| GET | `/api/v1/auth/csrf/` | Cookie et jeton CSRF |
| POST | `/api/v1/auth/login/` | Connexion session (`email`, `password`, `X-CSRFToken`) |
| POST | `/api/v1/auth/logout/` | Déconnexion |
| GET | `/api/v1/users/me/` | Utilisateur et rôle courants (session uniquement) |
| POST | `/api/v1/ingest/measurements/` | Ingestion HTTP avec `Authorization: Ingest <token>` |
| GET | `/api/v1/refrigerators/` | Liste des réfrigérateurs avec dernière mesure, seuil et incidents ouverts |
| GET | `/api/v1/refrigerators/<uuid>/` | Détail d'un réfrigérateur |
| GET | `/api/v1/refrigerators/<uuid>/measurements/` | Historique paginé (`from`, `to`, `include_test`) |
| GET | `/api/v1/refrigerators/<uuid>/measurements/summary/` | Agrégats pour le graphique (`from` et `to` requis) |
| GET | `/api/v1/incidents/` | Incidents (`status=OPEN` par défaut ; `ALL` et `RESOLVED` accessibles à tous les opérateurs) |
| GET | `/api/v1/incidents/<uuid>/` | Détail d'un incident |
| GET | `/api/v1/incidents/<uuid>/timeline/` | Timeline (ouverture, notifications, acquittements, commentaires, résolution) |
| POST | `/api/v1/notifications/<uuid>/acknowledgements/` | Acquitter sa propre notification envoyée |
| POST | `/api/v1/notifications/<uuid>/comments/` | Commenter une notification acquittée |
| GET | `/api/v1/exports/measurements.csv` | Export CSV des mesures (tous les opérateurs) |
| GET | `/api/v1/exports/incidents.csv` | Export CSV des incidents (tous les opérateurs) |
| POST | `/api/post` | Adaptateur historique (`temp`/`hum`, `Idempotency-Key`, jeton d'ingestion) |
| GET | `/api/get` | Lit l'ancienne table `Dht11` (prototype) |

Le frontend est dans un dépôt séparé et consomme `/api/v1/` via un proxy same-origin (voir `../coldchain-frontend/README.md`).

## Ingestion MQTT (capteur)

- Topic : `coldchain/v1/refrigerators/<refrigerator-uuid>/measurements`
- Payload :

```json
{"schema_version":1,"idempotency_key":"sensor-20261218-1200","temperature":4.7,"humidity":54.0,"measured_at":"2026-12-18T12:00:00Z"}
```

- Le broker publie vers Django. L'adaptateur tourne dans un processus séparé :

```bash
set -a; source .env; set +a
.venv/bin/python manage.py mqtt_ingest
```

- Le firmware se configure dans `firmware/esp8266-dht11/secrets.h` (copié depuis `secrets.example.h`, ignoré par Git) : Wi-Fi, hôte/port MQTT, compte broker, UUID du réfrigérateur.
- En local, un broker Mosquitto avec authentification suffit ; en déploiement temporaire, le capteur distant publie vers l'IP/le domaine du serveur sur le port 1883 avec le compte broker (sans TLS, choix assumé pour la maquette — voir `deploy/README.md`).

## Notifications Telegram et planificateur

- Définir `TELEGRAM_BOT_TOKEN` ; chaque opérateur (`TECH`, `MANAGER`, `CEO`) renseigne son chat ID dans **Admin → Operator profiles** (commande utile : `.venv/bin/python manage.py list_telegram_chat_ids`).
- En production/démo, lancer chaque minute `manage.py dispatch_incident_notifications` (cron ou timer systemd fourni dans `deploy/`).
- Pour tester sans Telegram réel : `manage.py dispatch_incident_notifications --test-only` après une lecture simulée dans l'admin (préfixe `[TEST]`).

## Tests

```bash
.venv/bin/python manage.py check
.venv/bin/python manage.py makemigrations --check --dry-run
.venv/bin/python manage.py test
```

Frontend (dans `../coldchain-frontend`) : `bun run typecheck`, `bun run test`, `bun run lint`, `bun run build`.

## Déploiement

Voir [`deploy/README.md`](deploy/README.md) : un VPS, un domaine, Caddy (80/443, HTTPS automatique), gunicorn, `mqtt_ingest`, cron, Mosquitto et SQLite. Pas de Docker, pas de PostgreSQL, pas de TLS MQTT.

## Sécurité

- Ne jamais committer `.env`, la base SQLite locale, `firmware/esp8266-dht11/secrets.h` ni de vrais jetons.
- Retirer/renouveler les secrets présents dans d'anciens commits Git avant de publier le dépôt.
- Le déploiement de démonstration est temporaire : MQTT en clair avec authentification par mot de passe, SQLite, pas de TLS sur le broker. Ne pas y stocker de données réelles sensibles.
- Les routes d'écriture et l'admin Django sont réservées au superutilisateur ; les opérateurs n'ont accès qu'aux API prévues par leur rôle.

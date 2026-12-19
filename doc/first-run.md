# Guide de démarrage local (first run)

Pour installer et lancer Cold Chain sur une machine de développement avec SQLite. Pour l'hébergement de démonstration, voir `../deploy/README.md`.

## 1. Cloner et installer

```bash
git clone <url-backend> coldchain
cd coldchain

# Option mise + uv (recommandée, cf. mise.toml)
mise install
mise exec -- uv pip install -r requirements.txt

# Ou option venv + pip
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

## 2. Configurer `.env`

```bash
cp .env.example .env
```

Pour le développement local, garder :

```dotenv
DJANGO_DEBUG=true
COLDCHAIN_ALLOW_DEMO_SEED=true
DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1
DJANGO_CSRF_TRUSTED_ORIGINS=http://localhost:5173,http://127.0.0.1:5173
INGEST_TOKEN=local-dev-ingest-token
MQTT_BROKER_HOST=127.0.0.1
MQTT_BROKER_PORT=1883
MQTT_ALLOW_ANONYMOUS=true
```

Charger les variables dans le shell courant :

```bash
set -a
source .env
set +a
```

## 3. Base et données de démonstration

```bash
.venv/bin/python manage.py migrate
.venv/bin/python manage.py seed_demo_data
```

Le seed est idempotent, réservé à SQLite et nécessite `DJANGO_DEBUG=true` + `COLDCHAIN_ALLOW_DEMO_SEED=true`. Il crée :

| Email | Rôle | Mot de passe |
| --- | --- | --- |
| `admin@coldchain.test` | ADMIN (superuser) | `ColdChainDemo2026!` |
| `n1@coldchain.test` | TECH | `ColdChainDemo2026!` |
| `n2@coldchain.test` | MANAGER | `ColdChainDemo2026!` |
| `n3@coldchain.test` | CEO | `ColdChainDemo2026!` |

Ainsi que 3 réfrigérateurs, une plage globale 2–8 °C, des mesures et un incident ouvert.

## 4. Lancer Django

```bash
.venv/bin/python manage.py runserver 127.0.0.1:8000
```

- API : `http://127.0.0.1:8000/api/v1/`
- Admin Django : `http://127.0.0.1:8000/admin/` (utiliser `admin@coldchain.test`)

## 5. Frontend (dépôt séparé)

Dans `../coldchain-frontend` :

```bash
bun install
bun run dev
```

Ouvrir `http://127.0.0.1:5173` : le proxy Vite envoie `/api/`, `/admin/` et `/static/` vers Django (`127.0.0.1:8000`). Se connecter avec un compte de démonstration.

## 6. Tester l'ingestion HTTP (simulateur)

Récupérer l'UUID d'un réfrigérateur dans l'admin (ou via l'API) puis :

```bash
curl -s -X POST http://127.0.0.1:8000/api/v1/ingest/measurements/ \
  -H "Content-Type: application/json" \
  -H "Authorization: Ingest local-dev-ingest-token" \
  -d '{"refrigerator_id":"<uuid-du-frigo>","external_id":"sim-1","temperature":4.5,"humidity":55}'
```

Une mesure hors plage (par exemple `12.0`) ouvre un incident ; une mesure dans la plage le résout.

## 7. Tester MQTT (capteur ou simulateur)

Installer Mosquitto (en local, anonyme accepté pour le développement) :

```bash
# Ubuntu/Debian
sudo apt install mosquitto mosquitto-clients
# vérifier que le broker écoute sur 127.0.0.1:1883
```

Dans un terminal, lancer l'adaptateur Django :

```bash
set -a; source .env; set +a
.venv/bin/python manage.py mqtt_ingest
```

Dans un autre terminal, publier une mesure :

```bash
mosquitto_pub -h 127.0.0.1 -p 1883 \
  -t "coldchain/v1/refrigerators/<uuid-du-frigo>/measurements" \
  -m '{"schema_version":1,"idempotency_key":"mqtt-1","temperature":5.2,"humidity":50,"measured_at":"2026-12-18T15:00:00Z"}'
```

La mesure doit apparaître dans l'admin (**Monitoring → Measurements**) et dans le frontend.

## 8. Firmware ESP8266

Voir `../firmware/esp8266-dht11/README.md`. Copier `secrets.example.h` vers `secrets.h`, y mettre le Wi-Fi, l'hôte/port MQTT, le compte broker et l'UUID du réfrigérateur, puis flasher la carte.

## 9. Vérifications

```bash
.venv/bin/python manage.py check
.venv/bin/python manage.py makemigrations --check --dry-run
.venv/bin/python manage.py test
```

Le détail des rôles et des appels API est dans `api/smoke-test.md` et `api/openapi.yaml`.

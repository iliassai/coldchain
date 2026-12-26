# Smoke test API (local)

Tests manuels contre un serveur local avec la base de démonstration (`seed_demo_data`). Le contrat complet est dans `openapi.yaml`.

## Comptes de démonstration

| Email | Rôle | Usage |
| --- | --- | --- |
| `admin@coldchain.test` | ADMIN (superuser) | Lecture monitoring/historique/incidents/exports, admin Django (comptes, frigos, seuils, audit) |
| `n1@coldchain.test` | TECH | Incidents ouverts, acquittement/commentaire de ses notifications |
| `n2@coldchain.test` | MANAGER | Idem TECH (escalade à 1 h) |
| `n3@coldchain.test` | CEO | Idem + historique résolu, exports CSV, historique des incidents |

Mot de passe : `ColdChainDemo2026!`.

## 1. Santé et CSRF

```bash
curl -s http://127.0.0.1:8000/api/v1/health/live/
# {"status": "ok"}

curl -s -c /tmp/cj.txt http://127.0.0.1:8000/api/v1/auth/csrf/ | tee /tmp/csrf.json
# {"csrfToken": "..."}
```

Le cookie `csrftoken` est aussi stocké dans `/tmp/cj.txt`. Récupérer le jeton :

```bash
TOKEN=$(python -c 'import json;print(json.load(open("/tmp/csrf.json"))["csrfToken"])')
```

(ou copier la valeur affichée par la commande précédente).

## 2. Connexion session + CSRF

```bash
curl -s -c /tmp/cj.txt -b /tmp/cj.txt \
  -H "Content-Type: application/json" \
  -H "X-CSRFToken: $TOKEN" \
  -X POST http://127.0.0.1:8000/api/v1/auth/login/ \
  -d '{"email":"n3@coldchain.test","password":"ColdChainDemo2026!"}'
# {"id": ..., "email": "n3@coldchain.test", "full_name": "Demo Direction", "role": "CEO", "is_active": true}
```

Vérifier la session :

```bash
curl -s -b /tmp/cj.txt http://127.0.0.1:8000/api/v1/users/me/
```

Sans authentification, les API de lecture renvoient `403` (et `GET /api/v1/users/me/` renvoie `401`) ; le jeton d'ingestion (`Authorization: Ingest ...`) ne donne pas accès aux API de lecture (`403`). Une requête d'ingestion sans jeton ou avec un mauvais jeton renvoie `403`.

## 3. Lecture et rôles

Récupérer un UUID de réfrigérateur et un UUID d'incident depuis la réponse :

```bash
curl -s -b /tmp/cj.txt "http://127.0.0.1:8000/api/v1/refrigerators/?page_size=100"
curl -s -b /tmp/cj.txt "http://127.0.0.1:8000/api/v1/incidents/?status=OPEN"
```

| Vérification | Requête | Attendu |
| --- | --- | --- |
| TECH voit les incidents ouverts | `GET /api/v1/incidents/?status=OPEN` avec `n1` | `200` |
| TECH ne voit pas les incidents résolus | `GET /api/v1/incidents/?status=RESOLVED` avec `n1` | `403` |
| CEO voit les incidents résolus | même requête avec `n3` | `200` |
| Historique mesures | `GET /api/v1/refrigerators/<uuid>/measurements/` avec n'importe quel compte connecté | `200` |
| Agrégats graphique | `GET /api/v1/refrigerators/<uuid>/measurements/summary/?from=...&to=...` | `200` |
| Export mesures TECH | `GET /api/v1/exports/measurements.csv` avec `n1` | `403` |
| Export mesures CEO | même requête avec `n3` | `200` (`text/csv`) |
| Export incidents CEO | `GET /api/v1/exports/incidents.csv` avec `n3` | `200` (`text/csv`) |
| Admin en lecture | `GET /api/v1/incidents/?status=RESOLVED` avec `admin` | `200` |
| Admin ne peut pas acquitter | `POST /api/v1/notifications/<uuid>/acknowledgements/` avec `admin` | `403` |
| Données de test masquées | `GET /api/v1/incidents/` sans `include_test` | les incidents `is_test=true` sont absents |
| Admin — données de test | ajouter `?include_test=true` | les incidents de test apparaissent |

Exports : sans dates, tout l'historique autorisé ; sinon fournir **à la fois** `from` et `to` (ISO 8601 avec fuseau). Un seul des deux renvoie `400`.

```bash
curl -s -b /tmp/cj.txt -o /tmp/measurements.csv \
  "http://127.0.0.1:8000/api/v1/exports/measurements.csv?refrigerator=<uuid>&from=2026-12-01T00:00:00Z&to=2026-12-31T23:59:59Z"
head -1 /tmp/measurements.csv
# id,refrigerator,temperature_c,humidity_percent,measured_at,received_at,is_test
```

## 4. Ingestion HTTP (simulateur)

```bash
curl -s -i -X POST http://127.0.0.1:8000/api/v1/ingest/measurements/ \
  -H "Content-Type: application/json" \
  -H "Authorization: Ingest local-dev-ingest-token" \
  -d '{"refrigerator_id":"<uuid-du-frigo>","external_id":"sim-1","temperature":4.5,"humidity":55,"measured_at":"2026-12-18T12:00:00Z"}'
# 201 Created (200 au rejeu idempotent avec le même corps)
```

- Même `external_id` + même contenu → `200` (pas de doublon).
- Même `external_id` + contenu différent → `409`.
- Sans jeton d'ingestion ou avec un mauvais jeton → `403`.
- Mesure hors plage (ex. `12.0`) → ouvre un incident ; mesure suivante dans la plage → le résout.
- Réentraînement legacy : `POST /api/post` avec `Authorization: Ingest ...`, `Idempotency-Key: <clé>` et `{"refrigerator_id":"<uuid>","temp":"5.0","hum":"40.0"}` → `201`/`200`.

## 5. Incidents, timeline, acquittement et commentaire

1. Ouvrir un incident (mesure hors plage).
2. En tant que `n1` (TECH), appeler `GET /api/v1/incidents/<uuid>/timeline/` : la notification de niveau 1 est visible. Si elle a été envoyée (Telegram ou `dispatch_incident_notifications --test-only` pour un incident de test), l'acquitter :
   ```bash
   curl -s -b /tmp/cj.txt -H "X-CSRFToken: $TOKEN" -X POST \
     http://127.0.0.1:8000/api/v1/notifications/<notification-uuid>/acknowledgements/
   ```
   Un deuxième appel renvoie `200` avec le même acquittement.
3. Commenter la notification acquittée :
   ```bash
   curl -s -b /tmp/cj.txt -H "Content-Type: application/json" -H "X-CSRFToken: $TOKEN" \
     -X POST http://127.0.0.1:8000/api/v1/notifications/<notification-uuid>/comments/ \
     -d '{"body":"Je vérifie le frigo."}'
   ```
   Sans acquittement préalable → `409`.
4. Un autre opérateur ne peut ni acquitter ni commenter la notification d'un autre (`403`).

Rappel du calendrier : niveau 1 à l'ouverture ; niveau 2 à 1 h ou à la 4e mesure hors plage ; niveau 3 à 2 h ou à la 7e mesure hors plage (la première échéance atteinte s'applique). Les rappels continuent toutes les 20 min même après acquittement. La commande planifiée est :

```bash
.venv/bin/python manage.py dispatch_incident_notifications
```

## 6. MQTT

Avec un broker local et `manage.py mqtt_ingest` lancé :

```bash
mosquitto_pub -h 127.0.0.1 -p 1883 \
  -t "coldchain/v1/refrigerators/<uuid-du-frigo>/measurements" \
  -m '{"schema_version":1,"idempotency_key":"mqtt-smoke-1","temperature":5.2,"humidity":50,"measured_at":"2026-12-18T15:00:00Z"}'
```

Une mesure valide est acceptée ; un rejeu avec la même clé est un doublon (pas de nouvelle ligne) ; un topic ou un JSON invalide est rejeté et journalisé par l'adaptateur.

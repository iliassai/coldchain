# Progression Cold Chain — état au 20 décembre 2026

## Validation du 20 décembre 2026 (capteur réel + Telegram réel)

- **Chaîne physique ESP8266 + DHT11** : capteur câblé sur **D2 / GPIO4** (`DHT_PIN 4`) ; mesures réelles `23.00 °C / 49.00 %RH` reçues par MQTT (`is_test=False`).
- **Scénario complet validé sur la base locale** : plage frigo `0–50 °C` → mesure normale sans incident ; plage `2–8 °C` via l'admin → nouvelle mesure hors plage, incident `TEMPERATURE_OUT_OF_RANGE` `OPEN` ; notification Telegram **réellement envoyée** (`SENT`, bot `@RemzIoTBot`) ; acquittement + commentaire avec `n1` (TECH) → `ACKNOWLEDGED` ; retour plage `0–50 °C` + nouvelle mesure → incident `RESOLVED` ; `n3` (CEO) voit l'incident résolu, la timeline `resolved` et les exports CSV ; audit Django complet (`threshold_policy.created`, `incident.opened`, `incident.acknowledged`, `incident.commented`, `incident.resolved`).
- **Firmware** : logs série limités aux changements d'état (Wi-Fi/MQTT/DHT) avec anti-rebond ; clé d'idempotence enrichie d'un nonce aléatoire par boot pour qu'un reset crée une nouvelle mesure (corrige un doublon observé quand uptime et séquence coïncidaient) ; une lecture en échec est retentée avec la même clé. Séquence de boot propre vérifiée : `DHT ok at boot`, `Wi-Fi connecting…`, `Connecting to MQTT broker…`, `MQTT connected.`, `Publishing…`, `Wi-Fi connected…`.
- **Frontend** : actualisation automatique sans blanchiment (`useAsync` stale-while-revalidate + `pollMs`, `cache: "no-store"`) sur Overview (5 s), détail frigo (5 s / historique 15 s), incidents (10 s) et détail incident (5 s) ; commit `b406812` poussé sur `main` ; typecheck, 5 tests, lint et build OK.
- **Tests** : backend `manage.py check` OK, `makemigrations --check --dry-run` sans changement, **31 tests OK**.
- **Encore bloqué** : le déploiement sur le VPS réel (accès SSH/IP/domaine non fournis) ; voir `deploy/README.md`.

## Décision de périmètre (Option A)

- **F11 / silence 40 min retiré** : non demandé par le professeur ; aucune détection de perte de mesures.
- **Capteurs et credentials capteur supprimés** : le **réfrigérateur est l'unité de mesure** (UUID dans le topic MQTT et dans le payload d'ingestion HTTP).
- **Gestion via l'admin Django uniquement** : comptes, profils/rôles (`TECH`, `MANAGER`, `CEO`), chat ID Telegram, réfrigérateurs, plages de température et journal d'audit. Le frontend n'a aucun écran de gestion.
- **Frontend strictement CDC** : login, vue d'ensemble, détail réfrigérateur + graphique, incidents, timeline avec acquittement/commentaire, exports CSV.
- **SQLite uniquement** (développement et déploiement de démonstration), avec WAL + timeout ; PostgreSQL/`psycopg` retirés.
- **MQTT sans TLS** sur broker privé Mosquitto authentifié par mot de passe (compte partagé `coldchain-device`, ACL limitée aux topics de mesures). Choix assumé pour la soutenance et quelques jours d'hébergement.
- **Déploiement simple** : 1 VPS, 1 domaine, Caddy (80/443, HTTPS automatique, même origine), gunicorn 1 worker, WhiteNoise pour les statiques admin, Mosquitto, timer systemd pour les notifications, SQLite. Pas de Docker.

Les CDC historiques (`doc/cahier-des-charges-coldchain-v1.md`, `doc/cdc-coldchain-version-courte.*`, `temp/`) n'ont pas été modifiés ; les autres documents de conception dépassés portent un bandeau « Document historique ».

## Travaux réalisés

| Domaine | Changement |
| --- | --- |
| Base | `projet/settings.py` : SQLite seulement, `OPTIONS` WAL + timeout 20 s, `STATIC_ROOT = staticfiles/` ; `requirements.txt` sans psycopg ; `monitoring/test_postgres.py` supprimé ; `.env.example` nettoyé |
| Admin seuils | `ThresholdPolicyReplaceForm` + route admin `ThresholdPolicyAdmin.add/` qui clôture l'ancienne politique du même périmètre, crée la nouvelle avec `created_by` et journalise l'audit ; test `ThresholdAdminTests` |
| Nettoyage backend | Retiré les écritures API réfrigérateurs (`POST`/`PATCH`), la création de politique de seuil par API, l'API audit (`audit/views.py`, `permissions.py`, `serializers.py`) et les serializers/tests associés |
| Nettoyage frontend | Retiré l'édition de plage, le statut `SILENCIEUX`, le helper `canSeeMeasurementHistory` ; `auth-context.ts` extrait pour le Fast Refresh ; `useAsync` et `IncidentDetail` corrigés pour les warnings lint |
| Déploiement | Ajout de `deploy/` : `Caddyfile`, `coldchain-web.service`, `coldchain-mqtt.service`, `coldchain-notifications.service` + `.timer`, `mosquitto.conf`, `mosquitto.acl`, `.env.production.example`, `README.md` pas-à-pas ; ajout de `gunicorn` et `whitenoise` |
| Documentation | README, `doc/first-run.md`, `doc/api/openapi.yaml`, `doc/api/smoke-test.md`, `doc/manual-test.md`, `doc/operations.md`, `doc/security-policy.md`, `doc/README.md` réécrits ; liens cassés et `patch_tests.sh` supprimés |

## Vérifications effectuées

- **Backend** : `.venv/bin/python manage.py check` OK ; `makemigrations --check --dry-run` sans changement ; **31 tests OK** (30 au 19 décembre, +1 pour `measured_at` optionnel côté MQTT).
- **Frontend** (`coldchain-frontend`) : `bun run typecheck` OK ; **5 tests Vitest OK** ; `bun run lint` sans warning ; `bun run build` OK.
- **Static admin en mode production** : `collectstatic` puis gunicorn avec `DJANGO_DEBUG=false` sert `/static/admin/css/base.css` en `200 text/css` via WhiteNoise.
- **Validation end-to-end locale** (base SQLite temporaire, gunicorn `DEBUG=false`, Mosquitto temporaire avec mot de passe + ACL) :
  - seed des 4 comptes (`admin`, `n1`, `n2`, `n3`) et 3 réfrigérateurs ;
  - CSRF, login session des 4 rôles, `/users/me/`, restrictions 403/404/405/409 attendues ;
  - résumé/historique des mesures, matrice des rôles incidents et exports CSV (en-têtes exacts) ;
  - ingestion HTTP : `201`, rejeu idempotent `200`, conflit `409` ; adaptateur legacy `/api/post` (`201`/`200`) ; jeton absent/invalide `403` ;
  - ouverture d'incident, timeline, commentaire avant acquittement `409`, acquittement `201` puis `200`, commentaire `201`, résolution par mesure dans la plage, visibilité CEO et timeline `resolved` ;
  - MQTT : anonyme et mauvais mot de passe refusés, mesure acceptée, doublon sans nouvelle ligne, payload invalide rejeté ;
  - suppression confirmée des routes d'écriture frigo (`405`), de création de seuil (`404`) et d'audit API (`404`).
  - L'envoi Telegram réel, initialement simulé le 19 décembre, a été validé le 20 décembre avec le capteur physique.
- **Non vérifié localement** : déploiement réel sur un VPS avec Caddy/Let's Encrypt et systemd (fichiers fournis et procédure détaillée dans `deploy/README.md`) ; en attente de l'accès VPS et du domaine.

## Points d'attention

- Les secrets présents dans d'anciens commits Git doivent être révoqués/renouvelés et l'historique nettoyé avant publication ; ne jamais committer `.env`, `firmware/esp8266-dht11/secrets.h`, `mosquitto.passwd` ou la base SQLite.
- En production : `DJANGO_DEBUG=false`, `COLDCHAIN_ALLOW_DEMO_SEED=false`, `DJANGO_SECURE_COOKIES=true`, `MQTT_ALLOW_ANONYMOUS=false`, `DJANGO_ALLOWED_HOSTS` et `DJANGO_CSRF_TRUSTED_ORIGINS` sur le domaine réel.
- Le cron de notifications est remplacé par `coldchain-notifications.timer` (chaque minute) ; lancer `dispatch_incident_notifications --test-only` pour tester sans Telegram réel.
- Le dépôt frontend est séparé (`coldchain-frontend`, branche `main`).

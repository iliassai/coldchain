# Opérations (déploiement de démonstration simple)

Le déploiement cible est volontairement minimal : un VPS, un domaine, Caddy, gunicorn, Mosquitto et **SQLite**. La procédure complète et les fichiers prêts à l'emploi sont dans [`../deploy/README.md`](../deploy/README.md).

## Santé et logs

- `GET /api/v1/health/live/` : le processus Django répond.
- `GET /api/v1/health/ready/` : vérifie l'accès à la base SQLite (`503` si indisponible).
- Les requêtes HTTP et l'adaptateur MQTT écrivent des logs JSON sur stdout ; les collecter avec `journalctl -u coldchain-web` et `journalctl -u coldchain-mqtt`.
- L'admin Django a son CSS/JS servis depuis `STATIC_ROOT` (`staticfiles/`) par WhiteNoise après `manage.py collectstatic` (Caddy proxifie `/static/` vers Django).

## Base SQLite

- Fichier par défaut : `db-v2.sqlite3` (chemin configurable via `DJANGO_DB_NAME`). Activer `WAL` et un timeout de 20 s est déjà configuré dans `settings.py`.
- Lancer gunicorn avec **1 worker** (ou 2 maximum) pour limiter la contention d'écriture.
- Sauvegarde (serveur arrêté ou via l'outil sqlite3) :

```bash
systemctl stop coldchain-web coldchain-mqtt
cp db-v2.sqlite3 backups/db-v2-$(date +%F-%H%M).sqlite3
systemctl start coldchain-web coldchain-mqtt
```

- Restauration : arrêter les services, remettre le fichier sauvegardé à la place de `db-v2.sqlite3`, redémarrer, vérifier `/api/v1/health/ready/` et l'admin.
- Ne pas utiliser `flush` ni recréer la base de production pour appliquer une migration : déployer le code puis lancer `manage.py migrate`.
- `seed_demo_data` est réservé au développement local (SQLite + `DJANGO_DEBUG=true` + `COLDCHAIN_ALLOW_DEMO_SEED=true`). Sur le serveur de démonstration, créer les données dans l'admin (ou copier une base locale déjà remplie avant le démarrage).

## Services à faire tourner

| Service | Commande | Remarque |
| --- | --- | --- |
| Web | `gunicorn projet.wsgi:application --bind 127.0.0.1:8000 --workers 1` | Caddy fait le reverse proxy et sert le frontend statique |
| Adaptateur MQTT | `.venv/bin/python manage.py mqtt_ingest` | Processus long, redémarré par systemd |
| Notifications | `.venv/bin/python manage.py dispatch_incident_notifications` | Les alertes liées à une mesure sont envoyées après validation de la transaction ; cron/timer chaque minute pour les rappels, escalades et nouvelles tentatives |
| Broker | `mosquitto` | Écoute sur 1883 avec authentification mot de passe |

## Rotation des secrets

- `DJANGO_SECRET_KEY` : générer une nouvelle valeur aléatoire, la placer dans `.env`, redémarrer le service web (les sessions existantes peuvent être invalidées).
- `INGEST_TOKEN` : remplacer dans `.env`, redémarrer le web, mettre à jour les simulateurs.
- Mot de passe MQTT : mettre à jour le fichier `mosquitto_passwd` et redémarrer Mosquitto ; mettre à jour `MQTT_USERNAME/MQTT_PASSWORD` de l'adaptateur (`.env`) et `secrets.h` du firmware.
- `TELEGRAM_BOT_TOKEN` : remplacer dans `.env`, redémarrer le web et le cron.
- Ne jamais committer `.env`, `secrets.h` ni les fichiers de mots de passe du broker.

## Limites connues de la démo

- **SQLite** : adapté à quelques réfrigérateurs et quelques utilisateurs ; `select_for_update` est ignoré par SQLite. Pas de haute disponibilité.
- **MQTT sans TLS** : le mot de passe broker et les mesures circulent en clair. Accepté pour la soutenance et quelques jours d'hébergement ; ne pas réutiliser ce compte ailleurs et ne pas exposer de données sensibles.
- Pas de notifications mobiles (Telegram uniquement), pas de F11/silence, pas d'entité capteur.

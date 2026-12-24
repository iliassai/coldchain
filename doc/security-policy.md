# Politique de sécurité (V1 — déploiement de démonstration)

**Date :** 19 décembre 2026 · **Périmètre :** maquette locale et hébergement temporaire pour la soutenance.

## Modèle retenu

- Le réfrigérateur est l'unité de mesure ; il n'y a **ni entité capteur, ni credential capteur**.
- Le capteur ESP8266 publie la température et l'humidité par **MQTT** vers un broker **privé authentifié par mot de passe** (compte partagé `coldchain-device`). L'identité du réfrigérateur est portée par l'UUID du topic :
  `coldchain/v1/refrigerators/<refrigerator-uuid>/measurements`.
- Le broker n'est jamais anonyme (`allow_anonymous false`). L'adaptateur Django (`manage.py mqtt_ingest`) souscrit au topic, valide le topic et le payload, puis appelle le même service d'ingestion que l'HTTP.
- Aucun client MQTT n'écrit directement dans la base ; seul le service d'ingestion crée mesures/incidents.
- L'ingestion HTTP (simulateur/compatibilité) exige `Authorization: Ingest <INGEST_TOKEN>` ; ce jeton donne uniquement accès à l'ingestion, jamais aux API de lecture.

## Accès humains

- Authentification navigateur : session Django + CSRF (`/api/v1/auth/csrf/`, `/api/v1/auth/login/`, `/api/v1/auth/logout/`). Mots de passe hashés par Django.
- Rôles : le superutilisateur Django (`ADMIN`) accède uniquement à `/admin/` ; les profils opérateurs uniques sont `TECH`, `MANAGER`, `CEO`.
- La gestion des comptes, profils, rôles, réfrigérateurs, plages de température et le journal d'audit se fait **uniquement dans l'admin Django**, réservé au superutilisateur.
- Les trois rôles opérateurs ont les mêmes accès de lecture à la plateforme, à l'historique et aux exports. Chaque opérateur ne peut acquitter ou commenter que ses propres notifications.
- Les actions significatives sont tracées dans `AuditEvent` (append-only, lisible dans l'admin, métadonnées sans secrets).

## Secrets

- Jamais dans Git : `.env`, `firmware/esp8266-dht11/secrets.h`, fichier `mosquitto_passwd`, base SQLite locale.
- Générer `DJANGO_SECRET_KEY` et `INGEST_TOKEN` aléatoires avant tout hébergement ; mot de passe broker dédié à la démo.
- Des secrets d'anciens commits ont été signalés : les révoquer/renouveler et nettoyer l'historique avant publication.

## Limites assumées (temporaires)

- **MQTT sans TLS** : le mot de passe broker et les mesures transitent en clair sur le port 1883. Accepté pour la soutenance et quelques jours d'hébergement ; ne pas réutiliser ce compte ni envoyer de données réelles sensibles.
- **SQLite** en production de démonstration : sauvegardes par copie du fichier, un seul serveur, pas de haute disponibilité.
- **Pas de détection F11/silence** ni de gestion des capteurs : choix de périmètre validé, non demandé par le professeur.
- Pas de notifications mobiles (Telegram uniquement), pas de TLS broker, pas de file d'attente.
- `runserver` et `DEBUG=true` sont réservés au local ; en hébergement, utiliser gunicorn, `DEBUG=false`, HTTPS via Caddy et cookies sécurisés.

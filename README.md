# Cold Chain

Application Django pour le projet IoT **Cold Chain** : recevoir les mesures de température et d’humidité d’un capteur relié à un ESP8266, les enregistrer dans SQLite et les consulter par API ou dans un tableau de bord.

## Fonctionnement

```text
DHT11 → ESP8266/NodeMCU → Wi-Fi → broker MQTT → adaptateur → API Django → SQLite → tableau de bord
```

- `monitoring/models.py` définit les réfrigérateurs, capteurs, identifiants capteur, seuils et mesures.
- `monitoring/` authentifie les requêtes capteur et enregistre les mesures de façon idempotente.
- `accounts/` définit le compte utilisateur email et les rôles.
- `DHT/` conserve les anciens chemins API pendant la migration.
- `firmware/esp8266-dht11/` contient le sketch ESP8266 MQTT, sans secrets versionnés.
- Le frontend React/TypeScript est un projet séparé; ce dépôt contient l’API backend, le firmware et leur documentation.
- `DHT/templates/DHT/dashboard.html` affiche la dernière mesure.
- `projet/` contient la configuration Django.

> `temp/IOT_MQTT/` et `temp/esp8266_dht_led.ino` sont le TP MQTT fourni par l'encadrant. Ils servent de référence pédagogique. MQTT est le transport V1 du capteur : l'UUID du topic identifie le capteur, mais le broker doit être privé et authentifié, et l'adaptateur doit réutiliser le même service métier (identité, idempotence, seuils, incidents) sans écrire directement dans les modèles. Le compte capteur partagé est accepté en V1 ; les credentials par capteur et les ACL par topic sont l'évolution V2. La commande de LED du TP est hors périmètre. Voir `doc/security-policy.md`.

## Documentation de projet

- `doc/cahier-des-charges-coldchain-v1.md` — cahier des charges détaillé (v1.3).
- `doc/cdc-coldchain-version-courte.md` / `.pdf` — version courte destinée à l'encadrant.
- `doc/progress.md` — état vérifié et prochaines tâches backend.
- `doc/first-run.md` — guide pas-à-pas après le clonage : installation, `.env`, base, serveur, données de démo, capteur et tests.
- `doc/next-session-backend.md` — passation pour le choix de l'hébergement et l'authentification du navigateur.
- `doc/api/openapi.yaml` / `doc/api/smoke-test.md` — contrat API, données locales de démonstration et vérification par rôle.
- `doc/frontend-kickstart.md` — démarrage du frontend React/mock (CDC expliqué, écrans, formes d'API, fixtures).
- `doc/security-policy.md` — modèle de confiance MQTT et risques acceptés.
- `doc/backend-architecture.md`, `doc/backend-implementation-plan.md` — architecture et plan backend.
- `doc/frontend-readiness.md`, `doc/frontend-implementation-plan.md` — portée frontend.

Le projet applique les règles d'identité du TP : `User` porte la connexion, un profil `OperatorProfile` optionnel et un-à-un porte le rôle TECH/MANAGER/CEO, et seul le superutilisateur gère les comptes dans Django admin. Les graphiques sont accessibles à tout compte connecté ; les incidents nécessitent un profil opérateur. Les changements de rôles et migrations sont en cours d'application et de vérification ; consultez `doc/coherence-report-tp-cdc.md` et `doc/progress.md` avant toute mise à jour de base. Le frontend React est un projet séparé relié à l'API par le proxy same-origin.

## Prérequis sous Linux

- Git
- Python compatible avec les versions indiquées dans `requirements.txt`

### Option utilisée par ce dépôt : mise + uv

Le fichier `mise.toml` sélectionne Python `3.15.2` et configure automatiquement l’environnement `.venv`. Depuis la racine du dépôt :

```bash
mise install
mise exec -- uv pip install -r requirements.txt
```

`_.python.venv = { path = ".venv", create = true }` demande à mise de créer `.venv` s’il n’existe pas, puis de l’activer dans les shells initialisés avec mise et dans `mise exec`. uv installe les dépendances dans cet environnement. Il n’est pas nécessaire de lancer `uv venv` séparément.

### Option standard : Python `venv` + pip

Si tu ne veux pas utiliser mise, crée l’environnement avec Python et installe les mêmes dépendances avec pip :

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

Cette option utilise le Python système (`python3`) au lieu de la version sélectionnée dans `mise.toml`.

### Autre option : uv sans mise

Si Python et uv sont déjà installés, uv peut créer l’environnement et installer les dépendances :

```bash
uv venv --python python3 .venv
uv pip install --python .venv/bin/python -r requirements.txt
source .venv/bin/activate
```

Ces méthodes sont alternatives : choisis-en une seule pour créer l’environnement et installer les dépendances.

## Configuration locale

Copier le modèle de variables d’environnement et le modifier localement :

```bash
cp .env.example .env
```

Le secret Django de développement fourni dans `.env.example` est uniquement un exemple local. Remplacez-le par une valeur aléatoire avant tout partage ou déploiement (par exemple avec `python -c 'import secrets; print(secrets.token_urlsafe(50))'`). Le fichier `.env` est ignoré par Git. Le bot Telegram utilise `TELEGRAM_BOT_TOKEN`; chaque utilisateur opérateur doit aussi avoir son identifiant de chat Telegram configuré par un administrateur.

La configuration utilise `db-v2.sqlite3`. L’ancienne base `db.sqlite3` est conservée telle quelle car elle contient l’historique du prototype et a déjà appliqué les migrations Django avec le modèle utilisateur par défaut. Ne pointez pas la nouvelle version vers cette ancienne base : le changement vers `AUTH_USER_MODEL` nécessite une base fraîche ou un plan de migration de données explicite. Les mesures de l’ancienne table `Dht11` ne sont pas automatiquement copiées dans le nouveau modèle `Measurement`.

Charger les variables dans le terminal courant puis initialiser la nouvelle base SQLite :

```bash
set -a
source .env
set +a
python manage.py migrate
```

Créer un compte d’administration si nécessaire :

```bash
python manage.py createsuperuser
```

## Démarrer le serveur

Pour un accès depuis l’ordinateur uniquement :

```bash
python manage.py runserver
```

Pour recevoir les mesures d’un ESP8266 sur le même réseau Wi-Fi, définir `DJANGO_ALLOWED_HOSTS` avec l’adresse IP locale du PC (par exemple `192.168.1.20`) dans `.env`, puis redémarrer Django en écoutant sur le réseau :

```bash
python manage.py runserver 0.0.0.0:8000
```

Autorisez le port 8000 dans le pare-feu Linux uniquement sur le réseau local de confiance, si nécessaire. Le PC et l’ESP8266 doivent être connectés au même réseau. Dans le programme ESP8266, utiliser l’adresse IP du PC, jamais `localhost` ou `127.0.0.1`.

## Routes de l’application

| Méthode | Adresse | Utilité |
| --- | --- | --- |
| GET | `http://127.0.0.1:8000/api/v1/auth/csrf/` | Obtenir le cookie et le jeton CSRF du navigateur |
| POST | `http://127.0.0.1:8000/api/v1/auth/login/` | Connecter un opérateur (`email`, `password`, en-tête `X-CSRFToken`) et créer la session |
| POST | `http://127.0.0.1:8000/api/v1/auth/logout/` | Fermer la session courante |
| POST | `http://127.0.0.1:8000/api/v1/ingest/measurements/` | Enregistrer une mesure avec `external_id`, `temperature`, `humidity` et `measured_at` |
| GET | `http://127.0.0.1:8000/api/v1/incidents/` | Lister les incidents ouverts visibles; filtres `status`, `kind`, `refrigerator`, `from`, `to`, pagination `page`/`page_size` |
| GET | `http://127.0.0.1:8000/api/v1/incidents/<uuid>/` | Consulter un incident et ses mesures déclenchante/résolutive et seuil |
| GET | `http://127.0.0.1:8000/api/v1/incidents/<uuid>/timeline/` | Consulter l’ouverture, les accusés de lecture, commentaires et résolution |
| POST | `http://127.0.0.1:8000/api/v1/notifications/<uuid>/acknowledgements/` | Accuser réception d’une notification envoyée (une fois par notification) |
| POST | `http://127.0.0.1:8000/api/v1/notifications/<uuid>/comments/` | Ajouter un commentaire à une notification acquittée (champ JSON `body`) |
| POST | `http://127.0.0.1:8000/api/post` | Adaptateur legacy : corps `temp`/`hum`, même service sécurisé |
| GET | `http://127.0.0.1:8000/api/get` | Lire les anciennes mesures de la table `Dht11` au format `temp`/`hum`/`dt` |
| GET | `http://127.0.0.1:8000/dashboard/` | Afficher le tableau de bord |
| GET | `http://127.0.0.1:8000/admin/` | Ouvrir l’administration Django |

Le tableau de bord `/dashboard/` est une page statique de développement pendant la construction de l’API de monitoring; elle ne lance pas de requêtes répétées. Les mesures du capteur sont visibles dans `/admin/` sous **Monitoring → Measurements**. Le tableau de bord sera raccordé au nouveau modèle lors d’une tâche frontend/API ultérieure.

Pour tester les seuils et le cycle d’incident sans attendre le capteur, un administrateur peut ouvrir `/admin/` → **Monitoring → Incidents** → **Simulate test reading**. La première lecture hors plage ouvre un incident de test à `t=0`. Chaque lecture test suivante avance le même incident de 20 minutes simulées tout en gardant des horodatages de mesure croissants. Ainsi, la lecture 4 atteint `t=60` et ajoute le niveau 2; la lecture 7 atteint `t=120` et ajoute le niveau 3. Envoyez une lecture dans la plage pour tester les mises à jour finales de tous les niveaux atteints. Les mesures et incidents simulés portent le marqueur **is test**; ils restent séparés des incidents réels et ne modifient pas le dernier contact du capteur.

Les routes d’incidents exigent une authentification humaine Django (session ou HTTP Basic; utiliser HTTPS hors développement). Les niveaux 1 et 2 voient uniquement les incidents ouverts; le niveau 3 et l’administrateur peuvent consulter l’historique résolu. Chaque notification Telegram envoyée possède son propre acquittement et sa propre fenêtre de 20 minutes. Les rappels suivants restent dus même si le précédent a été acquitté. Sans acquittement avant l’échéance, la notification apparaît comme **missed** dans la timeline. Un commentaire est associé à une notification acquittée. Tous les niveaux voient les notifications, acquittements et commentaires de la timeline d’un incident ouvert. Les incidents de test administrateur sont exclus de l’API opérateur.

Le planificateur envoie le niveau 1 à l’ouverture puis toutes les 20 minutes; le niveau 2 commence à 60 minutes; le niveau 3 commence à 120 minutes. En plus, chaque nouvelle lecture chronologiquement plus récente reçue pendant un incident ouvert crée une notification pour chaque opérateur actif des niveaux déjà atteints. Une lecture qui résout l’incident envoie une mise à jour finale aux opérateurs déjà notifiés; elle ne déclenche pas un nouveau niveau au moment même de la résolution. Si une lecture et un rappel planifié arrivent dans la même minute, la mise à jour de lecture remplace le rappel pour éviter le doublon. Les lectures rejouées ou périmées ne créent pas de notification. Pour configurer Telegram, définir `TELEGRAM_BOT_TOKEN`, demander à chaque opérateur d’envoyer `/start` au bot, puis lancer `.venv/bin/python manage.py list_telegram_chat_ids`. Saisir les chat IDs affichés dans `/admin/` → **Accounts → Users**.

Après chaque lecture simulée, lancez la commande ci-dessous pour envoyer les notifications de test en attente (ou configurez le planificateur); elle n’envoie aucune notification d’incident réel :

```bash
.venv/bin/python manage.py dispatch_incident_notifications --test-only
```

Le message Telegram porte le préfixe `[TEST]`. Pour tester le niveau 1, choisir un âge `0`; pour les niveaux 1 et 2, choisir `61`; pour les trois niveaux, choisir `121`. L’option `--test-only` ne planifie ni ne modifie les notifications réelles. Les routes API cachent les incidents test par défaut; ajouter `?include_test=true` pour les consulter et acquitter/commenter une notification test.

En production ou développement avec de vraies notifications, exécuter la commande sans `--test-only` chaque minute avec cron ou un ordonnanceur équivalent :

```cron
* * * * * cd /chemin/vers/coldchain && .venv/bin/python manage.py dispatch_incident_notifications
```

La commande matérialise les rappels dus, envoie les notifications, réessaie les erreurs temporaires et marque les notifications envoyées sans acquittement comme manquées à l’échéance.

Avant l’ingestion, créer dans `/admin/` un réfrigérateur, un capteur lié et une politique de seuil globale (ou spécifique). Puis générer un identifiant capteur à usage unique :

```bash
python manage.py issue_sensor_credential <sensor-uuid>
```

Cette valeur sert au simulateur HTTP et au chemin de compatibilité. Le firmware MQTT n’utilise pas cet identifiant : il publie sur `coldchain/v1/sensors/<sensor-uuid>/measurements` avec l’UUID du capteur et un compte broker authentifié. Pour le simulateur HTTP, envoyer l’en-tête `Authorization: Sensor <uuid>.<secret>` et un `external_id` stable et unique par mesure; réutiliser le même identifiant lors d’une nouvelle tentative. Voir `firmware/esp8266-dht11/README.md` et `doc/sensor-onboarding.md` pour le broker et les secrets du firmware.

Exemple moderne :

```json
{"external_id":"sensor-seq-1042","temperature":4.7,"humidity":54.0,"measured_at":"2026-11-21T12:00:00Z"}
```

Pour conserver le corps historique à `/api/post`, envoyer `{"temp":24.5,"hum":54.0}` avec le même en-tête d’authentification et `Idempotency-Key: sensor-seq-1042`. Le chemin reste compatible, mais les anciennes requêtes anonymes ne sont plus acceptées. La réponse legacy conserve les champs `temp`, `hum` et `dt`; la mesure est stockée dans `Measurement`, pas dans l’ancienne table `Dht11`. Une création renvoie `201`, un rejeu idempotent renvoie `200`.

## Frontend (projet séparé)

Aucun code frontend n’est versionné dans ce dépôt. L’application React est maintenue dans son propre dépôt et consomme `/api/v1/` via le proxy same-origin. La configuration d’authentification, les écrans et la portée des tests sont décrits dans `doc/frontend-implementation-plan.md` et `doc/frontend-readiness.md`. Les comptes et données de démonstration sont dans `doc/api/smoke-test.md`.

Pour tester uniquement le backend et le capteur, suivre `doc/first-run.md`.

## Vérification

```bash
python manage.py check
python manage.py showmigrations
python manage.py test
```

La base `db-v2.sqlite3` est créée localement lors de `migrate` et n’est pas destinée à être versionnée. Les dépendances Python sont décrites dans `requirements.txt`.

## Sécurité

- Ne pas committer `.env`, la base locale ou des identifiants Wi-Fi, e-mail, Telegram et API.
- Les alertes Telegram sont envoyées par la commande planifiée si le jeton et les chat IDs sont configurés. Les alertes e-mail ne sont pas implémentées.
- `runserver` est le serveur de développement Django ; ne pas l’exposer à Internet ni l’utiliser en production.
- Le dépôt contient actuellement des secrets dans un ancien commit Git. Le retrait du code ne supprime pas les valeurs de l’historique : révoquez/renouvelez immédiatement le mot de passe d’application Gmail et le jeton Telegram, puis nettoyez l’historique avant de publier ou partager le dépôt.

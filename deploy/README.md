# Déploiement simple sur un VPS (démonstration)

Cible : **1 VPS, 1 domaine**, sans Docker, sans PostgreSQL, sans TLS MQTT.

```text
Navigateur / ESP8266 (chambre)
        │  HTTPS 443 (Caddy)              │  MQTT 1883 (mot de passe, en clair)
        ▼                                ▼
   Caddy ──► gunicorn 127.0.0.1:8000   Mosquitto 0.0.0.0:1883
        │        │                        ▲
        │        ├── SQLite (db-v2.sqlite3)
        │        └── manage.py mqtt_ingest ─┘
        └── /opt/coldchain/frontend/dist (build React)
```

Remplacer dans les commandes et fichiers :

- `coldchain.example.com` : le domaine réel ;
- `admin@example.com` : l'email de Let's Encrypt ;
- les secrets `DJANGO_SECRET_KEY`, `INGEST_TOKEN`, mot de passe Mosquitto et `TELEGRAM_BOT_TOKEN` ;
- les URL des dépôts Git.

Prérequis : VPS Linux (Debian/Ubuntu) avec accès `sudo`, un enregistrement **DNS A** `coldchain.example.com → IP du VPS`, et les ports **22, 80, 443 et 1883** ouverts (firewall du VPS et du fournisseur cloud). Le port 8000 reste sur `127.0.0.1` et n'est jamais exposé.

## 1. Installer les paquets et créer l'utilisateur

```bash
sudo apt update
sudo apt install -y git python3 python3-venv caddy mosquitto mosquitto-clients curl

sudo useradd --system --create-home --shell /usr/sbin/nologin coldchain
sudo mkdir -p /opt/coldchain
sudo chown coldchain:coldchain /opt/coldchain
```

Installer Bun pour l'utilisateur `coldchain` (une seule fois, pour compiler le frontend ; alternative en note plus bas) :

```bash
sudo -u coldchain -H bash -c 'curl -fsSL https://bun.sh/install | bash'
```

## 2. Cloner les deux dépôts

```bash
sudo -u coldchain git clone <URL_DEPOT_BACKEND> /opt/coldchain/backend
sudo -u coldchain git clone <URL_DEPOT_FRONTEND> /opt/coldchain/frontend
```

## 3. Installer le backend et configurer `.env`

```bash
cd /opt/coldchain/backend
sudo -u coldchain python3 -m venv .venv
sudo -u coldchain .venv/bin/pip install -r requirements.txt

sudo -u coldchain cp deploy/.env.production.example .env
sudo -u coldchain chmod 600 .env
sudo -u coldchain nano .env
```

Dans `.env`, renseigner au minimum :

- `DJANGO_SECRET_KEY` (ex. `openssl rand -hex 32`) ;
- `INGEST_TOKEN` (ex. `openssl rand -hex 24`) ;
- `DJANGO_ALLOWED_HOSTS=coldchain.example.com` ;
- `DJANGO_CSRF_TRUSTED_ORIGINS=https://coldchain.example.com` ;
- `MQTT_PASSWORD` (le mot de passe qui sera créé pour Mosquitto à l'étape 6) ;
- `TELEGRAM_BOT_TOKEN` si les notifications Telegram sont utilisées.

Le fichier `settings.py` charge automatiquement `/opt/coldchain/backend/.env` : les commandes `manage.py` ci-dessous n'ont pas besoin de `source .env`.

## 4. Base SQLite, admin et fichiers statiques

```bash
cd /opt/coldchain/backend
sudo -u coldchain .venv/bin/python manage.py migrate
sudo -u coldchain .venv/bin/python manage.py collectstatic --noinput
sudo -u coldchain .venv/bin/python manage.py createsuperuser
```

Créer ensuite les comptes dans l'admin Django (`https://coldchain.example.com/admin/`) :

- **Accounts → Users** : créer les comptes opérateurs (email + mot de passe) ;
- **Accounts → Operator profiles** : attribuer un rôle unique `TECH`, `MANAGER` ou `CEO` et le chat ID Telegram ;
- **Monitoring → Refrigerators** : créer les réfrigérateurs (récupérer leur UUID pour le firmware) ;
- **Monitoring → Threshold policies → Add threshold policy** : créer la plage 2–8 °C globale (ou par réfrigérateur).

En production `DJANGO_DEBUG=false` et `COLDCHAIN_ALLOW_DEMO_SEED=false` : ne pas lancer `seed_demo_data`. Pour une démo avec données déjà remplies, on peut préparer une base SQLite en local avec `seed_demo_data`, la copier avant le démarrage, puis changer les mots de passe de démonstration dans l'admin.

## 5. Compiler le frontend

```bash
cd /opt/coldchain/frontend
sudo -u coldchain -H /home/coldchain/.bun/bin/bun install --frozen-lockfile
sudo -u coldchain -H /home/coldchain/.bun/bin/bun run build
```

Le build est servi par Caddy depuis `/opt/coldchain/frontend/dist`. Alternative sans Bun sur le VPS : compiler en local (`bun install && bun run build`) puis copier `dist/` avec `rsync -av --delete dist/ root@IP:/opt/coldchain/frontend/dist/`.

## 6. Broker Mosquitto (privé, mot de passe, sans TLS)

Créer le compte partagé de la maquette (le mot de passe doit être identique à `MQTT_PASSWORD` dans `.env` et dans `secrets.h` du firmware) :

```bash
sudo mosquitto_passwd -c /etc/mosquitto/coldchain.passwd coldchain-device
sudo chown root:mosquitto /etc/mosquitto/coldchain.passwd
sudo chmod 640 /etc/mosquitto/coldchain.passwd

sudo cp /opt/coldchain/backend/deploy/mosquitto.conf /etc/mosquitto/conf.d/coldchain.conf
sudo cp /opt/coldchain/backend/deploy/mosquitto.acl /etc/mosquitto/coldchain.acl
sudo chown root:mosquitto /etc/mosquitto/coldchain.acl
sudo chmod 644 /etc/mosquitto/coldchain.acl

sudo systemctl enable --now mosquitto
sudo systemctl restart mosquitto
sudo ss -ltnp | grep 1883
```

`allow_anonymous false` et l'ACL limitent le compte `coldchain-device` au topic `coldchain/v1/refrigerators/+/measurements`. Le port 1883 est en clair : c'est un choix assumé pour la maquette temporaire, ne pas réutiliser ce mot de passe ailleurs.

## 7. Services systemd et Caddy

```bash
sudo cp /opt/coldchain/backend/deploy/coldchain-*.service \
        /opt/coldchain/backend/deploy/coldchain-notifications.timer \
        /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now coldchain-web coldchain-mqtt coldchain-notifications.timer

sudo cp /opt/coldchain/backend/deploy/Caddyfile /etc/caddy/Caddyfile
sudo nano /etc/caddy/Caddyfile   # remplacer coldchain.example.com et admin@example.com
sudo caddy validate --config /etc/caddy/Caddyfile
sudo systemctl enable --now caddy
sudo systemctl reload caddy
```

Caddy obtient automatiquement le certificat HTTPS sur 80/443 et :

- sert le build React sur `/` (fallback SPA `index.html`) ;
- proxifie `/api/`, `/admin/` et `/static/` vers gunicorn sur `127.0.0.1:8000` (les fichiers statiques de l'admin sont servis par WhiteNoise depuis `staticfiles/`).

Ouvrir le firewall si nécessaire :

```bash
sudo ufw allow OpenSSH
sudo ufw allow 80,443/tcp
sudo ufw allow 1883/tcp
sudo ufw enable
```

## 8. Vérifier

```bash
curl -s https://coldchain.example.com/api/v1/health/live/
curl -s https://coldchain.example.com/api/v1/health/ready/
curl -I https://coldchain.example.com/
curl -I https://coldchain.example.com/admin/login/
sudo systemctl status coldchain-web coldchain-mqtt coldchain-notifications.timer mosquitto caddy
```

- `https://coldchain.example.com` : écran de connexion du frontend.
- `https://coldchain.example.com/admin/` : administration Django avec CSS/JS.
- Logs : `journalctl -u coldchain-web -f`, `journalctl -u coldchain-mqtt -f`, `journalctl -u coldchain-notifications.service -n 20`.

## 9. Capteur ESP8266 (chambre)

1. Dans l'admin Django, créer le réfrigérateur et noter son UUID.
2. Dans `firmware/esp8266-dht11/secrets.example.h`, copier vers `secrets.h` (ignoré par Git) et renseigner :
   - le Wi-Fi de la chambre ;
   - `MQTT_HOST` = `coldchain.example.com` (ou l'IP du VPS) ;
   - `MQTT_PORT` = `1883` ;
   - `MQTT_USERNAME` = `coldchain-device` ;
   - `MQTT_PASSWORD` = le mot de passe Mosquitto de l'étape 6 ;
   - `REFRIGERATOR_UUID` = l'UUID du réfrigérateur.
3. Flasher `esp8266-dht11.ino` sur la carte (voir `firmware/esp8266-dht11/README.md`).
4. Vérifier `journalctl -u coldchain-mqtt -f` (message `MQTT accepted ...`) puis **Monitoring → Measurements** dans l'admin. Une mesure hors plage ouvre un incident ; une mesure dans la plage le résout ; Telegram envoie les notifications planifiées chaque minute.

## 10. Mettre à jour l'application

```bash
cd /opt/coldchain/backend
sudo -u coldchain git pull
sudo -u coldchain .venv/bin/pip install -r requirements.txt
sudo -u coldchain .venv/bin/python manage.py migrate
sudo -u coldchain .venv/bin/python manage.py collectstatic --noinput
sudo systemctl restart coldchain-web coldchain-mqtt

cd /opt/coldchain/frontend
sudo -u coldchain git pull
sudo -u coldchain -H /home/coldchain/.bun/bin/bun install --frozen-lockfile
sudo -u coldchain -H /home/coldchain/.bun/bin/bun run build
```

Avant une mise à jour importante, sauvegarder SQLite (voir [`../doc/operations.md`](../doc/operations.md)). Le timer `coldchain-notifications.timer` appelle `dispatch_incident_notifications` chaque minute ; aucun cron supplémentaire n'est nécessaire.

# Test end-to-end avec le capteur ESP8266 + DHT11 (pas à pas)

Ce guide permet de tester toute la chaîne avec le **vrai capteur** :

```text
DHT11 → ESP8266 → Wi-Fi → Mosquitto (mot de passe) → mqtt_ingest → Django/SQLite
                                                                  ↓
                                          Admin Django / Frontend / Telegram
```

Deux façons de faire, avec **le même firmware** :

- **Mode A — VPS + domaine (recommandé pour la démo)** : le capteur publie vers `coldchain.example.com:1883`. C'est le déploiement de `deploy/README.md`.
- **Mode B — test local sans VPS** : le capteur publie vers l'IP Wi-Fi de ton PC portable (`192.168.x.x:1883`). Les deux appareils doivent être sur le même Wi-Fi 2,4 GHz.

> **Important** : le firmware n'utilise **ni `INGEST_TOKEN` ni credential capteur**. Il utilise uniquement le compte MQTT du broker (`MQTT_USERNAME` / `MQTT_PASSWORD`) et l'UUID du réfrigérateur.

---

## 1. Mode A — Préparer le serveur VPS

Le détail complet (Caddy, systemd, Mosquitto, SQLite, frontend) est dans [`deploy/README.md`](coldchain/deploy/README.md). Résumé express après avoir cloné les dépôts sur le VPS :

```bash
# Sur le VPS (adapter le domaine, l'email et les secrets)
cd /opt/coldchain/backend
sudo -u coldchain .venv/bin/python manage.py migrate
sudo -u coldchain .venv/bin/python manage.py collectstatic --noinput
sudo -u coldchain .venv/bin/python manage.py createsuperuser

# Compte MQTT (le mot de passe doit être le même que MQTT_PASSWORD dans .env
# et que MQTT_PASSWORD dans firmware/esp8266-dht11/secrets.h)
sudo mosquitto_passwd -c /etc/mosquitto/coldchain.passwd coldchain-device
sudo systemctl restart mosquitto

# Services Django + adaptateur MQTT + notifications
sudo systemctl status coldchain-web coldchain-mqtt coldchain-notifications.timer mosquitto caddy
```

Vérifier que le port MQTT est bien accessible de l'extérieur (firewall VPS + fournisseur cloud) :

```bash
sudo ufw allow 1883/tcp
sudo ss -ltnp | grep 1883
```

Dans le fichier `/opt/coldchain/backend/.env`, vérifier notamment :

```dotenv
DJANGO_ALLOWED_HOSTS=coldchain.example.com
DJANGO_CSRF_TRUSTED_ORIGINS=https://coldchain.example.com
MQTT_BROKER_HOST=127.0.0.1
MQTT_BROKER_PORT=1883
MQTT_USERNAME=coldchain-device
MQTT_PASSWORD=le-meme-mot-de-passe-que-mosquitto_passwd
MQTT_ALLOW_ANONYMOUS=false
MQTT_TLS=false
```

Puis, dans l'admin Django (`https://coldchain.example.com/admin/`) :

1. **Accounts → Users → Add user** : créer les comptes opérateurs (email, mot de passe). Exemple : `tech@mon-domaine.fr`, `manager@mon-domaine.fr`, `ceo@mon-domaine.fr`.
2. **Accounts → Operator profiles → Add** : associer chaque utilisateur à un rôle unique (`TECH`, `MANAGER`, `CEO`) et renseigner son `Telegram chat ID` si tu veux tester les notifications Telegram.
3. **Monitoring → Refrigerators → Add refrigerator** : créer le réfrigérateur qui sera équipé du capteur. Ouvrir ensuite ce réfrigérateur : son **UUID est dans l'URL** de la page :
   `https://.../admin/monitoring/refrigerator/<UUID>/change/` — copie les 36 caractères avec les tirets.
4. **Monitoring → Threshold policies → Add threshold policy** : créer une plage, par exemple `0` à `50` °C pour commencer (le DHT11 à l'air libre mesure environ 20–25 °C), en laissant **Refrigerator vide** pour une plage globale. Tu pourras créer une plage plus étroite (`2` à `8` °C) pour déclencher un incident.

Passer ensuite à la section **3. Remplir `secrets.h`** avec :

- `MQTT_HOST` = `coldchain.example.com` (ou l'IP du VPS, sans `https://`) ;
- `MQTT_PORT` = `1883` ;
- `REFRIGERATOR_UUID` = l'UUID copié à l'étape 3.

---

## 2. Mode B — Variante test local (sans VPS)

But : le PC joue le rôle du serveur (Django + Mosquitto), le capteur est sur le même Wi-Fi 2,4 GHz.

### 2.1 Démarrer le backend et le frontend en local

Lancer Mosquitto (service système) une fois, puis Django et l'adaptateur MQTT ensemble dans un seul terminal :

```bash
cd coldchain
sudo systemctl start mosquitto
./scripts/dev-start.sh
```

Le script démarre `runserver`, `mqtt_ingest` et le dispatch Telegram (vérification chaque minute), puis arrête les trois avec `Ctrl+C`. Le broker doit écouter sur l'hôte/port configurés dans `.env`; pour le capteur, il doit écouter sur l'interface Wi-Fi du PC (pas seulement `127.0.0.1`). Le frontend reste dans son terminal dédié :

Dans un autre terminal, lancer le frontend :

```bash
cd coldchain-frontend
bun run dev
```

Comptes de démo : `admin@coldchain.test` (ADMIN), `n1@coldchain.test` (TECH), `n2@coldchain.test` (MANAGER), `n3@coldchain.test` (CEO), mot de passe `ColdChainDemo2026!`.
Dans l'admin `http://127.0.0.1:8000/admin/`, ouvrir un réfrigérateur (par exemple `Demo Vaccins`) et copier son UUID depuis l'URL `/admin/monitoring/refrigerator/<UUID>/change/`.
Le seed crée une plage globale `2–8 °C` : pour un DHT11 à l'air libre (~22 °C), crée une plage `0–50 °C` via **Threshold policies → Add threshold policy** pour commencer sans incident.

Pour un essai propre avec le vrai ESP, n'utilise pas `seed_demo_data` : il ajoute des mesures synthétiques et un incident. Prépare une base de test sans anciennes mesures, incidents ni politiques, puis crée un réfrigérateur dont l'UUID correspond à `REFRIGERATOR_UUID` dans `firmware/esp8266-dht11/secrets.h`. Commence avec une politique globale large, par exemple `0–50 °C`, afin que la première vraie mesure ne déclenche pas d'incident.

### 2.2 Démarrer un Mosquitto privé accessible sur le Wi-Fi local

Sur le PC, créer un broker avec mot de passe et ACL (adapter le mot de passe) :

```bash
mkdir -p /tmp/coldchain-mqtt
mosquitto_passwd -b -c /tmp/coldchain-mqtt/passwd coldchain-device 'MonMotDePasseMqtt2026'

cat > /tmp/coldchain-mqtt/acl <<'EOF'
user coldchain-device
topic readwrite coldchain/v1/refrigerators/+/measurements
EOF

cat > /tmp/coldchain-mqtt/mosquitto.conf <<'EOF'
listener 1883 0.0.0.0
allow_anonymous false
password_file /tmp/coldchain-mqtt/passwd
acl_file /tmp/coldchain-mqtt/acl
persistence false
EOF
```

Si un autre Mosquitto écoute déjà sur 1883 (`ss -ltnp | grep 1883`), arrête-le ou remplace `1883` par `1884` partout (config Mosquitto, `.env`, `secrets.h`).

Lancer le broker :

```bash
mosquitto -c /tmp/coldchain-mqtt/mosquitto.conf -v
```

Dans un autre terminal, modifier le `.env` du backend pour que l'adaptateur s'y connecte :

```dotenv
MQTT_BROKER_HOST=127.0.0.1
MQTT_BROKER_PORT=1883
MQTT_ALLOW_ANONYMOUS=false
MQTT_TLS=false
MQTT_USERNAME=coldchain-device
MQTT_PASSWORD=MonMotDePasseMqtt2026
```

Puis lancer l'adaptateur Django (il lit `.env` automatiquement) :

```bash
cd coldchain
.venv/bin/python manage.py mqtt_ingest
```

Trouver l'IP Wi-Fi du PC :

```bash
hostname -I
# exemple de sortie : 192.168.1.50 172.17.0.1
```

Utiliser l'adresse du réseau local (`192.168.1.50` dans l'exemple) comme `MQTT_HOST` dans `secrets.h`.
Vérifier que le port 1883 est joignable depuis le Wi-Fi (désactiver le pare-feu local ou autoriser TCP 1883 : par exemple `sudo ufw allow 1883/tcp`). Le PC doit rester allumé et ne pas se mettre en veille.

---

## 3. Remplir `secrets.h` (identique dans les deux modes)

Dans le dossier `firmware/esp8266-dht11/` :

```bash
cd coldchain/firmware/esp8266-dht11
cp secrets.example.h secrets.h
```

Ouvrir `secrets.h` et mettre exactement ceci (en remplaçant les valeurs) :

```cpp
#pragma once

// Wi-Fi 2,4 GHz uniquement (l'ESP8266 ne voit pas les réseaux 5 GHz)
#define WIFI_SSID "NomDeTonWifi"
#define WIFI_PASSWORD "MotDePasseWifi"

// Mode A (VPS) : "coldchain.example.com" ou l'IP du VPS
// Mode B (local) : l'IP Wi-Fi du PC, ex. "192.168.1.50"
#define MQTT_HOST "coldchain.example.com"
#define MQTT_PORT 1883
#define MQTT_USERNAME "coldchain-device"
#define MQTT_PASSWORD "MonMotDePasseMqtt2026"

// UUID du réfrigérateur copié depuis l'admin Django (36 caractères, avec tirets)
#define REFRIGERATOR_UUID "11111111-2222-4333-8444-555555555555"
```

Règles à respecter :

- `WIFI_SSID` / `WIFI_PASSWORD` : le Wi-Fi **2,4 GHz** (pas 5 GHz ; pas de hotspot qui isole les appareils).
- `MQTT_HOST` : nom d'hôte ou IP **sans** `https://`, **sans** `mqtt://`, **sans** `:1883`.
- `MQTT_PORT` : nombre sans guillemets (`1883` par défaut).
- `MQTT_USERNAME` : `coldchain-device` (ou le compte créé dans `mosquitto_passwd` ; il doit correspondre au fichier ACL du broker).
- `MQTT_PASSWORD` : **le même** que `MQTT_PASSWORD` dans `/opt/coldchain/backend/.env` et que le mot de passe saisi avec `mosquitto_passwd`.
- `REFRIGERATOR_UUID` : uniquement l'UUID du frigo (pas le nom), 36 caractères format `xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx`.
- `secrets.h` est ignoré par Git (`firmware/**/secrets.h`) : ne le commit jamais et ne le partage pas.

Pour éviter les problèmes de guillemets/espaces, un mot de passe MQTT en hexadécimal est pratique :

```bash
openssl rand -hex 16
```

---

## 4. Câbler le DHT11 et flasher l'ESP8266

### Câblage (NodeMCU / Wemos D1 mini)

Le firmware utilise par défaut `DHT_PIN 4`, c'est-à-dire **GPIO4**, qui correspond à la broche **D2** sur NodeMCU / Wemos D1 mini (câblage vérifié sur le montage réel) :

| DHT11 | ESP8266 |
| --- | --- |
| VCC / + | 3V3 (ou 3,3 V selon module) |
| DATA / OUT | **D2 (GPIO4)** |
| GND / - | GND |

Si ton DHT11 est nu (4 broches), ajouter une résistance de tirage de **10 kΩ** entre VCC et DATA. Éviter les câbles trop longs et la condensation si le capteur va dans un frigo.

Le firmware peut être reconfiguré sans toucher au `.ino` via `secrets.h` :

```cpp
#define DHT_PIN 4       // 4 = D2/GPIO4 (défaut), 2 = D4, 5 = D1, 14 = D5, 12 = D6, 13 = D7
#define DHT_TYPE DHT11  // DHT22 si le module est un DHT22/AM2302
#define DHT_DEBUG 0     // 1 = test capteur seul, sans Wi-Fi/MQTT
```

Au démarrage, le moniteur série affiche `DHT sensor: DHT11 on GPIO4` puis soit `DHT ok at boot: 22.0 C, 48.0 %RH`, soit `DHT read failed at boot; ...` avec un rappel du câblage. En cas d'échec, le firmware retente toutes les **2 secondes** mais ne journalise que la première erreur, le rappel de câblage (3e échec) puis une ligne toutes les 30 tentatives (~1 min). Les tentatives Wi-Fi et MQTT sont elles aussi silencieuses après la première ligne : seuls les changements d'état (connexion, perte, code d'erreur MQTT) sont affichés, donc le moniteur reste lisible même si le réseau ou le broker est indisponible longtemps.

**Test rapide du câblage seul** : dans `secrets.h`, mettre `#define DHT_DEBUG 1`, téléverser, ouvrir le moniteur série à **115200 bauds**. Le moniteur affiche `DHT ok: ...` toutes les 2 secondes sans Wi-Fi/MQTT. Si ça marche, remettre `#define DHT_DEBUG 0` et téléverser à nouveau.

### Arduino IDE

1. Installer le support ESP8266 : **File → Preferences → Additional Boards Manager URLs** :
   `https://arduino.esp8266.com/stable/package_esp8266com_index.json`
   puis **Tools → Board → Boards Manager** : installer **esp8266** (ESP8266 Community).
2. Installer les bibliothèques via **Sketch → Include Library → Manage Libraries** :
   - **DHT sensor library** (Adafruit) — accepter l'installation de **Adafruit Unified Sensor** ;
   - **PubSubClient** (Nick O'Leary).
3. Ouvrir le fichier **`firmware/esp8266-dht11/esp8266-dht11.ino`** (le dossier et le `.ino` doivent garder le même nom).
4. Sélectionner la carte : **Tools → Board → esp8266** → par exemple `NodeMCU 1.0 (ESP-12E Module)` ou `LOLIN(WEMOS) D1 R2 & mini` selon ta carte.
5. Sélectionner le port série (sous Linux : `/dev/ttyUSB0` ou `/dev/ttyACM0`). Si accès refusé : `sudo usermod -aG dialout $USER`, puis se déconnecter/reconnecter.
6. Cliquer sur **Téléverser** (Upload).
7. Ouvrir le **Serial Monitor** à **115200 bauds**.
8. Si `DHT read failed` : tester d'abord le câblage seul avec `#define DHT_DEBUG 1` dans `secrets.h` (lecture toutes les 2 s, sans Wi-Fi/MQTT).

Après le flash ou un appui sur le bouton **RST/EN**, le moniteur série doit afficher quelque chose comme :

```text
DHT sensor: DHT11 on GPIO4
DHT ok at boot: 21.8 C, 53.0 %RH
Wi-Fi connecting to NomDeTonWifi (status: idle)
Wi-Fi connected: IP=192.168.1.42 RSSI=-55 dBm
Connecting to MQTT broker as coldchain-...
MQTT connected.
Publishing to coldchain/v1/refrigerators/<uuid>/measurements: {"schema_version":1,"idempotency_key":"esp8266-...-1-...","temperature":22.00,"humidity":48.00}
```

Le firmware publie **immédiatement une première mesure** après la connexion MQTT, puis toutes les **20 minutes**. Pour forcer une nouvelle mesure sans attendre, appuyer sur **RST/EN** (ou couper/rallumer la carte).

Si le moniteur affiche `Config error: ...` : une valeur de `secrets.h` est vide ou l'UUID n'est pas au bon format. Corrige, puis re-téléverse.

---

## 5. Vérifier la réception de la première mesure

### Côté serveur MQTT / Django

En Mode A (VPS) :

```bash
sudo journalctl -u coldchain-mqtt -f
```

En Mode B (local) : regarder le terminal où tourne `.venv/bin/python manage.py mqtt_ingest`.

Attendu :

```text
Connected to ...; subscribing to coldchain/v1/refrigerators/+/measurements
MQTT accepted on coldchain/v1/refrigerators/<uuid>/measurements: measurement=<uuid>
```

Puis vérifier dans l'admin Django :

- `https://coldchain.example.com/admin/` (ou `http://127.0.0.1:8000/admin/` en local) ;
- **Monitoring → Measurements** : la ligne avec le réfrigérateur, la température et l'humidité doit apparaître ;
- sur le frontend, le réfrigérateur affiche la dernière mesure et la date/heure de réception.

Si le broker refuse la publication : vérifier que `MQTT_USERNAME`/`MQTT_PASSWORD` de `secrets.h` correspondent à `mosquitto_passwd`, que l'ACL autorise bien `coldchain/v1/refrigerators/+/measurements`, que le port 1883 est ouvert, et que l'UUID dans le topic est celui d'un réfrigérateur **actif** existant en base.

### Test rapide du serveur sans le capteur (dépannage)

Depuis un PC avec `mosquitto_pub` :

```bash
mosquitto_pub -h coldchain.example.com -p 1883 \
  -u coldchain-device -P 'MonMotDePasseMqtt2026' \
  -t "coldchain/v1/refrigerators/<UUID>/measurements" \
  -m '{"schema_version":1,"idempotency_key":"pre-test-1","temperature":22.0,"humidity":50.0}'
```

Si cette commande crée une mesure mais que le capteur non, le problème est côté Wi-Fi/câblage/firmware. Si elle échoue, le problème est côté broker/réseau/mot de passe.

---

## 6. Configurer Telegram pour tester acquittement et commentaire

Sans Telegram configuré, la notification reste en échec et l'acquittement renverra `409` (« notification pas encore envoyée »). Pour le test complet :

1. Dans Telegram, parler à **@BotFather**, créer un bot (`/newbot`), récupérer le token.
2. Sur le serveur (ou en local), mettre le token dans `.env` :
   ```dotenv
   TELEGRAM_BOT_TOKEN=123456789:AA...
   ```
   Puis redémarrer le web et le timer si besoin :
   ```bash
   # VPS
   sudo systemctl restart coldchain-web coldchain-notifications.timer
   ```
3. Chaque opérateur (`TECH`, `MANAGER`, `CEO`) ouvre une conversation avec le bot et lui envoie un message (par exemple `/start`).
4. Lister les chats connus :
   ```bash
   # VPS
   cd /opt/coldchain/backend
   sudo -u coldchain .venv/bin/python manage.py list_telegram_chat_ids

   # Local
   cd coldchain
   .venv/bin/python manage.py list_telegram_chat_ids
   ```
5. Copier chaque `chat_id` dans **Admin Django → Accounts → Operator profiles → (modifier le profil) → Telegram chat ID**, puis enregistrer.

Après l'ingestion d'une mesure qui ouvre ou met à jour un incident, Django tente d'envoyer immédiatement les notifications Telegram une fois la transaction enregistrée. Le timer VPS (ou le dispatcher lancé par `scripts/dev-start.sh`) reste actif chaque minute pour les rappels, l'escalade, les acquittements expirés et les nouvelles tentatives en cas d'échec :

---

## 7. Scénario complet avec le vrai capteur

On utilise le **changement de plage de température** pour tester incidents et résolution sans devoir attendre que le frigo change de température.

1. **Mesure normale** : s'assurer qu'une plage globale large existe, par exemple `0–50 °C` (créer via **Threshold policies → Add threshold policy** ; la politique précédente du même périmètre est clôturée automatiquement).
2. **Reset capteur** (ou attendre 20 min) : la mesure arrive, elle est dans la plage. Vérifier :
   - **Monitoring → Measurements** : nouvelle ligne ;
   - **Monitoring → Incidents** : aucun incident ouvert pour ce frigo ;
   - frontend : dernière mesure à jour, badge `OK`.
3. **Provoquer une sortie de plage** : dans l'admin, créer une nouvelle plage globale étroite, par exemple `2–8 °C` (laisser `Refrigerator` vide), avec `effective_from` par défaut (maintenant).
4. **Reset capteur** (ou attendre 20 min) : la température ambiante (~22 °C) est hors `2–8 °C`. Vérifier :
   - **Monitoring → Incidents** : incident `TEMPERATURE_OUT_OF_RANGE` au statut `OPEN` ;
   - le frontend affiche l'incident et le badge `ALERTE` ;
   - la timeline contient une notification pour le rôle `TECH` ; les niveaux suivants apparaissent à la première échéance atteinte : niveau 2 après 1 h ou à la 4e mesure hors plage, niveau 3 après 2 h ou à la 7e mesure hors plage ;
   - avec Telegram configuré, l'opérateur `n1`/TECH reçoit le message après le passage du timer (≤ 1 minute en production).
5. **Acquitter et commenter** : se connecter au frontend avec le compte `TECH`, ouvrir l'incident, actualiser la timeline, cocher **Acquitter** sur sa notification, puis ajouter un commentaire. Vérifier que l'acquittement et le commentaire apparaissent dans la timeline.
6. **Résoudre** : créer une nouvelle plage globale large (`0–50 °C`), puis **reset capteur** (ou attendre 20 min). La nouvelle mesure est dans la plage : l'incident passe `RESOLVED`.
7. Vérifier avec le compte `CEO` (ou `ADMIN`) : l'incident apparaît dans l'onglet **Résolus**, la timeline montre l'événement `resolved`, et les exports CSV fonctionnent.
8. Vérifier dans **Admin → Audit → Audit events** les actions `incident.opened`, `incident.acknowledged`, `incident.commented`, `incident.resolved`.

> Astuce : presser **RST/EN** sur l'ESP8266 provoque une nouvelle publication immédiate (sans attendre les 20 minutes). Chaque reset génère une clé d'idempotence différente, donc une nouvelle mesure est créée ; si tu republies exactement le même message MQTT, le backend détecte le doublon et n'ajoute pas de ligne.

---

## 8. Dépannage rapide

| Symptôme | Piste |
| --- | --- |
| `Config error` au moniteur série | `secrets.h` incomplet, mot de passe vide ou UUID non valide (36 caractères avec tirets) |
| Wi-Fi ne se connecte pas | Réseau **2,4 GHz**, mot de passe correct, signal suffisant ; éviter les hotspots avec isolation client |
| `MQTT connect failed, rc=5` | Mauvais identifiants : `MQTT_USERNAME`/`MQTT_PASSWORD` différents de `mosquitto_passwd` |
| `MQTT connect failed, rc=-2` / timeout | `MQTT_HOST`/`MQTT_PORT` injoignable : firewall, mauvaise IP locale, broker arrêté, DNS |
| `DHT read failed` (au boot ou pendant le test) | DATA sur **D2/GPIO4** (ou `DHT_PIN` correspondant), VCC sur **3V3** (5V pour beaucoup de modules 3 broches), GND commun, résistance **10 kΩ** VCC–DATA si capteur nu, `DHT_TYPE` = DHT11 ou DHT22 selon le capteur, fils courts. Tester avec `DHT_DEBUG 1` puis essayer une autre broche (`DHT_PIN 2` = D4, 5 = D1, 14 = D5) et/ou un autre DHT11 |
| Mesure arrive mais aucune notification | `TELEGRAM_BOT_TOKEN` absent, chat ID vide, timer arrêté, ou opérateur n'a pas écrit au bot |
| Acquittement renvoie `409` | Notification pas encore envoyée (attendre le timer / lancer `dispatch_incident_notifications`), ou fenêtre de 20 min expirée |
| Capteur OK sur le PC mais pas sur le VPS | Port 1883 fermé côté VPS/fournisseur, DNS non propagé, ou `MQTT_HOST` avec `https://` |

---

## 9. Checklist avant la soutenance

- [ ] `coldchain-mqtt` tourne et se reconnecte au broker (`systemctl status coldchain-mqtt`).
- [ ] Le capteur envoie une mesure visible dans **Monitoring → Measurements**.
- [ ] Une plage globale existe et la politique précédente est bien clôturée automatiquement.
- [ ] Un incident s'ouvre quand la mesure sort de la plage.
- [ ] Le compte TECH reçoit la notification Telegram et peut acquitter/commenter.
- [ ] La mesure de retour dans la plage résout l'incident.
- [ ] Le compte CEO voit les incidents résolus et exporte les CSV.
- [ ] `secrets.h` et `.env` ne sont pas dans Git ; mot de passe MQTT et token Telegram gardés privés.

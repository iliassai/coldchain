# Test manuel end-to-end (local)

Utiliser une base locale jetable (`db-v2.sqlite3`). Ne jamais lancer ceci contre des données réelles.

## 1. Backend

Depuis la racine du dépôt backend :

```bash
cp .env.example .env
# dans .env : DJANGO_DEBUG=true, COLDCHAIN_ALLOW_DEMO_SEED=true, INGEST_TOKEN=local-dev-ingest-token
set -a; source .env; set +a
.venv/bin/python manage.py migrate
.venv/bin/python manage.py seed_demo_data
.venv/bin/python manage.py runserver 127.0.0.1:8000
```

Comptes de démo : `admin@coldchain.test` (ADMIN), `n1@coldchain.test` (TECH), `n2@coldchain.test` (MANAGER), `n3@coldchain.test` (CEO) — mot de passe `ColdChainDemo2026!`.

## 2. Frontend

Dans le dépôt séparé `coldchain-frontend` :

```bash
bun install
bun run dev
```

Ouvrir `http://127.0.0.1:5173`. Le proxy Vite envoie `/api/`, `/admin/` et `/static/` vers Django, donc les cookies restent first-party.

## 3. Parcours UI

1. Se connecter en `n3@coldchain.test` (CEO).
2. **Réfrigérateurs** : 3 frigos de démo, dernière mesure, humidité, plage `2–8 °C`, badge `OK` (ou `ALERTE` si incident ouvert).
3. Ouvrir **Demo Vaccins** : carte plage (lecture seule ; la modification se fait dans l'admin Django), incidents ouverts, graphique température/humidité, tableau des mesures, bouton **Exporter CSV**.
4. **Incidents** : onglets Ouverts / Résolus (Résolus visible pour CEO/ADMIN uniquement) et export CSV des incidents.
5. Se déconnecter, se reconnecter en `n1@coldchain.test` (TECH) : l'onglet **Résolus** et le bouton d'export mesures ont disparu ; l'historique/graphique reste consultable.
6. Rafraîchir la page : la session persiste. Après déconnexion, `GET /api/v1/users/me/` renvoie `401`.

## 4. Incident de bout en bout

1. En admin (`admin@coldchain.test`), vérifier qu'une plage globale 2–8 °C existe (**Monitoring → Threshold policies** ; la créer via **Add threshold policy** si besoin).
2. Ouvrir un incident : envoyer une mesure hors plage via l'API HTTP (voir `api/smoke-test.md` ou `first-run.md`) ou via **Monitoring → Incidents → Simulate test reading** pour un incident de test.
3. En `n1@coldchain.test`, ouvrir l'incident : la timeline montre la notification de niveau 1. Si elle est envoyée (`Simulation`/Telegram), cocher **Acquitter**, puis saisir un commentaire ; l'acquittement et le commentaire apparaissent dans la timeline.
4. Résoudre : envoyer une mesure dans la plage (ex. `4.5 °C`). L'incident passe `RESOLVED` ; en `n3` il apparaît dans l'onglet Résolus.
5. Vérifier qu'un autre opérateur ne peut pas acquitter/commenter la notification d'un autre (commande API `403`).

## 5. Vérifier l'administration Django

- **Accounts → Users / Operator profiles** : création de compte, rôle unique (`TECH`, `MANAGER`, `CEO`), chat ID Telegram, désactivation.
- **Monitoring → Refrigerators** : création/modification/désactivation d'un frigo.
- **Monitoring → Threshold policies → Add threshold policy** : créer une nouvelle plage ; la politique précédente du même périmètre est clôturée automatiquement (visible dans la liste avec `effective_to`).
- **Monitoring → Incidents → Simulate test reading** : lecture de test ; données marquées `is_test`.
- **Audit → Audit events** : événements en lecture seule, filtres par action/objet/date.

# Description des étapes appliquées (TP Supervision Température & Humidité – DHT11)

## Contexte
Ce document décrit l’analyse du sujet, des dossiers d’étapes (`étape1` à `étape4`) et l’intégration réalisée dans le projet Django `pythonProject/pythonProject` (dossier projet actif).  
Les fichiers ZIP (`pythonProject.zip` et contenus d’archives non nécessaires) ont été ignorés, conformément à la demande.

## Sources consultées
- `enoncé_TP.docx` (texte extrait pour lecture de l’énoncé)
- `enoncé_TP.pdf` (présent dans le dossier, non parsé faute d’outil PDF local)
- Dossiers d’étapes : `étape1/`, `étape2/`, `étape3/`, `étape4/`
- Projet Django : `pythonProject/pythonProject/` (modèles, vues, API, URLs, templates, JS, migrations)

## Règle métier (rappel)
- Plage normale de température : **2°C à 8°C**.
- Si `T < 2` ou `T > 8` : **incident**.
- Le compteur d’alertes augmente à chaque **nouvelle mesure** reçue hors plage.
- Quand la température revient dans la plage : incident clôturé (UI réinitialisée / incident fermé en base selon l’étape).

---

## Étape 1 – Détection d’incident & affichage des opérateurs
### Objectif (énoncé)
- Mettre en place une logique simple d’incident basée sur la température.
- Afficher le statut incident / non incident.
- Afficher le compteur d’alertes.
- Affichage conditionnel des opérateurs :
  - Opérateur 1 si compteur > 0
  - Opérateur 2 si compteur > 3
  - Opérateur 3 si compteur > 6

### Éléments fournis (dossier `étape1`)
- `dashboard.html`
- `dashboard.js`

### Intégration réalisée
- Reprise de la structure UI d’incident (badge OK/ALERTE, statut, compteur, cartes opérateurs).
- Conservation de la logique de seuil 2–8°C et du compteur basé sur l’arrivée d’une nouvelle mesure (`timestamp` différent).
- Intégration dans le template final du dashboard : `pythonProject/pythonProject/templates/dashboard.html`.
- Intégration de la logique JS finale (compatible étapes suivantes) : `pythonProject/pythonProject/static/js/dashboard.js`.

---

## Étape 2 – Accusé de réception & commentaires opérateurs
### Objectif (énoncé)
- Ajouter une interaction humaine lors d’un incident.
- Pour chaque opérateur affiché :
  - case “Accusé de réception”
  - champ “Commentaire”
  - bouton “Valider”
- Conserver les validations après rafraîchissement.
- Ne pas perdre les commentaires automatiquement.
- Aucune base de données à ce stade (localStorage recommandé).

### Éléments fournis (dossier `étape2`)
- `dashboard.html`
- `dashboard.js` (gestion `localStorage`, brouillon `draft`, validation)

### Intégration réalisée
- Ajout des champs ACK/commentaire/bouton de validation pour les 3 opérateurs dans le dashboard.
- Conservation côté navigateur des brouillons de saisie (`localStorage`) pour éviter la perte de texte pendant la saisie/rafraîchissement.
- Affichage de l’état validé (date, accusé, commentaire validé).
- Dans la version finale (après étape 3), la validation est **persistée en base** via API, tout en gardant un brouillon local pour le confort de saisie.

---

## Étape 3 – Enregistrement des incidents en base de données
### Objectif (énoncé)
- Rendre la gestion des incidents persistante.
- Créer un modèle `Incident` avec :
  - date de début
  - date de fin
  - compteur
  - température maximale
  - accusés + commentaires opérateurs
- Exécuter migrations.
- Lorsqu’un incident se termine : enregistrement en base + réinitialisation de l’incident courant.

### Éléments fournis (dossier `étape3`)
- `models.py`
- `api.py`
- `serializers.py`
- `urls.py`
- `dashboard.js` (ébauche d’appel API)

### Intégration réalisée
- **Modèle** : ajout de `Incident` dans `pythonProject/pythonProject/DHT/models.py`.
  - Champs principaux : `start_at`, `end_at`, `is_open`, `counter`, `max_temp`
  - Champs opérateurs : `op1_ack/comment/saved_at`, `op2_ack/...`, `op3_ack/...`
- **Sérialisation** : `IncidentSerializer` + `Dht11Serializer` dans `DHT/serializers.py`.
- **API** (dans `DHT/api.py`) :
  - création de mesure DHT (`POST /api/post`) avec logique incident :
    - hors plage => création d’incident ouvert si absent + incrément compteur + mise à jour `max_temp`
    - retour en plage => fermeture de l’incident ouvert (`is_open=False`, `end_at=now`)
  - `GET /incident/status/` : état de l’incident ouvert (ou état fermé par défaut)
  - `POST /incident/update/` : enregistrement ACK/commentaire opérateur (op1/op2/op3) sur l’incident ouvert
- **URLs** : ajout des routes incident dans `DHT/urls.py`.
- **Migration** : création de `DHT/migrations/0002_incident.py` (ajout modèle + ajustements champs DHT).

### Note de cohérence appliquée
Le JS fourni en étape 3 était une ébauche incomplète (mélange local/serveur). La version finale a été harmonisée pour :
- lire l’état incident depuis la base (`/incident/status/`)
- valider les opérateurs en base (`/incident/update/`)
- conserver uniquement les brouillons localement (UX), sans perdre la persistance métier.

---

## Étape 4 – Archive des incidents
### Objectif (énoncé)
- Consulter l’historique des incidents terminés.
- URL : `/incident/archive/`
- Tableau : date début, date fin, compteur, température max, lien détails
- Page détails : informations complètes + commentaires opérateurs

### Éléments fournis (dossier `étape4`)
- `urls.py`
- `views.py`
- `incident_archive.html`
- `incident_detail.html`

### Intégration réalisée
- Ajout des vues `incident_archive` et `incident_detail` dans `DHT/views.py`.
- Ajout des routes :
  - `/incident/archive/` (`incident_archive`)
  - `/incident/<int:pk>/` (`incident_detail`)
- Ajout des templates :
  - `templates/incident_archive.html`
  - `templates/incident_detail.html`
- Correction de cohérence avec le modèle final :
  - utilisation de `start_at` / `end_at` (au lieu de `created_at` / `ended_at` présents dans l’exemple d’étape)
  - affichage des dates de validation opérateur (`op*_saved_at`)

---

## Fichiers projet modifiés / ajoutés (intégration finale)
### Modifiés
- `pythonProject/pythonProject/DHT/models.py`
- `pythonProject/pythonProject/DHT/api.py`
- `pythonProject/pythonProject/DHT/serializers.py`
- `pythonProject/pythonProject/DHT/views.py`
- `pythonProject/pythonProject/DHT/urls.py`
- `pythonProject/pythonProject/DHT/admin.py`
- `pythonProject/pythonProject/templates/dashboard.html`
- `pythonProject/pythonProject/static/js/dashboard.js`

### Ajoutés
- `pythonProject/pythonProject/templates/incident_archive.html`
- `pythonProject/pythonProject/templates/incident_detail.html`
- `pythonProject/pythonProject/DHT/migrations/0002_incident.py`
- `pythonProject/pythonProject/docs/DESCRIPTION_ETAPES.md` (ce document)
- `pythonProject/pythonProject/docs/CAHIER_DES_CHARGES_COLDCHAIN_MONITORING.md`

## Vérifications effectuées
- Vérification syntaxique Python (`py_compile`) sur les fichiers modifiés : **OK**.
- Vérification statique de cohérence (présence des routes, endpoints JS, champs template/JS, logique fermeture incident, compteur) : **OK**.

## Vérifications runtime (limite environnement)
- L’environnement ne dispose pas de `pip`/Django installé globalement (`python3 -m django --version` indisponible, `pip` absent).
- Les commandes suivantes n’ont donc pas été exécutées ici, mais sont à lancer dans l’environnement du projet (venv) :
  - `pip install -r requirements.txt`
  - `python manage.py makemigrations` (normalement inutile, migration déjà ajoutée)
  - `python manage.py migrate`
  - `python manage.py runserver`

## Procédure de test manuel recommandée
1. Lancer le serveur Django et ouvrir `http://127.0.0.1:8000/`.
2. Poster une mesure hors plage via `POST /api/post` (ex: température 10) plusieurs fois :
   - le compteur augmente
   - l’incident passe en ALERTE
   - Op1/Op2/Op3 apparaissent selon les seuils (>0, >3, >6)
3. Valider un opérateur (ACK + commentaire) puis rafraîchir la page :
   - la validation est conservée (base)
4. Poster une mesure normale (ex: 5°C) :
   - incident clôturé (plus d’incident ouvert)
   - compteur UI revient à 0
5. Ouvrir `/incident/archive/` :
   - l’incident clôturé apparaît
   - la page détail affiche les informations et commentaires opérateurs.

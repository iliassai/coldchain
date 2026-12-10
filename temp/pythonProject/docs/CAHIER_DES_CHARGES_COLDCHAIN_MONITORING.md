# Cahier des charges fonctionnel et technique
## Projet : ColdChain Monitoring (Supervision de la chaîne du froid)

---

## 1. Informations générales

| Élément | Détail |
|---|---|
| **Nom du projet** | ColdChain Monitoring |
| **Type de projet** | Application web de supervision température/humidité (IoT/DHT11) |
| **Contexte** | TP / prototype pédagogique évolutif vers une base de solution de supervision de chaîne du froid |
| **Date du document** | 08/12/2026 |
| **Version** | 1.0 |
| **Statut** | Projet de travail (prototype fonctionnel) |

### 1.1 Objet du document
Le présent cahier des charges définit le périmètre, les objectifs, les exigences fonctionnelles et techniques, les contraintes, les livrables et les critères de validation de la solution **ColdChain Monitoring**. Il sert de référence commune entre les parties prenantes (pédagogie, développement, exploitation/test).

### 1.2 Contexte et enjeu
La chaîne du froid impose le maintien de produits thermosensibles dans une plage de température contrôlée. Une dérive de température peut entraîner une perte de qualité, un risque sanitaire ou une non-conformité réglementaire.

Le projet vise à mettre en place une application de supervision permettant :
- de visualiser les mesures de température et d’humidité issues d’un capteur DHT11 ;
- de détecter automatiquement les dépassements de température ;
- de tracer le traitement humain des incidents (accusé réception, commentaire opérateur) ;
- de conserver un historique des incidents pour consultation et analyse.

---

## 2. Objectifs du projet

### 2.1 Objectif général
Fournir un tableau de bord web simple et fiable pour surveiller en quasi temps réel la température/humidité d’un point de stockage frigorifique et gérer les incidents de dépassement de seuil.

### 2.2 Objectifs spécifiques
- Afficher la dernière mesure de température et d’humidité.
- Détecter un incident lorsque la température sort de la plage autorisée.
- Compter les alertes pendant un incident.
- Permettre la prise en charge par des opérateurs (ACK + commentaire).
- Enregistrer les incidents en base de données.
- Consulter l’historique des incidents clôturés et leur détail.

### 2.3 Objectifs pédagogiques (contexte TP)
- Manipuler Django (modèles, vues, templates, URLs, migrations).
- Consommer/exposer des données JSON.
- Mettre en œuvre une logique métier progressive (UI -> persistance -> archivage).

---

## 3. Périmètre

### 3.1 Périmètre inclus (V1)
- Dashboard web de supervision.
- API de consultation de la dernière mesure.
- API de réception des mesures DHT11 (POST).
- Détection d’incident sur seuil de température.
- Gestion opérateurs (3 niveaux) avec accusé réception et commentaire.
- Persistance des incidents en base.
- Archive et fiche détail des incidents.
- Documentation technique/fonctionnelle du projet.

### 3.2 Périmètre exclu (hors V1)
- Authentification/gestion fine des rôles utilisateurs (RBAC).
- Notifications externes (email/SMS/Telegram) en production.
- Multi-sites / multi-capteurs avancé (gestion de parcs).
- Gestion des droits par organisation/tenant.
- Supervision temps réel par WebSocket.
- Tableau de bord analytique avancé (BI).
- Conformité réglementaire certifiée (HACCP, ISO, etc.) : le projet constitue une base technique.

---

## 4. Acteurs et profils utilisateurs

| Acteur | Rôle | Besoins principaux |
|---|---|---|
| **Opérateur de supervision (N1/N2/N3)** | Surveille le dashboard et traite les alertes | Visualiser l’état, accuser réception, laisser un commentaire |
| **Responsable exploitation / qualité** | Consulte l’historique des incidents | Vérifier les incidents passés, durées, température max, actions réalisées |
| **Administrateur technique** | Déploie et maintient la solution | Installer, configurer, diagnostiquer, administrer les données |
| **Système capteur / passerelle IoT** | Envoie les mesures | Publier les mesures de température/humidité via API |

> Remarque : dans la version actuelle (prototype), l’application ne met pas en œuvre d’authentification applicative. Les profils sont fonctionnels.

---

## 5. Description fonctionnelle

### 5.1 Supervision temps réel (Dashboard)
#### Description
Le dashboard affiche les dernières valeurs mesurées (température, humidité) et l’état d’incident.

#### Fonctionnalités
- Affichage de la température actuelle (°C).
- Affichage de l’humidité actuelle (%).
- Affichage de l’horodatage de la dernière mesure (temps écoulé + heure).
- Rafraîchissement automatique périodique (toutes les 5 secondes).
- Accès aux pages graphiques température/humidité.

#### Règles de gestion
- Plage normale : **2°C ≤ T ≤ 8°C**.
- Hors plage : statut **ALERTE**.
- Dans la plage : statut **OK**.

### 5.2 Détection et suivi d’incident
#### Description
Le système détecte une anomalie de température et suit son évolution.

#### Fonctionnalités
- Création automatique d’un incident ouvert lors d’une mesure hors plage (si aucun incident ouvert).
- Incrément du compteur d’alertes à chaque nouvelle mesure hors plage.
- Mise à jour de la température maximale observée pendant l’incident.
- Clôture automatique de l’incident quand la température revient en plage.

#### Règles de gestion
- Un seul incident **ouvert** à la fois (V1).
- Le compteur est associé à l’incident en cours.
- La clôture renseigne la date de fin.

### 5.3 Escalade opérateurs
#### Description
Selon la gravité (compteur d’alertes), des niveaux opérateurs sont affichés.

#### Fonctionnalités
- Opérateur 1 visible si compteur > 0.
- Opérateur 2 visible si compteur > 3.
- Opérateur 3 visible si compteur > 6.
- Pour chaque opérateur : case “Accusé de réception”, commentaire, bouton de validation.

#### Règles de gestion
- La validation enregistre l’ACK, le commentaire et la date de validation.
- Les informations validées doivent rester visibles après rafraîchissement.
- Les brouillons de saisie sont conservés côté navigateur (confort utilisateur).

### 5.4 Archivage et consultation des incidents
#### Description
Les incidents clôturés sont consultables dans une archive.

#### Fonctionnalités
- Liste des incidents fermés (`/incident/archive/`).
- Tableau : ID, date début, date fin, température max, compteur, lien détails.
- Page détail (`/incident/<id>/`) :
  - statut, dates, max température, compteur
  - accusés/commentaires/dates de validation des 3 opérateurs.

### 5.5 Administration (Django Admin)
#### Description
L’interface d’administration Django permet la consultation/gestion basique des données.

#### Fonctionnalités
- Consultation des mesures DHT11.
- Consultation des incidents (ouverts/fermés), recherche sur commentaires.

---

## 6. Exigences fonctionnelles détaillées (référentiel)

| ID | Exigence | Priorité | Critère d’acceptation |
|---|---|---:|---|
| EF-01 | Afficher la dernière température | Must | La valeur s’affiche sur le dashboard |
| EF-02 | Afficher la dernière humidité | Must | La valeur s’affiche sur le dashboard |
| EF-03 | Afficher l’horodatage de dernière mesure | Must | L’heure et le temps écoulé sont visibles |
| EF-04 | Détecter une température hors plage 2–8°C | Must | Statut ALERTE quand T < 2 ou T > 8 |
| EF-05 | Incrémenter le compteur sur nouvelle mesure hors plage | Must | Le compteur augmente à chaque nouvelle mesure hors plage |
| EF-06 | Réinitialiser l’état incident côté UI en retour à la normale | Must | Statut OK et compteur à 0 quand T revient en plage |
| EF-07 | Afficher Op1/Op2/Op3 selon seuils compteur | Must | >0, >3, >6 respectivement |
| EF-08 | Saisir ACK + commentaire opérateur | Must | Champs visibles et modifiables |
| EF-09 | Valider et persister les données opérateur | Must | Données conservées après rafraîchissement |
| EF-10 | Créer un incident en base en cas de dépassement | Must | Incident ouvert créé en base |
| EF-11 | Clôturer l’incident en base au retour à la normale | Must | `is_open=false` et `end_at` renseigné |
| EF-12 | Lister les incidents clôturés | Must | Page archive accessible et tableau rempli |
| EF-13 | Afficher le détail d’un incident | Must | Page détail affiche toutes les informations |
| EF-14 | Exposer les mesures via API | Must | Endpoints API fonctionnels (GET/POST) |

---

## 7. Exigences non fonctionnelles

### 7.1 Ergonomie et UX
- Interface lisible, en français, utilisable sur poste desktop.
- États visuels clairs (OK / ALERTE).
- Messages d’erreur simples côté UI (échec d’enregistrement).

### 7.2 Performance
- Rafraîchissement dashboard toutes les 5 secondes (valeur V1).
- Temps de réponse API cible < 500 ms en environnement local de test (hors surcharge réseau).
- Requêtes simples et indexation par défaut Django/SQLite suffisantes pour volume TP.

### 7.3 Fiabilité et intégrité
- Persistance des incidents en base SQLite (V1).
- Clôture automatique de l’incident lors du retour en plage.
- Horodatage des validations opérateurs.

### 7.4 Sécurité (état V1 et recommandations)
**État V1 (prototype pédagogique) :**
- Pas d’authentification applicative.
- API d’écriture/lecture accessible sans contrôle d’accès.

**Recommandations cibles (V2) :**
- Authentification des utilisateurs (Django auth / SSO).
- Contrôle d’accès par rôle (opérateur, superviseur, admin).
- Protection CSRF/session selon mode d’intégration.
- Journalisation des actions (audit trail).
- Limitation de débit (throttling) sur endpoints API.

### 7.5 Maintenabilité
- Code structuré par couches Django (models, views, api, serializers, templates, static).
- Nommage explicite des champs incident.
- Migration de schéma versionnée (`0002_incident.py`).

### 7.6 Portabilité / exploitation
- Exécution locale sous Python/Django.
- Base SQLite embarquée pour simplicité de déploiement en environnement de test.

---

## 8. Architecture technique

### 8.1 Stack technique
- **Backend** : Django 4.2.x
- **API** : Django REST Framework
- **Base de données** : SQLite (V1)
- **Frontend** : Templates Django + JavaScript vanilla + HTML/CSS
- **Graphiques** : Chart.js (pages graphes existantes)

### 8.2 Composants applicatifs
- `DHT/models.py` : modèles `Dht11`, `Incident`
- `DHT/api.py` : API mesures + logique incident + validation opérateurs
- `DHT/views.py` : vues dashboard, JSON dernière mesure, graphes, archives incidents
- `DHT/urls.py` : routage des endpoints/pages
- `templates/dashboard.html` : interface de supervision
- `static/js/dashboard.js` : logique UI + appels API
- `templates/incident_archive.html` / `incident_detail.html` : consultation historique

### 8.3 Flux de données (simplifié)
1. Le capteur/passerelle envoie une mesure à `POST /api/post`.
2. Le backend enregistre la mesure `Dht11`.
3. Le backend applique la règle métier (création/incrément/clôture incident).
4. Le dashboard interroge périodiquement :
   - `GET /latest/` pour la dernière mesure
   - `GET /incident/status/` pour l’état incident
5. L’opérateur valide ACK/commentaire via `POST /incident/update/`.
6. Les incidents clôturés sont consultés via `/incident/archive/` et `/incident/<id>/`.

---

## 9. Modèle de données (V1)

### 9.1 Entité `Dht11` (mesure)
| Champ | Type | Description |
|---|---|---|
| `id` | Auto (PK) | Identifiant mesure |
| `temp` | Float (nullable) | Température en °C |
| `hum` | Float (nullable) | Humidité en % |
| `dt` | DateTime (auto) | Date/heure d’enregistrement |

### 9.2 Entité `Incident`
| Champ | Type | Description |
|---|---|---|
| `id` | Auto (PK) | Identifiant incident |
| `start_at` | DateTime (auto) | Date/heure de début |
| `end_at` | DateTime (nullable) | Date/heure de fin |
| `is_open` | Booléen | Incident en cours ou clôturé |
| `counter` | Entier | Nombre d’alertes (mesures hors plage) |
| `max_temp` | Float (nullable) | Température max observée |
| `op1_ack` | Booléen | Accusé opérateur 1 |
| `op1_comment` | Texte | Commentaire opérateur 1 |
| `op1_saved_at` | DateTime (nullable) | Date validation opérateur 1 |
| `op2_*` | idem | Données opérateur 2 |
| `op3_*` | idem | Données opérateur 3 |

---

## 10. Interfaces et endpoints (V1)

### 10.1 Pages web
| URL | Méthode | Description |
|---|---|---|
| `/` | GET | Dashboard principal |
| `/graph_temp/` | GET | Graphe température |
| `/graph_hum/` | GET | Graphe humidité |
| `/incident/archive/` | GET | Archive des incidents fermés |
| `/incident/<id>/` | GET | Détail d’un incident |

### 10.2 API
| URL | Méthode | Description |
|---|---|---|
| `/latest/` | GET | Dernière mesure DHT11 |
| `/api/` | GET | Liste des mesures (API DRF) |
| `/api/post` | POST | Création d’une mesure DHT11 (déclenche logique incident) |
| `/incident/status/` | GET | Statut de l’incident ouvert |
| `/incident/update/` | POST | Validation ACK/commentaire opérateur (incident ouvert) |

### 10.3 Exemple de payload (POST `/api/post`)
```json
{
  "temp": 10.5,
  "hum": 55.2
}
```

### 10.4 Exemple de payload (POST `/incident/update/`)
```json
{
  "op": 1,
  "ack": true,
  "comment": "Vérification effectuée, porte chambre froide refermée."
}
```

---

## 11. Contraintes

### 11.1 Contraintes techniques
- Python / Django / DRF installés dans l’environnement d’exécution.
- Base SQLite accessible en écriture.
- Horloge système correcte (horodatage incidents).

### 11.2 Contraintes projet
- Respect de l’énoncé TP (étapes 1 à 4).
- Compatibilité avec la structure du projet fourni.
- Priorité à la lisibilité pédagogique et à la traçabilité des étapes.

### 11.3 Contraintes d’exploitation (V1)
- Prototype non durci pour production.
- Pas de garantie de haute disponibilité.

---

## 12. Livrables attendus

- Code source Django fonctionnel (application DHT / projet).
- Dashboard opérationnel.
- Gestion d’incidents persistante.
- Pages d’archive et de détail des incidents.
- Documentation :
  - description des étapes appliquées
  - présent cahier des charges
- Scripts/procédures de lancement (commandes Django).

---

## 13. Critères de recette / validation

### 13.1 Tests fonctionnels minimaux
1. **Affichage dashboard** : la page `/` s’affiche sans erreur.
2. **Mesure normale** : une mesure à 5°C affiche l’état OK.
3. **Déclenchement incident** : une mesure à 10°C crée un incident ouvert et passe en ALERTE.
4. **Compteur** : plusieurs mesures hors plage incrémentent le compteur.
5. **Escalade opérateurs** : Op1/Op2/Op3 visibles selon seuils.
6. **Validation opérateur** : ACK/commentaire sauvegardés et visibles après refresh.
7. **Clôture incident** : une mesure à 6°C ferme l’incident.
8. **Archive** : l’incident fermé apparaît dans `/incident/archive/`.
9. **Détail** : la page détail affiche les informations complètes.

### 13.2 Critères de qualité
- Pas d’erreur Python de syntaxe sur les modules modifiés.
- Cohérence routes / vues / templates / JS.
- Données incident cohérentes (début, fin, compteur, max, opérateurs).

---

## 14. Risques et points de vigilance

| Risque | Impact | Mesure de mitigation |
|---|---|---|
| Absence d’authentification | Modification non contrôlée des données | Ajouter auth + rôles en V2 |
| API ouverte | Injection de fausses mesures | Sécuriser l’API (token, réseau, filtrage) |
| Perte de contexte temporel (horloge) | Horodatages incohérents | Synchronisation NTP serveur |
| Volume de données croissant | Lenteur sur liste mesures | Pagination/archivage des mesures |
| Mono-capteur implicite | Limite d’évolution | Étendre le modèle (capteur/site) en V2 |

---

## 15. Évolutions recommandées (V2)

- Authentification et rôles (Opérateur N1/N2/N3, Superviseur, Admin).
- Gestion multi-capteurs / multi-zones (chambres froides, véhicules, vitrines).
- Notifications temps réel (email/SMS) lors des incidents.
- Seuils paramétrables par capteur/produit.
- Historisation des acquittements (audit trail complet).
- Export CSV/PDF des incidents.
- API sécurisée (token) + throttling.
- Tests automatisés (unitaires/intégration).
- Dockerisation et pipeline CI/CD.

---

## 16. Validation du document

| Rôle | Nom | Date | Signature / Avis |
|---|---|---|---|
| Porteur de besoin / Enseignant | À renseigner |  |  |
| Développeur | À renseigner |  |  |
| Vérificateur / Recette | À renseigner |  |  |

---

*Document rédigé pour le projet "ColdChain Monitoring" (prototype Django de supervision de chaîne du froid).*

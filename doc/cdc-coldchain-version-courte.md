# Cahier des charges — Cold Chain Monitoring

**Version courte — règles métier alignées sur le TP du professeur**

**Version :** 1.5 · **Date :** 17 décembre 2026 · **Équipe :** Cold Chain
**Document détaillé :** `doc/cahier-des-charges-coldchain-v1.md`

---

## 1. En bref

Cold Chain Monitoring est une application web de supervision d'enceintes frigorifiques. Un capteur ESP8266/DHT11 relève la température et l'humidité toutes les 20 minutes et les publie par MQTT vers un broker privé. Le serveur détecte les sorties de plage, ouvre un incident et alerte progressivement les opérateurs.

L'objectif est simple : **ne jamais laisser une dérive de température passer inaperçue**, et garder une trace complète de ce qui s'est passé.

---

## 2. Notre proposition

- Acquérir automatiquement température et humidité toutes les 20 minutes, par capteur.
- Recevoir les mesures du capteur par MQTT, transport V1 : broker privé et authentifié, identité portée par l'UUID du réfrigérateur dans le topic et validée côté serveur. L'API HTTP versionnée reste disponible pour les intégrations autorisées.
- Définir une plage autorisée globale ou propre à chaque réfrigérateur (2–8 °C par défaut).
- Ouvrir un incident dès qu'une mesure sort de la plage, et le clôturer au retour dans la plage.
- Alerter le Technicien, puis le Responsable et la Direction selon une escalade temporelle, avec rappels toutes les 20 minutes.
- Permettre à chaque opérateur d'accuser réception et de commenter, sans arrêter l'escalade.
- Conserver un journal complet des incidents, notifications, accusés et commentaires.
- Afficher un tableau de bord avec les dernières mesures et l'historique par plage de dates.
- Exporter les mesures et les incidents en CSV.
- Gérer les comptes, les rôles et les droits.
- Tracer les actions significatives dans un journal d'audit.
- Détecter l'absence de mesure au niveau du réfrigérateur après 40 minutes sans transmission de tous ses capteurs actifs.

---

## 3. Acteurs et droits

| Capacité | Superuser Django | TECH | MANAGER | CEO |
|---|:---:|:---:|:---:|:---:|
| Consulter le monitoring, les graphiques et les incidents ouverts | Oui (lecture) | Oui | Oui | Oui |
| Accuser réception et commenter | Non | Oui | Oui | Oui |
| Recevoir les notifications d'escalade | Non | t = 0 | t = 1 h | t = 2 h |
| Consulter l'historique | Oui (lecture) | Non | Non | Oui |
| Exporter en CSV | Oui (lecture) | Non | Non | Oui |
| Configurer les seuils | Oui | Non | Non | Oui |
| Gérer les réfrigérateurs et capteurs | Oui | Non | Non | Oui |
| Gérer les comptes et rôles | Oui | Non | Non | Non |
| Consulter le journal d'audit | Oui (lecture) | Non | Non | Non |

**En résumé :**

- **Superutilisateur Django** — crée les comptes `User`, puis leurs profils opérateur distincts dans Django admin. Il supervise en lecture seule et ne traite pas les incidents.
- **Technicien (`TECH`)** — premier niveau d'intervention, notifié dès l'ouverture.
- **Responsable (`MANAGER`)** — notifié après 1 heure.
- **Direction (`CEO`)** — accès aux historiques, exports, seuils et équipements. Il ne gère pas les comptes.

Un `OperatorProfile` est lié à un `User` par une relation un-à-un. Un compte authentifié sans profil peut consulter les tableaux et graphiques, mais pas les incidents. Les graphiques sont disponibles à tous les opérateurs, y compris `TECH`.

---

## 4. Règles métier essentielles

### Cycle d'un incident

```text
Mesure hors plage  →  Incident ouvert
Mesure hors plage  →  même incident (pas de doublon)
Mesure dans la plage  →  Incident résolu
```

Un seul incident ouvert à la fois par réfrigérateur, tous types confondus. L'accusé de réception ne clôture pas l'incident.

### Absence de mesure

- Si au moins un capteur actif publie des mesures, aucun incident de silence n'est créé pour les autres capteurs.
- Si tous les capteurs actifs sont sans mesure acceptée depuis 40 minutes, un incident est créé pour le réfrigérateur et suit la même escalade que les incidents de température.
- La première mesure acceptée par n'importe quel capteur résout cet incident. Si elle est hors plage, un incident de température prend le relais sans chevauchement.
- Un incident de température conserve aussi les températures minimale et maximale observées hors plage ; un incident de silence n'a pas de mesure déclenchante ni d'extrêmes.

### Escalade

| Opérateur | Première alerte | Rappels |
|---|---|---|
| Technicien (`TECH`) | t = 0 | toutes les 20 min |
| Responsable (`MANAGER`) | t = 1 h | toutes les 20 min |
| Direction (`CEO`) | t = 2 h | toutes les 20 min |

L'accusé de réception n'arrête ni les rappels ni l'escalade. Si l'ordonnanceur est en retard, seule la dernière échéance due est envoyée.

### Accusé de réception

- Seul le destinataire d'une notification peut l'accuser.
- Un utilisateur ne peut accuser qu'une seule fois la même notification.
- Un commentaire n'est possible qu'après l'accusé.
- L'accusé et le commentaire sont horodatés et conservés dans la chronologie.

### Seuils

- Plage `[min, max]`, avec `min < max`.
- Valeur globale par défaut ou valeur spécifique à un réfrigérateur.
- Modification prospective : les incidents passés ne sont pas réécrits.
- Périodes d'application datées et non chevauchantes.

### Fiabilité

- Chaque mesure est rattachée à un capteur identifié et actif. En HTTP, un credential capteur révocable authentifie l'appareil ; en MQTT, le compte du broker authentifie le transport et l'UUID du topic identifie le capteur.
- MQTT est le transport V1 du capteur ; l'identité vient de l'UUID du réfrigérateur dans le topic, validée côté serveur. `/api/v1/ingest/measurements/` reste disponible pour les intégrations HTTP. Les deux appliquent les mêmes contrôles et le même service d'ingestion.
- Chaque mesure porte une clé d'idempotence : un rejeu ne crée pas de doublon.
- Les dates de mesure et de réception sont conservées.
- Une mesure ancienne reste dans l'historique mais ne pilote pas l'état courant.
- Si tous les capteurs actifs d'un réfrigérateur cessent de transmettre pendant 40 minutes, un incident de silence est ouvert pour ce réfrigérateur.

---

## 5. Exigences fonctionnelles

| ID | Fonction | Priorité | Résumé |
|---|---|:---:|---|
| F1 | Acquisition | Must | Mesure toutes les 20 min, authentifiée et idempotente. |
| F2 | Seuils | Must | Plage globale ou par réfrigérateur, datée et versionnée. |
| F3 | Incident | Must | Ouverture et clôture automatiques, sans doublon. |
| F4 | Escalade | Must | TECH à t=0, MANAGER à 1 h, CEO à 2 h, rappels toutes les 20 min. |
| F5 | Accusé | Must | Accusé et commentaire par notification, sans arrêter l'escalade. |
| F6 | Journal | Must | Historique complet et chronologie des incidents. |
| F7 | Dashboard | Must | Dernières mesures et courbe avec plage de dates. |
| F8 | Export CSV | Must | Mesures et incidents filtrés. |
| F9 | Comptes | Must | Création, modification, désactivation et rôles. |
| F10 | Audit | Must | Journal append-only des actions significatives. |
| F11 | Perte de mesures du réfrigérateur | Must | Incident après 40 min sans mesure de tous les capteurs actifs. |

---

## 6. Exigences non fonctionnelles

- **Sécurité** — authentification, contrôle d'accès côté serveur, credentials capteurs HTTP hachés et révocables, HTTPS hors développement local. MQTT : broker privé et authentifié, `allow_anonymous false` par défaut, TLS hors réseau maîtrisé, identité du capteur validée depuis le topic ; compte partagé accepté en V1, credentials par capteur et ACL en V2.
- **Traçabilité** — audit append-only, incidents et accusés non modifiables par les opérateurs.
- **Fiabilité** — aucune mesure reçue perdue, rejeux idempotents, transitions atomiques, un seul incident ouvert par périmètre.
- **Performance** — rythme nominal d'une mesure toutes les 20 minutes ; API sous 500 ms en local ; pagination et plages bornées.
- **Ergonomie** — interface française, responsive, statuts `OK` / `ALERTE` explicites.
- **Portabilité** — SQLite en développement, PostgreSQL en production, configuration par variables d'environnement.

---

## 7. Où en est le prototype

**Déjà en place :**

- Modèle `User` pour l'identité, profil `OperatorProfile` séparé en relation un-à-un, superutilisateur Django pour l'administration, rôles TECH/MANAGER/CEO.
- Réfrigérateurs, capteurs, credentials hachés et révocables.
- Seuils globaux et par réfrigérateur, datés et non chevauchants.
- Ingestion authentifiée et idempotente.
- Détection et résolution automatiques des incidents de température.
- Escalade Technicien/Responsable/Direction à t=0/+1 h/+2 h et rappels toutes les 20 minutes via Telegram.
- Accusés de réception, commentaires et chronologie.
- Le dashboard et les graphiques de mesures sont accessibles à tout compte authentifié ; les incidents exigent un profil opérateur.
- Le niveau Direction peut modifier les plages et télécharger les exports CSV avec une période ou sans dates.
- Les incidents de température exposent min/max hors plage ; les incidents de silence gardent une cause sans mesure.

**Reste à faire :**

- Appliquer puis vérifier les migrations de profils et d'extrêmes sur la base locale.
- Vérifier le parcours complet dans le navigateur avec un utilisateur sans profil, TECH, MANAGER, CEO et le superutilisateur.
- Vérifier PostgreSQL et le déploiement du broker MQTT, de l'ordonnanceur et du canal Telegram.
- Choisir l'hébergement hors PythonAnywhere et préparer les sauvegardes/déploiement.

---

## 8. Décisions actées et points ouverts

**Décisions confirmées les 11, 16 et 17 décembre 2026 :**

- Telegram en V1 ; application mobile native en V2.
- Incident après 40 minutes sans mesure de tous les capteurs actifs, résolu à la prochaine mesure acceptée de n'importe quel capteur.
- CEO (ancien N3) : plages, équipements, historique et exports ; pas de gestion des comptes.
- Superutilisateur Django : crée d'abord le User, puis son profil opérateur dans Django admin ; lecture seule sur les incidents.
- Règle TP : un compte sans profil peut consulter les graphiques ; un profil opérateur distinct est exigé pour les incidents. Un seul profil est autorisé par rôle.
- Les exports acceptent `from` et `to` ; sans dates, toutes les lignes autorisées sont exportées.
- MQTT V1 : broker privé et authentifié, UUID du capteur validé côté serveur, compte partagé accepté ; credentials par capteur en V2.
- Hébergement : PythonAnywhere écarté, cible VPS ou conteneur à choisir.

**Encore à préciser :**

1. **Gestion des comptes** — Django admin en V1 ; une interface React dédiée n'est pas prévue dans cette tranche.
2. **Volumes et conservation** — nombre de réfrigérateurs, capteurs, utilisateurs ; conservation indéfinie sans purge.
3. **Temps réel** — polling périodique suffisant pour la V1, sans WebSocket ?
4. **Hébergement** — plateforme et dimensionnement concrets.

---

## 9. Prochaines étapes

1. Appliquer les migrations dans le bon environnement et contrôler les profils migrés.
2. Vérifier les parcours et les droits dans le navigateur avec chacun des profils.
3. Vérifier les exports, les plages, l'historique et les extrêmes d'incident.
4. Finaliser le déploiement MQTT, l'ordonnanceur, la sécurité et l'hébergement.

---

## Validation

| Rôle | Nom | Date | Avis |
|---|---|---|---|
| Encadrant | À renseigner | | |
| Équipe projet | Cold Chain | 10 décembre 2026 | Proposition |
| Recette | À renseigner | | |

---

*Version courte destinée à la validation. Le détail complet — règles, modèle de données, API, critères de recette et annexes — se trouve dans `doc/cahier-des-charges-coldchain-v1.md`.*

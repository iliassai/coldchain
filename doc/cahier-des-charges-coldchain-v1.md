# Cahier des charges — Cold Chain Monitoring

**Version :** 1.4
**Date :** 17 décembre 2026
**Statut :** Proposition mise à jour selon le TP du professeur et les décisions projet
**Objet :** Supervision de la chaîne du froid, détection d'incidents et gestion des alertes  
**Équipe projet :** Cold Chain  
**Document de référence :** `Cahier des charges - Cold Chain Monitoring.pdf`

---

## 1. Résumé exécutif

Cold Chain Monitoring est une application de supervision destinée aux enceintes frigorifiques contenant des produits thermosensibles. Le système acquiert périodiquement la température et l'humidité de chaque réfrigérateur, détecte automatiquement les dépassements de l'intervalle autorisé, crée un incident, puis notifie les opérateurs selon une escalade progressive dans le temps.

Le présent document précise le périmètre, les règles métier, les exigences fonctionnelles et non fonctionnelles, l'architecture technique proposée, les livrables et les critères de recette de la solution. Il constitue la référence commune entre l'équipe projet et l'encadrant.

La proposition retient une architecture Django / Django REST Framework, un capteur ESP8266 avec DHT11 publiant par MQTT vers un broker privé et authentifié, une base SQLite en développement et PostgreSQL en production, un tableau de bord web, des exports CSV, une journalisation d'audit et des notifications Telegram pour la première version. La notification mobile native est proposée en évolution ultérieure, après validation de sa faisabilité.

Les TP fournis par l'encadrant (HTTP et MQTT) ont servi de base pédagogique. Le présent cahier des charges reprend leur cœur métier — plage 2–8 °C, création et clôture d'incident, accusé de réception et commentaire, archive — tout en remplaçant leurs simplifications par les règles cibles du cahier des charges initial, notamment l'escalade temporelle des opérateurs, la gestion multi-réfrigérateurs, la traçabilité, les notifications et un transport MQTT sécurisé au niveau du broker.

---

## 2. Contexte et enjeux

La chaîne du froid impose de maintenir des produits thermosensibles dans une plage de température contrôlée. Une dérive non détectée peut entraîner une perte de qualité, un risque sanitaire, une perte financière ou une non-conformité réglementaire.

Le projet vise à fournir :

- une surveillance continue et fiable des enceintes frigorifiques ;
- une détection automatique et rapide des dépassements ;
- une alerte progressive des bons interlocuteurs ;
- une trace complète des mesures, des incidents et des actions humaines ;
- une capacité d'analyse et d'export des données.

Le système ne pilote pas le réfrigérateur et n'assure pas la maintenance matérielle des capteurs. Il fournit une base technique de supervision, sans prétendre à une certification réglementaire (HACCP, ISO, etc.).

---

## 3. Objectifs

### 3.1 Objectif général

Fournir une application web fiable permettant de surveiller la température et l'humidité de plusieurs réfrigérateurs, de détecter les incidents, de notifier les opérateurs selon une escalade temporelle et de conserver un historique exploitable.

### 3.2 Objectifs spécifiques

- Acquérir les mesures de température et d'humidité de chaque capteur toutes les 20 minutes.
- Configurer un intervalle de température autorisé global ou spécifique à un réfrigérateur.
- Créer automatiquement un incident lorsqu'une mesure sort de l'intervalle autorisé.
- Notifier le niveau 1 dès l'ouverture, le niveau 2 après 1 heure et le niveau 3 après 2 heures, puis rappeler chaque niveau toutes les 20 minutes tant que l'incident reste ouvert.
- Permettre à un opérateur d'accuser réception d'une notification et d'y ajouter un commentaire.
- Conserver un journal consultable des incidents, notifications, accusés de réception et commentaires.
- Afficher un tableau de bord avec les dernières mesures et l'évolution temporelle sur une plage de dates.
- Exporter les mesures et les incidents au format CSV.
- Gérer les comptes, les rôles et les droits selon le principe du moindre privilège.
- Tracer les actions significatives dans un journal d'audit non modifiable par les opérateurs.
- Détecter l'absence de mesures du réfrigérateur lorsque tous ses capteurs actifs sont silencieux depuis 40 minutes.

### 3.3 Démarche pédagogique

Le TP fourni a permis de valider progressivement la logique métier : détection d'incident, affichage des opérateurs, accusé de réception, persistance et archive. Le présent cahier des charges formalise la version cible du projet et explicite les écarts assumés par rapport aux simplifications pédagogiques du TP.

---

## 4. Périmètre

### 4.1 Périmètre inclus

- Acquisition et stockage des mesures de température et d'humidité.
- Gestion de plusieurs réfrigérateurs et de plusieurs capteurs.
- Configuration d'un intervalle de température global ou par réfrigérateur.
- Détection et cycle de vie des incidents de température.
- Détection des capteurs muets.
- Notifications avec escalade temporelle.
- Accusé de réception et commentaires des opérateurs.
- Journal des incidents et chronologie complète.
- Tableau de bord de supervision et historique avec filtre de dates.
- Export CSV des mesures et des incidents.
- Gestion des comptes, des rôles et des permissions.
- Journal d'audit des actions significatives.
- Authentification des utilisateurs et des capteurs.
- Documentation fonctionnelle et technique.
- Tests automatisés et scénario de démonstration.

### 4.2 Périmètre exclu

- Pilotage, régulation ou commande à distance du réfrigérateur.
- Commande d'actionneurs (LED, relais, etc.) : le TP MQTT illustre cette fonctionnalité, mais elle reste hors périmètre du produit.
- Maintenance matérielle des capteurs.
- Application mobile native complète dans la première version : Telegram assure le canal de notification initial ; la notification mobile native est proposée en évolution.
- Analytique avancée de type BI.
- Multi-tenant, gestion par organisation ou par client.
- Certification réglementaire HACCP, ISO ou équivalente.
- Import des anciennes mesures du modèle `Dht11`.
- Suppression automatique des données historiques.
- Supervision temps réel par WebSocket dans la première version.

### 4.3 Hypothèses et arbitrages proposés

| Sujet | Proposition | Justification |
|---|---|---|
| Canal de notification V1 | Telegram | Canal prévu comme solution de secours dans le cahier des charges initial ; il est simple à mettre en œuvre et testable localement. |
| Transport capteur | MQTT obligatoire pour le capteur connecté en V1 ; HTTP(S) conservé pour le simulateur, les tests et la compatibilité | MQTT est imposé par l'encadrant. Le capteur reste simple : l'identité est portée par l'UUID du capteur dans le topic, validée côté serveur ; le broker assure l'authentification du transport. Les deux transports réutilisent le même service d'ingestion et les mêmes contrôles. |
| Application mobile | V2 | La faisabilité et le temps de développement d'une application mobile avec notifications push doivent être validés avec l'encadrant. |
| Gestion des comptes V1 | Interface d'administration Django | Permet de livrer rapidement la création, la modification, la désactivation et l'attribution des rôles. Une interface dédiée pourra suivre. |
| Base de données | SQLite en développement, PostgreSQL en production | SQLite simplifie le prototypage local ; PostgreSQL est requis pour les accès concurrents et le déploiement. |
| Seuils | 2–8 °C par défaut, configurables | La plage 2–8 °C est la règle métier de référence ; elle doit pouvoir être adaptée par réfrigérateur. |
| Absence de mesures du réfrigérateur | Inclus à 40 minutes | S'applique quand tous les capteurs actifs sont silencieux ; règle mise à jour le 16 décembre 2026. |
| Données historiques | Conservation indéfinie | Pas de purge automatique dans la première version. |

---

## 5. Acteurs et rôles

### 5.1 Acteurs

| Acteur | Rôle | Besoins principaux |
|---|---|---|
| **Superutilisateur Django** | Exploitation et administration technique | Créer les comptes et profils dans l'administration Django ; superviser en lecture seule, consulter l'historique, les exports et l'audit. Il n'accuse pas réception et ne commente pas les incidents. |
| **Technicien (`TECH`)** | Profil le plus technique, premier notifié | Consulter le monitoring et les graphiques, accuser réception, commenter, suivre les incidents ouverts. |
| **Responsable (`MANAGER`)** | Responsable intermédiaire | Mêmes droits que `TECH` ; notifié après 1 heure si l'incident n'est pas résolu. |
| **Direction (`CEO`)** | Responsable métier | Droits de `TECH` et `MANAGER`, plus l'historique, l'export CSV, la configuration des seuils et la gestion des équipements. Il ne gère pas les comptes ni les rôles. |
| **Capteur / passerelle IoT** | Envoi des mesures | Publier des mesures de température et d'humidité de manière fiable et idempotente, par MQTT en V1 ; HTTP(S) reste disponible pour le simulateur et la compatibilité. |
| **Système / ordonnanceur** | Traitement automatique | Créer les incidents, planifier et envoyer les notifications, marquer les acquittements manqués, détecter les capteurs muets. |

> Le niveau 3 pilote le métier et les équipements ; l'administrateur reste responsable des comptes, des rôles et de l'exploitation technique. L'administrateur observe les incidents en lecture seule et n'intervient pas dans leur traitement.

### 5.2 Matrice des droits

| Capacité | Superuser | TECH | MANAGER | CEO |
|---|:---:|:---:|:---:|:---:|
| Consulter le monitoring, les graphiques et les incidents ouverts | Oui (lecture) | Oui | Oui | Oui |
| Accuser réception et commenter une notification | Non | Oui | Oui | Oui |
| Recevoir les notifications d'escalade | Non | Dès t = 0 / 1re mesure hors plage | Dès t = 1 h ou 4e mesure hors plage | Dès t = 2 h ou 7e mesure hors plage |
| Consulter l'historique des incidents | Oui (lecture) | Non | Non | Oui |
| Exporter les mesures et incidents en CSV | Oui (lecture) | Non | Non | Oui |
| Configurer l'intervalle de température | Oui | Non | Non | Oui |
| Gérer les réfrigérateurs et les capteurs | Oui | Non | Non | Oui |
| Gérer les comptes et les profils | Oui | Non | Non | Non |
| Consulter le journal d'audit | Oui (lecture) | Non | Non | Non |

Les accès de l'administrateur au monitoring, à l'historique, aux exports et à l'audit sont en **lecture seule** : il ne peut ni acquitter, ni commenter, ni clôturer un incident.

Un compte Django authentifié sans profil opérateur peut consulter les réfrigérateurs et les graphiques, mais ne peut pas consulter les incidents. Le profil opérateur est une relation un-à-un au compte `User`, séparée de son identité et de son mot de passe. Seul le superutilisateur gère les comptes et profils.

---

## 6. Besoins fonctionnels

| ID | Fonction | Priorité | Description synthétique |
|---|---|:---:|---|
| **F1** | Acquisition des mesures | Must | Relever et enregistrer la température et l'humidité de chaque réfrigérateur toutes les 20 minutes. |
| **F2** | Définition de l'intervalle | Must | Définir un intervalle de température autorisé global ou spécifique à un réfrigérateur. |
| **F3** | Détection d'incident | Must | Créer automatiquement un incident lorsqu'une mesure sort de l'intervalle. |
| **F4** | Notification avec escalade | Must | Notifier TECH, MANAGER et CEO selon le calendrier d'escalade, puis rappeler toutes les 20 minutes. |
| **F5** | Accusé de réception | Must | Accuser réception d'une notification et ajouter un commentaire, sans arrêter les notifications ni l'escalade. |
| **F6** | Journal des incidents | Must | Conserver et consulter l'historique complet des incidents, notifications, accusés et commentaires. |
| **F7** | Dashboard de monitoring | Must | Afficher les dernières mesures et l'évolution de la température sur une plage de dates. |
| **F8** | Export CSV | Must | Exporter les mesures et les incidents filtrés au format CSV. |
| **F9** | Gestion des comptes | Must | Créer, modifier et désactiver les comptes, attribuer les rôles, conserver l'historique. |
| **F10** | Traçabilité | Must | Journaliser toute action significative avec auteur, date et objet concerné. |
| **F11** | Perte de mesures du réfrigérateur | Must | Créer un incident si aucun capteur actif du réfrigérateur ne transmet une mesure pendant 40 minutes. |

### 6.1 F1 — Acquisition des mesures

- Chaque capteur relève la température et l'humidité toutes les 20 minutes.
- Le transport est indépendant des règles métier : MQTT est le transport V1 du capteur ; HTTP(S) reste disponible pour le simulateur, les tests et la compatibilité. Les deux alimentent le même service d'ingestion avec la même idempotence et les mêmes horodatages. Un message MQTT n'écrit jamais directement dans les modèles métier.
- En MQTT, l'identité du capteur est portée par l'UUID présent dans le topic et validée côté serveur. Le topic est un identifiant, pas un secret ; l'authentification du transport est assurée par le compte du broker.
- Chaque mesure est associée à un capteur, donc à un réfrigérateur.
- En HTTP(S), le capteur s'authentifie avec un identifiant de credential révocable ; le secret n'est jamais stocké en clair côté serveur. En MQTT, le compte du broker authentifie le transport et l'UUID du topic identifie le capteur.
- Chaque mesure porte un identifiant d'idempotence stable. Un rejeu avec la même clé et le même contenu renvoie la mesure existante sans créer de doublon. Une réutilisation de la même clé avec un contenu différent est rejetée.
- Le serveur conserve l'horodatage de la mesure fourni par le capteur (`measured_at`) et l'horodatage de réception (`received_at`).
- Les dates sont stockées et échangées en UTC, au format ISO 8601.
- Une mesure horodatée trop loin dans le futur est rejetée. La tolérance proposée est de 5 minutes.
- Une mesure reçue par le serveur est persistée. En cas d'échec réseau, le firmware réessaie la même mesure avec la même clé d'idempotence.
- Les mesures en retard ou hors ordre restent conservées pour l'historique, mais ne pilotent pas l'état courant de l'incident si elles sont plus anciennes que la dernière mesure traitée.

### 6.2 F2 — Définition de l'intervalle de température

- Le superutilisateur ou le profil `CEO` définit un intervalle `[min, max]`.
- L'intervalle peut être global (valeur par défaut pour tous les réfrigérateurs) ou spécifique à un réfrigérateur.
- En cas de conflit, l'intervalle spécifique au réfrigérateur prévaut sur l'intervalle global.
- Les intervalles sont datés et versionnés : une modification ne réécrit pas les incidents passés.
- Un nouvel intervalle prend effet à partir de sa date d'application. La prochaine mesure acceptée et chronologiquement plus récente est évaluée avec l'intervalle effectif à sa date.
- `min < max` est obligatoire.
- Les périodes d'application d'un même périmètre ne peuvent pas se chevaucher.
- Une mesure est rejetée si aucun intervalle effectif n'existe pour le réfrigérateur au moment de la mesure.

### 6.3 F3 — Détection et cycle de vie des incidents

- L'évaluation est faite à chaque nouvelle mesure acceptée et chronologiquement plus récente.
- Une température strictement inférieure au minimum ou strictement supérieure au maximum ouvre un incident.
- Pour un incident de température, le système conserve et affiche la température minimale et maximale observées parmi les mesures hors plage de l'incident. L'incident de silence n'a pas de températures extrêmes.
- Les bornes sont incluses : une température égale au minimum ou au maximum est considérée dans la plage.
- Un seul incident de température ouvert à la fois est autorisé par réfrigérateur et par type d'incident.
- L'incident conserve la mesure déclenchante et une copie de l'intervalle appliqué.
- Une nouvelle mesure hors plage pendant un incident ouvert ne crée pas de doublon.
- Une mesure plus récente et dans la plage clôture l'incident : statut `RESOLVED`, date de fin et mesure de résolution renseignées.
- Une mesure rejouée ou une mesure obsolète ne modifie pas l'état de l'incident.
- L'accusé de réception ne clôture pas l'incident et n'interrompt pas les notifications.
- Un administrateur ne peut pas clôturer manuellement un incident de température : la résolution exige une mesure valide du capteur. Il ne peut pas non plus accuser réception ou commenter à la place d'un opérateur. Un mode de simulation administrateur est prévu pour les tests et la démonstration.
- Le nombre de mesures hors plage participe à l'escalade : il peut atteindre un niveau avant son échéance temporelle.

### 6.4 F4 — Notification avec escalade

- Le profil TECH est notifié dès l'ouverture de l'incident (première mesure hors plage).
- Le profil MANAGER est notifié à partir de `t = 1 heure` ou à la quatrième mesure hors plage, selon la première échéance atteinte.
- Le profil CEO est notifié à partir de `t = 2 heures` ou à la septième mesure hors plage, selon la première échéance atteinte.
- Chaque niveau atteint est rappelé toutes les 20 minutes tant que l'incident reste ouvert.
- L'accusé de réception n'arrête ni les rappels ni l'escalade.
- Chaque notification est enregistrée individuellement : destinataire, niveau, canal, destination, date planifiée, échéance d'acquittement, statut d'envoi, tentatives et erreur éventuelle.
- Une notification envoyée sans accusé de réception à l'échéance de 20 minutes est marquée comme manquée.
- Une notification planifiée mais non encore envoyée est annulée si l'incident est résolu avant son envoi.
- En cas de retard de l'ordonnanceur, seule la dernière échéance due est envoyée ; les échéances historiques dépassées ne sont pas toutes rejouées.
- Les erreurs temporaires d'envoi sont réessayées avec un délai borné. Les échecs définitifs sont enregistrés.
- Le canal de la V1 est Telegram. La notification mobile native est une évolution V2.
- Les administrateurs ne reçoivent pas les notifications d'escalade opérateur.

**Calendrier de référence :**

| Opérateur | Première notification | Fréquence | Exemple à t = 1 h 20 |
|---|---|---|---|
| Niveau 1 | ouverture / 1re mesure hors plage | Toutes les 20 min | 5 notifications (0, 20, 40, 60, 80 min) |
| Niveau 2 | 1 h ou 4e mesure hors plage | Toutes les 20 min | 2 notifications (60, 80 min) à cadence nominale |
| Niveau 3 | 2 h ou 7e mesure hors plage | Toutes les 20 min | 0 notification avant 2 h à cadence nominale |

### 6.5 F5 — Accusé de réception et commentaires

- Un opérateur ne peut accuser réception que d'une notification qui lui est destinée.
- L'administrateur ne reçoit pas de notification d'incident et ne peut ni acquitter ni commenter un incident : son accès au traitement des incidents est en lecture seule.
- Un accusé de réception est enregistré avec l'auteur et l'horodatage.
- Un même utilisateur ne peut accuser qu'une seule fois la même notification ; un nouvel appel renvoie l'accusé existant.
- Un commentaire ne peut être ajouté qu'après l'accusé de réception de la notification concernée.
- L'accusé et le commentaire sont visibles dans la chronologie de l'incident pour tous les utilisateurs autorisés à voir cet incident.
- Les accusés et commentaires sont des enregistrements historiques non modifiables par les opérateurs.
- L'accusé de réception ne clôture pas l'incident et ne supprime pas les rappels suivants.

### 6.6 F6 — Journal des incidents

- Le système conserve tous les incidents, ouverts et résolus.
- La liste des incidents est filtrable par statut, type, réfrigérateur et plage de dates.
- Le détail d'un incident contient : réfrigérateur, capteur, type, statut, date de début, date de fin, mesure déclenchante, mesure de résolution et intervalle appliqué. Pour les incidents de température, il affiche aussi les températures minimale et maximale observées hors plage.
- La chronologie contient : ouverture, notifications planifiées/envoyées/manquées, accusés de réception, commentaires et résolution.
- Les profils TECH et MANAGER ne voient que les incidents ouverts. Le profil CEO et le superutilisateur peuvent consulter l'historique résolu.
- Les incidents de test sont masqués par défaut et accessibles explicitement pour les tests de démonstration.

### 6.7 F7 — Dashboard de monitoring

- Affichage de la dernière température et de la dernière humidité par réfrigérateur.
- Affichage de l'âge de la dernière mesure et de l'heure de la mesure.
- Affichage d'un statut clair : `OK` ou `ALERTE`.
- Affichage des incidents ouverts et de leur niveau d'escalade.
- Courbe d'évolution de la température en fonction de la date, avec choix de la plage de dates.
- Tous les comptes authentifiés peuvent afficher les graphiques séparés de température et d'humidité, y compris TECH et les comptes sans profil opérateur.
- Filtres par réfrigérateur et par période.
- Interface en français, lisible sur ordinateur et sur mobile.
- Rafraîchissement périodique raisonnable ou actualisation manuelle ; l'API reste la source de vérité.
- Alignement du rafraîchissement sur le rythme des mesures (20 minutes) pour éviter un polling excessif.

### 6.8 F8 — Export CSV

- Export des mesures filtrées par réfrigérateur, capteur et plage de dates.
- Export des incidents filtrés par statut, type, réfrigérateur et plage de dates.
- Le fichier contient les mêmes données que celles affichées selon les filtres.
- Les exports sont réservés à la Direction (`CEO`) et au superutilisateur Django. Chaque export accepte une date de début et une date de fin ; sans dates, l'export contient tout l'historique autorisé.
- Le fichier est compatible avec un tableur courant (séparateur et encodage documentés).
- L'export est produit de manière sûre, sans exposer de secrets ni de données d'autres organisations.

### 6.9 F9 — Gestion des comptes

- Le superutilisateur Django crée et désactive les comptes `User`.
- Un profil opérateur séparé (`OperatorProfile`) est lié à un compte par une relation un-à-un. Il contient le rôle `TECH`, `MANAGER` ou `CEO` et les coordonnées de notification.
- Chaque rôle opérateur est unique : un seul profil TECH, un seul MANAGER et un seul CEO.
- Un compte sans profil opérateur peut consulter le tableau de bord et les graphiques, mais ne peut ni consulter les incidents ni acquitter/commenter.
- Le superutilisateur crée d'abord le compte, puis son profil opérateur dans l'administration Django. Un superutilisateur n'est pas lui-même un opérateur.
- La désactivation est préférée à la suppression afin de conserver l'historique.
- Les actions de création, modification, désactivation et changement de rôle sont tracées.
- En V1, la gestion des comptes et profils s'effectue dans l'interface d'administration Django, accessible depuis l'application au superutilisateur.
- Les profils `TECH`, `MANAGER` et `CEO` ne peuvent pas gérer les comptes ni les rôles.
- Les parcours d'invitation et de réinitialisation de mot de passe sont définis avant la mise en production.

### 6.10 F10 — Traçabilité

- Toute action significative produit un événement d'audit horodaté, avec acteur (utilisateur ou système), action, type d'objet, identifiant de l'objet et métadonnées utiles.
- Les actions concernées incluent au minimum : connexions, changements d'intervalle, notifications envoyées, accusés de réception, modifications de comptes et transitions d'incident.
- Les événements d'audit sont append-only : ils ne peuvent être ni modifiés ni supprimés par les opérateurs.
- Les secrets, mots de passe, jetons et credentials sont exclus des métadonnées d'audit.
- Le journal d'audit est consultable par l'administrateur avec des filtres.

### 6.11 F11 — Perte de mesures du réfrigérateur

- Le serveur surveille les capteurs actifs rattachés au réfrigérateur. Un capteur inactif ne participe pas au calcul.
- Tant qu'au moins un capteur actif publie une mesure toutes les 40 minutes ou moins, aucun incident de silence n'est créé. Les mesures continuent d'être évaluées avec les seuils habituels.
- Si aucun capteur actif n'a transmis de mesure acceptée depuis 40 minutes, un incident de silence est ouvert pour le réfrigérateur. Pour un capteur qui n'a jamais transmis, le délai commence à sa date d'ajout.
- Un seul incident ouvert à la fois est autorisé par réfrigérateur, quel que soit son type. L'incident de silence suit le même calendrier de notification, d'escalade, d'accusé et de commentaire qu'un incident de température.
- La première mesure acceptée par n'importe quel capteur du réfrigérateur résout l'incident de silence. Si cette mesure est hors plage, l'incident de silence est résolu et l'incident de température est ouvert dans la même transaction ; ils ne sont jamais ouverts en parallèle.
- Les ticks répétés de l'ordonnanceur ne créent pas d'incidents en double. Un réfrigérateur sans capteur actif n'ouvre pas d'incident de silence.
- Règle actée : le seuil est de 40 minutes en V1.

---

## 7. Règles de gestion détaillées

### 7.1 Cycle de vie d'un incident de température

```text
Aucun incident ouvert
        |
        | mesure hors plage (T < min ou T > max)
        v
Incident OUVERT  --- mesure hors plage suivante ---> reste OUVERT (pas de doublon)
        |
        | mesure plus récente dans la plage (min <= T <= max)
        v
Incident RÉSOLU (resolved_at + mesure de résolution)
```

Règles complémentaires :

- Un incident est identifié par son réfrigérateur, son type et son statut.
- Une mesure obsolète ne peut pas clôturer un incident déclenché par une mesure plus récente.
- Un rejeu idempotent ne rejoue pas la logique d'incident.
- L'accusé de réception est indépendant du cycle de vie.

### 7.2 Escalade et rappels

- Ancre temporelle : date de début de l'incident (`started_at`).
- Échéances : `started_at + décalage du niveau + n × 20 minutes`, avec un décalage de 0, 60 ou 120 minutes.
- Tous les temps sont en UTC.
- Un incident résolu annule les envois futurs et les fenêtres d'acquittement encore ouvertes.
- Un accusé de réception ne supprime pas les rappels suivants.
- Si l'ordonnanceur est en retard, seule la dernière échéance due est matérialisée ; les échéances plus anciennes sont considérées comme manquées ou ignorées.

### 7.3 États d'une notification

**Statut d'envoi :**

- `SCHEDULED` : planifiée, pas encore envoyée.
- `SENT` : envoyée au fournisseur.
- `FAILED` : échec définitif après tentatives.
- `CANCELLED` : annulée (incident résolu, fenêtre expirée, etc.).

**Statut d'acquittement :**

- `NOT_SENT` : pas encore envoyée.
- `PENDING` : envoyée, en attente d'accusé.
- `ACKNOWLEDGED` : accusée par le destinataire.
- `MISSED` : échéance dépassée sans accusé.
- `CANCELLED` : annulée.

### 7.4 Horodatage, idempotence et données obsolètes

- `measured_at` : date/heure de la mesure selon le capteur.
- `received_at` : date/heure de réception côté serveur.
- Les deux sont conservés pour le diagnostic.
- Une mesure trop future est rejetée.
- Une mesure en retard est conservée mais ne pilote pas l'état courant si elle est plus ancienne que la dernière mesure traitée.
- La clé d'idempotence est unique par capteur.
- Un rejeu identique renvoie la mesure existante ; une réutilisation conflictuelle est rejetée avec un code 409.

### 7.5 Changement d'intervalle

- Un changement d'intervalle est prospectif : il ne réécrit ni les mesures ni les incidents passés.
- La prochaine mesure acceptée et plus récente est évaluée avec le nouvel intervalle.
- Un élargissement d'intervalle ne clôture pas un incident sans nouvelle mesure.
- Un rétrécissement d'intervalle peut ouvrir un incident à la prochaine mesure hors plage.

### 7.6 Réfrigérateur sans mesure récente

- L'activité est évaluée à l'échelle du réfrigérateur, sur ses capteurs actifs.
- Si au moins un capteur actif transmet une mesure acceptée dans les 40 minutes, aucun incident de silence n'est ouvert.
- Si tous les capteurs actifs sont sans mesure acceptée depuis 40 minutes, un incident de silence est ouvert pour le réfrigérateur et suit le même cycle d'escalade qu'un incident de température.
- La première mesure acceptée par n'importe quel capteur résout l'incident de silence. Si elle est hors plage, elle ouvre l'incident de température dans la même transaction.
- Un réfrigérateur sans capteur actif ne déclenche pas de détection de silence.

---

## 8. Modèle de données

Le modèle conceptuel proposé étend les quatre familles de données du cahier des charges initial : mesures, utilisateurs, incidents et événements.

| Entité | Rôle | Champs principaux |
|---|---|---|
| **User** | Compte utilisateur et rôle | `id`, `email`, `full_name`, `role`, `is_active`, `telegram_chat_id`, `created_at` |
| **Refrigerator** | Enceinte frigorifique | `id`, `name`, `location`, `is_active`, `created_at` |
| **Sensor** | Capteur rattaché à un réfrigérateur | `id`, `refrigerator_id`, `name`, `is_active`, `last_seen_at`, `created_at` |
| **SensorCredential** | Credential révocable du capteur | `id`, `sensor_id`, `secret_hash`, `revoked_at`, `last_used_at` |
| **ThresholdPolicy** | Intervalle de température daté | `id`, `refrigerator_id` (nullable = global), `min_temperature`, `max_temperature`, `effective_from`, `effective_to`, `created_by_id` |
| **Measurement** | Mesure de température/humidité | `id`, `sensor_id`, `threshold_policy_id`, `external_id`, `temperature`, `humidity`, `measured_at`, `received_at` |
| **Incident** | Incident de température ou de perte de mesures du réfrigérateur | `id`, `refrigerator_id`, `sensor_id`, `kind`, `status`, `started_at`, `resolved_at`, `trigger_measurement_id`, `resolution_measurement_id`, `threshold_policy_id` |
| **IncidentNotification** | Notification individuelle | `id`, `incident_id`, `recipient_id`, `escalation_level`, `trigger_type`, `measurement_id`, `channel`, `destination`, `scheduled_for`, `acknowledgement_deadline`, `delivery_status`, `acknowledgement_status`, `sent_at`, `missed_at`, `attempt_count` |
| **IncidentAcknowledgement** | Accusé de réception | `id`, `notification_id`, `user_id`, `acknowledged_at` |
| **IncidentComment** | Commentaire d'opérateur | `id`, `notification_id`, `author_id`, `body`, `created_at` |
| **AuditEvent** | Événement d'audit append-only | `id`, `actor_user_id` (nullable), `action`, `object_type`, `object_id`, `occurred_at`, `metadata` |
| **PushDevice** | Jeton de notification mobile (V2) | `id`, `user_id`, `platform`, `token`, `revoked_at` |

Pour un incident de silence, `trigger_measurement_id` et `threshold_policy_id` sont nuls : le déclencheur est l'absence de mesure, et non une valeur de température.

Contraintes structurantes :

- Un seul incident ouvert par réfrigérateur, tous types confondus.
- Un incident de silence est déclenché uniquement si tous les capteurs actifs sont sans mesure acceptée depuis 40 minutes.
- Un seul intervalle ouvert par périmètre (global ou réfrigérateur).
- Un accusé par notification et par utilisateur.
- Un commentaire est rattaché à une notification accusée.
- Les entités référencées par des mesures, incidents ou audits ne sont pas supprimées : elles sont désactivées.
- Les identifiants publics sont des UUID.
- Les secrets de capteur sont stockés sous forme hachée.

---

## 9. Architecture technique

### 9.1 Stack proposée

| Couche | Choix |
|---|---|
| Backend | Django 6.x, Django REST Framework |
| Base de développement | SQLite |
| Base de production | PostgreSQL |
| Capteur | ESP8266 / NodeMCU + DHT11 |
| Transport capteur V1 | MQTT via broker Mosquitto ; identité = UUID du capteur dans le topic, validée côté serveur |
| Transport capteur de compatibilité | HTTP(S) + credential capteur (simulateur, tests, ancien firmware) |
| Frontend web | React + TypeScript + Vite + shadcn/ui |
| Graphiques | Bibliothèque de charts compatible React |
| Notifications V1 | Telegram Bot API |
| Notifications V2 | Application mobile et notifications push |
| Ordonnanceur | Commande de gestion Django exécutée chaque minute (cron ou équivalent) |
| Déploiement cible | À définir hors PythonAnywhere (VPS ou conteneur) pour Django, broker et adaptateur ; PostgreSQL pour la production |
| Sécurité transport | Broker MQTT privé et authentifié, TLS recommandé (obligatoire hors réseau maîtrisé) ; HTTPS hors développement local |

### 9.2 Composants applicatifs

```text
Capteur ESP8266/DHT11
        |
        +--> MQTT (V1) --> Broker Mosquitto --> Adaptateur MQTT
        |                (privé, authentifié)   (subscriber)
        |                                          |
        +--> HTTP(S) (compatibilité, simulateur) --+--> Service d'ingestion idempotent
                                                       |
                                 +---------------------+---------------------+
                                 v                     v                     v
                        Service de seuils     Service de notifications   Service d'audit
                        et d'incidents        et d'escalade
                                 |                     |
                                 +---------------------+
                                                       v
                                 PostgreSQL (production) / SQLite (développement)
                                                       |
                                                       +--> Ordonnanceur de notifications
                                                       +--> Telegram / push mobile
                                                       +--> Frontend web React
```

Principes :

- Le backend est la source de vérité : ni le capteur ni le frontend ne décident de l'état d'un incident, du niveau d'escalade ou de l'envoi d'une notification.
- L'ingestion est indépendante du transport : MQTT (V1) et HTTP(S) (compatibilité) appellent le même service et les mêmes contrôles (identité, idempotence, horodatages, seuils).
- Les transitions d'incident et l'ingestion sont atomiques dans une transaction.
- Les notifications sont persistées avant envoi ; l'ordonnanceur est idempotent.
- Le frontend ne fait qu'afficher et déclencher des actions autorisées par l'API.
- Les permissions sont appliquées côté serveur ; masquer un bouton dans l'interface ne constitue pas une autorisation.

### 9.3 Déploiement et exploitation

- Développement local avec SQLite et serveur Django de développement.
- Production avec PostgreSQL, HTTPS, secrets injectés par variables d'environnement.
- Sauvegardes et procédure de restauration documentées.
- Rotation et révocation des credentials capteurs.
- Journalisation structurée et supervision des erreurs d'envoi.
- Vérification des accès concurrents sur PostgreSQL avant mise en production.

### 9.4 Politique de sécurité du transport MQTT

Le capteur est un équipement contraint : il n'a pas à porter lui-même la sécurité (pas de certificat par capteur, pas de secret applicatif dans le payload). La sécurité est reportée sur trois points :

1. **Broker** : écoute sur loopback ou réseau privé, jamais exposé sur Internet ; authentification obligatoire (`allow_anonymous false` par défaut) ; TLS obligatoire dès que le lien traverse un réseau non maîtrisé ; compte partagé des capteurs accepté en V1, avec montée vers un credential par capteur et des ACL par topic en V2.
2. **Adaptateur** : unique abonné autorisé à ingérer ; il valide le topic, l'UUID du capteur, l'existence et l'activité du capteur, le schéma et les bornes du payload ; il appelle le service d'ingestion et n'écrit jamais directement dans les modèles.
3. **Service d'ingestion** : conserve l'identité, l'idempotence, les horodatages, les seuils et les incidents.

Le topic porte l'identité (`coldchain/v1/sensors/{sensor_uuid}/measurements`), pas l'authentification. Le mode anonyme n'est autorisé que comme commutateur de développement explicite, lié à loopback. Le risque résiduel — un capteur partageant le compte broker peut publier sous l'identité d'un autre — est accepté pour la V1 pédagogique et documenté dans `doc/security-policy.md` ; il est réduit en V2 par des credentials par capteur.

---

## 10. Interfaces et API

### 10.1 Authentification et comptes

| Méthode | Endpoint | Usage | Version |
|---|---|---|---|
| POST | `/auth/token/` | Connexion et obtention de jetons pour mobile | V2 |
| POST | `/auth/token/refresh/` | Rafraîchissement de jeton | V2 |
| GET | `/api/v1/users/me/` | Identité et rôle de l'utilisateur courant | V1 |
| GET | `/api/v1/users/` | Liste des comptes (admin) | V1/V2 |
| POST | `/api/v1/users/` | Création d'un compte (admin) | V1/V2 |
| PATCH | `/api/v1/users/{id}/` | Modification d'un compte (admin) | V1/V2 |
| POST | `/api/v1/users/{id}/deactivate/` | Désactivation d'un compte (admin) | V1/V2 |

### 10.2 Réfrigérateurs, capteurs et seuils

| Méthode | Endpoint | Usage | Accès |
|---|---|---|---|
| GET | `/api/v1/refrigerators/` | Liste des réfrigérateurs | Opérateurs et admin |
| POST | `/api/v1/refrigerators/` | Création | Superutilisateur ou CEO |
| GET | `/api/v1/refrigerators/{id}/` | Détail, seuil effectif, dernière mesure | Opérateurs et admin |
| PATCH | `/api/v1/refrigerators/{id}/` | Modification | Superutilisateur ou CEO |
| GET/POST | `/api/v1/refrigerators/{id}/sensors/` | Liste / création de capteurs | Superutilisateur ou CEO |
| POST | `/api/v1/sensors/{id}/credentials/rotate/` | Rotation du credential | Admin |
| GET | `/api/v1/thresholds/` | Liste des intervalles | Opérateurs et admin |
| POST | `/api/v1/thresholds/` | Création d'un intervalle | Superutilisateur ou CEO |

### 10.3 Ingestion capteur

| Méthode | Endpoint | Usage |
|---|---|---|
| POST | `/api/v1/ingest/measurements/` | Envoi d'une mesure authentifiée par credential capteur |
| POST | `/api/post` | Adaptateur de compatibilité pour l'ancien payload `temp`/`hum` |

L'ingestion HTTP exige un credential capteur et une clé d'idempotence. Le capteur ne fournit pas lui-même son `sensor_id` : l'identité est déduite du credential côté serveur. Ce chemin reste disponible pour le simulateur, les tests et l'ancien firmware.

**Transport MQTT V1 (capteur connecté).** Contrat proposé :

- topic de publication `coldchain/v1/sensors/{sensor_uuid}/measurements` ; abonnement de l'adaptateur `coldchain/v1/sensors/+/measurements` ;
- l'UUID du topic identifie le capteur ; il est validé côté serveur (UUID valide, capteur existant et actif) ; le topic n'est pas un secret ;
- payload JSON `{"schema_version":1,"idempotency_key":"…","measured_at":"…Z","temperature":4.2,"humidity":61.0}` ; le secret HTTP du capteur n'est **pas** envoyé sur MQTT ;
- QoS 1, `retain=false`, accusé après validation et commit ; les doublons sont absorbés par l'idempotence ;
- broker Mosquitto privé et authentifié ; `allow_anonymous false` par défaut ; TLS obligatoire hors réseau maîtrisé ; compte capteur partagé accepté en V1, credentials par capteur et ACL par topic en V2 ;
- subscriber dédié (`manage.py mqtt_ingest`) qui appelle le même service d'ingestion que HTTP ; il n'écrit jamais directement dans les modèles ;
- MQTT reste un canal d'**ingestion** : dashboard, historique, exports, accusés et audit restent exposés par l'API HTTP. La commande de LED du TP est hors périmètre.

### 10.4 Monitoring, incidents et notifications

| Méthode | Endpoint | Usage | Accès |
|---|---|---|---|
| GET | `/api/v1/measurements/` | Historique filtré et paginé | Opérateurs et admin |
| GET | `/api/v1/measurements/latest/` | Dernière mesure par capteur/réfrigérateur | Opérateurs et admin |
| GET | `/api/v1/refrigerators/{id}/measurements/` | Série de mesures pour un graphique | Opérateurs et admin |
| GET | `/api/v1/dashboard/summary/` | Synthèse du dashboard | Opérateurs et admin |
| GET | `/api/v1/incidents/` | Liste des incidents (ouverts par défaut) | Opérateurs et admin |
| GET | `/api/v1/incidents/{id}/` | Détail d'un incident | Opérateurs et admin |
| GET | `/api/v1/incidents/{id}/timeline/` | Chronologie complète | Opérateurs et admin |
| POST | `/api/v1/notifications/{id}/acknowledgements/` | Accusé de réception | Destinataire |
| POST | `/api/v1/notifications/{id}/comments/` | Commentaire après accusé | Destinataire |

### 10.5 Exports, audit et santé

| Méthode | Endpoint | Usage | Accès |
|---|---|---|---|
| GET | `/api/v1/exports/measurements.csv` | Export des mesures, dates from/to optionnelles | CEO et superutilisateur |
| GET | `/api/v1/exports/incidents.csv` | Export des incidents, dates from/to optionnelles ou tout | CEO et superutilisateur |
| GET | `/api/v1/audit-events/` | Journal d'audit | Admin |
| GET | `/api/v1/health/live/` | Vivacité du processus | Infrastructure |
| GET | `/api/v1/health/ready/` | Disponibilité de la base et des dépendances | Infrastructure |

---

## 11. Exigences non fonctionnelles

| Catégorie | Exigence |
|---|---|
| **Sécurité** | Authentification de chaque utilisateur ; contrôle d'accès côté serveur selon le rôle ; credentials capteurs HTTP hachés, révocables et rotatifs ; protection CSRF pour les sessions web ; limitation de débit sur les endpoints sensibles ; aucun secret dans le dépôt. MQTT V1 : broker privé et authentifié, `allow_anonymous false` par défaut, TLS hors réseau maîtrisé, identité du capteur validée depuis le topic, compte partagé accepté en V1 avec montée vers des ACL par capteur. Détail : `doc/security-policy.md`. |
| **Traçabilité** | Journal d'audit append-only pour les actions significatives ; incidents, notifications, accusés et commentaires non modifiables par les opérateurs ; acteur, date et objet enregistrés. |
| **Fiabilité** | Toute mesure reçue par le serveur est persistée ; les rejeux sont idempotents ; les transitions d'incident sont atomiques ; un seul incident ouvert par périmètre ; l'ordonnanceur respecte le calendrier d'escalade et persiste les résultats d'envoi. |
| **Performance** | Rythme nominal : une mesure toutes les 20 minutes par capteur ; temps de réponse API cible inférieur à 500 ms en environnement local ; pagination et plage de dates bornée pour l'historique ; indexation adaptée. |
| **Ergonomie** | Interface en français, lisible et responsive sur ordinateur et mobile ; états `OK` / `ALERTE` explicites ; messages d'erreur compréhensibles ; actions critiques confirmées. |
| **Maintenabilité** | Séparation des responsabilités par domaine ; code lisible ; migrations versionnées ; tests automatisés ; documentation technique à jour. |
| **Portabilité** | Configuration par variables d'environnement ; SQLite en local et PostgreSQL en production ; pas de dépendance à un poste de développeur particulier. |
| **Exploitabilité** | Exports CSV compatibles tableur ; sauvegardes et restauration documentées ; logs exploitables ; endpoints de santé ; procédure de rotation des credentials. |
| **Compatibilité** | MQTT est le transport V1 du capteur ; HTTP(S) et les anciennes routes `/api/get` et `/api/post` restent disponibles pour le simulateur, les tests et la migration, puis sont dépréciées proprement sans modifier le contrat métier. |
| **Disponibilité** | Pas d'exigence de haute disponibilité pour la V1 ; le système doit toutefois résister aux redémarrages de l'ordonnanceur et aux erreurs temporaires du fournisseur de notifications. |

---

## 12. Livrables et planning

| Livrable | Contenu | Échéance |
|---|---|---|
| **Cahier des charges** | Le présent document | 10 décembre 2026 |
| **Conception** | Architecture, modèle de données, maquettes du dashboard, contrat d'API | À définir avec l'encadrant |
| **Prototype** | Backend Django/DRF, capteur ou simulateur, dashboard web, notifications Telegram | À définir avec l'encadrant |
| **Documentation** | Guide d'utilisation, documentation technique, procédure d'installation et d'exploitation | À définir avec l'encadrant |
| **Démonstration** | Scénario complet : mesure, incident, escalade, accusé, résolution, archive, export | À définir avec l'encadrant |
| **Recette** | Rapport de tests et procès-verbal de conformité | À définir avec l'encadrant |

### Planning proposé par lots

| Lot | Contenu | Statut proposé |
|---|---|---|
| **Lot 1 — Socle métier** | Modèle de données, ingestion authentifiée et idempotente, seuils, incidents de température, notifications Telegram, accusés et commentaires, chronologie. | Réalisé dans le prototype actuel |
| **Lot 2 — Complétude backend** | API de lecture des réfrigérateurs et mesures, exports CSV, audit générique, incidents d'absence de mesures, capacités de gestion N3, adaptateur MQTT, contrat OpenAPI. | Réalisé, sauf dashboard summary (si requis) |
| **Lot 3 — Frontend web** | Interface React, dashboard, historique avec plage de dates, incidents, accusés et commentaires, gestion des rôles à l'affichage. | À planifier après le lot 2 |
| **Lot 4 — Intégration et démonstration** | Intégration capteur réel, tests de bout en bout, déploiement, documentation, scénario de démonstration. | À planifier |
| **Lot 5 — Évolutions** | Notification mobile native, analytique avancée, optimisation et industrialisation. | V2 |

---

## 13. Critères de recette

| Exigence | Test | Résultat attendu |
|---|---|---|
| **F1** | Publier une mesure MQTT valide sur le topic d'un capteur actif | La mesure est acceptée, associée au bon capteur/réfrigérateur et visible dans l'historique. |
| **F1** | Publier sur le topic d'un UUID inconnu, inactif ou malformé | Le message est rejeté et journalisé ; aucune mesure n'est créée. |
| **F1** | Rejouer la même mesure avec la même clé | Aucun doublon ; la mesure existante est renvoyée. |
| **F1** | Envoyer une mesure HTTP sans credential ou avec un credential révoqué | La requête est rejetée (401/403) ; ce chemin reste réservé au simulateur et à la compatibilité. |
| **F1** | Tenter de joindre le broker en anonyme sur un réseau exposé | La configuration est refusée ; le mode anonyme reste limité au développement local sur loopback. |
| **F2** | Modifier l'intervalle global ou d'un réfrigérateur | La prochaine mesure utilise le nouvel intervalle ; les incidents passés ne sont pas réécrits. |
| **F2** | Connecté comme CEO, créer un intervalle ou modifier un réfrigérateur/capteur | L'opération est autorisée et tracée dans l'audit. |
| **F3** | Envoyer une mesure hors intervalle | Un incident est créé automatiquement et apparaît dans le journal. |
| **F3** | Envoyer une mesure dans l'intervalle après un incident | L'incident est résolu avec date de fin et mesure de résolution. |
| **F3** | Envoyer une mesure obsolète ou rejouée | L'état de l'incident n'est pas modifié. |
| **F4** | Laisser un incident ouvert jusqu'à t = 1 h 20 | TECH a reçu 5 notifications, MANAGER en a reçu 2, CEO aucune. |
| **F4** | Laisser un incident ouvert jusqu'à t = 2 h | CEO reçoit sa première notification à t = 2 h. |
| **F4** | Accuser réception d'un incident encore ouvert | L'opérateur reste notifié toutes les 20 minutes ; l'escalade a lieu à 1 h et 2 h. |
| **F5** | Accuser réception avec un commentaire | L'accusé, le commentaire, l'auteur et l'heure sont enregistrés dans le journal. |
| **F5** | Tenter de commenter sans accusé | La requête est refusée. |
| **F5** | Connecté en administrateur, tenter d'accuser réception ou de commenter | La requête est refusée (403) ; l'accès administrateur aux incidents reste en lecture seule. |
| **F6** | Consulter l'historique d'un incident | Les notifications, accusés, commentaires et la résolution sont visibles. |
| **F7** | Choisir une plage de dates sur le dashboard | La courbe affiche uniquement les mesures de la plage. |
| **F8** | Exporter les données en CSV | Le fichier contient les mêmes données que celles affichées. |
| **F9** | Se connecter avec un compte sans droit d'administration | La gestion des comptes et des rôles reste inaccessible. |
| **F9** | Connecté comme CEO, tenter de gérer les comptes | La requête est refusée (403). |
| **F9** | Utiliser les exports CSV avec TECH/MANAGER | L'accès est refusé (403). Les graphiques restent autorisés. |
| **F10** | Modifier un seuil ou un compte | Un événement d'audit horodaté et attribué est créé. |
| **F10** | Tenter de modifier ou supprimer un événement d'audit | L'opération est refusée. |
| **F10** | Connecté comme TECH, MANAGER ou CEO, ouvrir le journal d'audit | L'accès est refusé ; seul le superutilisateur consulte l'audit. |
| **F11** | Interrompre un capteur, alors qu'un autre capteur du même réfrigérateur continue d'envoyer des mesures dans la plage | Aucun incident de silence n'est créé. |
| **F11** | Interrompre tous les capteurs actifs d'un réfrigérateur pendant 40 minutes | Un seul incident de silence est créé pour le réfrigérateur et suit l'escalade standard. |
| **F11** | Reprendre l'envoi depuis n'importe quel capteur après un incident de silence | L'incident de silence est résolu ; une mesure hors plage ouvre un incident de température distinct, sans chevauchement. |
| **Sécurité** | Accéder à une API opérateur sans authentification | La requête est rejetée. |
| **Fiabilité** | Simuler deux ingestions concurrentes pour le même réfrigérateur | Un seul incident ouvert est créé. |

---

## 14. Risques et points de vigilance

| Risque | Impact | Mesure de mitigation |
|---|---|---|
| Canal de notification mobile non disponible en V1 | Écart avec la recommandation initiale | Telegram en V1, application mobile en V2 après validation de faisabilité. |
| Absence d'audit générique | Traçabilité incomplète | Implémenter les événements append-only avant la recette finale. |
| Accès concurrents sur SQLite | Risque de doublons ou d'incohérences | Utiliser PostgreSQL en production et tester les verrous et contraintes. |
| Réfrigérateur sans mesures non détecté | Perte de surveillance silencieuse | Exécuter la détection périodique F11 et vérifier le seuil de 40 minutes pour tous les capteurs actifs. |
| Broker MQTT mal configuré (anonyme, exposé, sans TLS) | Injection ou interception de mesures | Broker privé et authentifié, `allow_anonymous false` par défaut, TLS hors réseau maîtrisé ; identité validée depuis le topic ; ACL par capteur en V2. |
| Mesure perdue côté capteur avant réception | Trou dans l'historique | Réessais avec la même clé ; documenter la limite de persistance après redémarrage du capteur. |
| Volume de données croissant | Lenteur des requêtes | Pagination, indexation, plage de dates bornée, export streamé. |
| Secrets dans l'historique Git | Fuite de credentials | Révoquer et renouveler les secrets ; nettoyer l'historique avant publication. |
| Mauvaise configuration des seuils | Faux incidents ou incidents manqués | Validation `min < max`, périodes non chevauchantes, tests de précédence. |
| Dépendance à Telegram | Indisponibilité du fournisseur | Retry borné, journalisation, solution de secours à définir. |
| Rôles mal appliqués côté frontend | Contournement des droits | Autorisation serveur obligatoire ; le frontend n'est qu'une aide à la navigation. |

---

## 15. Décisions actées et points encore ouverts

### 15.1 Décisions actées (11 et 16 décembre 2026)

| Sujet | Décision |
|---|---|
| Transport capteur | MQTT V1 ; broker privé et authentifié ; UUID du capteur dans le topic, validé côté serveur |
| Sécurité par capteur | Faiblesse acceptée en V1 : compte broker partagé ; credentials et ACL par capteur possibles en V2 |
| Absence de mesure du réfrigérateur (confirmée le 16 décembre) | Incident si tous les capteurs actifs sont sans mesure acceptée pendant 40 minutes ; résolution à la prochaine mesure de n'importe quel capteur |
| Droits N3 | Toutes les permissions métier : historique, exports, seuils et équipements ; pas de gestion des comptes |
| Administrateur | Comptes, rôles et exploitation technique via Django admin ; lecture seule sur les incidents |
| Canal de notification | Telegram en V1 ; application mobile native en V2 |
| Hébergement | PythonAnywhere écarté ; cible à choisir (VPS ou conteneur) pour Django, broker et adaptateur |

### 15.2 Points encore ouverts

1. **Interface de gestion des comptes :** administration Django en V1, interface dédiée en V2 ?
2. **Authentification mobile :** session, Basic Auth ou jetons courts pour les clients mobiles (V2).
3. **Volume cible :** nombre de réfrigérateurs, capteurs, utilisateurs et mesures attendus.
4. **Conservation des données :** confirmer la conservation indéfinie sans purge automatique.
5. **Anciennes données :** confirmer l'absence d'import des mesures `Dht11` historiques.
6. **Temps réel :** confirmer que le polling périodique suffit en V1, sans WebSocket.
7. **Accès au journal d'audit :** administrateur seul, ou lecture en plus pour le N3 ?
8. **Hébergement :** choisir la plateforme concrète et le dimensionnement.

---

## 16. État d'avancement du prototype au 11 décembre 2026

Cette section est indicative : elle permet de situer le prototype actuel par rapport au présent cahier des charges. Elle ne réduit pas le périmètre cible.

| Domaine | État | Commentaire |
|---|---|---|
| Modèle utilisateur et profils | Implémenté | User email distinct du profil opérateur un-à-un ; rôles TECH, MANAGER, CEO ; administration par Django superuser. |
| Réfrigérateurs, capteurs et credentials | Implémenté | Modèles, credential haché et révocable, provisioning. |
| Seuils globaux et par réfrigérateur | Implémenté | Politiques datées, immuables, sans chevauchement. |
| Ingestion authentifiée et idempotente | Implémenté | `/api/v1/ingest/measurements/` et adaptateur `/api/post`. |
| Adaptation MQTT V1 | Implémentée | Commande `mqtt_ingest` : validation de l'UUID du topic, appel du service d'ingestion partagé, aucune écriture directe dans les modèles. La configuration du broker privé et le déploiement restent à faire. |
| Détection et résolution d'incident de température | Implémenté | Transactions atomiques, contrainte d'unicité, gestion des mesures obsolètes. |
| Notifications et escalade Telegram | Implémenté | N1 à l'ouverture, N2 à 1 h ou à la 4e mesure hors plage, N3 à 2 h ou à la 7e, rappels toutes les 20 min. |
| Accusé de réception et commentaires | Implémenté | Par notification, avec auteur, date et chronologie. |
| Journal d'incident et chronologie | Implémenté | API liste, détail et timeline. |
| Simulation d'incident de test | Implémenté | Via l'administration Django, avec données de test isolées. |
| API de lecture des réfrigérateurs et mesures | Implémenté | Réfrigérateurs, utilisateur courant et historique borné/paginé des mesures. |
| Dashboard web React et historique | Planifié | Le dashboard actuel est une page de développement statique ; les API de lecture sont prêtes pour le frontend. |
| Exports CSV | Implémenté | Mesures et incidents filtrés, réservés N3/admin, avec limite de lignes. |
| Audit générique append-only | Implémenté | Événements immuables pour les changements de seuils, équipements, comptes/rôles, accusés/commentaires, credentials et transitions d'incident ; API réservée à l'administrateur. |
| Incident d'absence de mesures | Implémenté | Un incident `SENSOR_SILENT` par réfrigérateur après 40 min sans mesure de tous les capteurs actifs ; résolu à la prochaine mesure acceptée. |
| Capacités de gestion N3 | Implémenté | Création/modification des réfrigérateurs et capteurs, création des seuils globaux et par réfrigérateur ; pas de gestion des comptes. |
| Contrat OpenAPI et endpoint utilisateur courant | Implémenté | `GET /api/v1/users/me/`, le schéma (`doc/api/openapi.yaml`) et les données/étapes de smoke-test (`doc/api/smoke-test.md`) sont disponibles ; aucun endpoint de connexion opérateur n'est encore fourni. |
| Notification mobile native | V2 | Hors périmètre backend actuel. |
| Vérification PostgreSQL et déploiement | Planifié | Les tests actuels tournent sur SQLite ; les accès concurrents doivent être vérifiés sur PostgreSQL. L'hébergement cible reste à choisir hors PythonAnywhere. |

**Vérifications effectuées :**

- `python manage.py check` : aucune erreur.
- `makemigrations --check --dry-run` : aucun changement ; `migrate --check` : aucune migration en attente.
- Suite de tests Django : 99 tests réussis.
- Dernier point vérifié : `982f9c7 feat: add level 3 business management APIs`.
- Branche de travail : `feat/cold-chain-backend-v1`.

---

## 17. Annexes

### A. Correspondance entre le TP et le présent cahier des charges

| Élément du TP | Statut dans le présent CDC | Commentaire |
|---|---|---|
| Plage normale 2–8 °C | Repris | La plage reste la valeur par défaut, mais devient configurable. |
| Détection d'un incident hors plage | Repris | Détection automatique conservée et renforcée par des transactions atomiques. |
| Compteur d'alertes | Repris comme critère d'escalade complémentaire | Le compteur de lectures hors plage peut déclencher un niveau avant son échéance temporelle. |
| Opérateur 1 si compteur > 0 | Repris | TECH est notifié à l'ouverture, dès la première lecture hors plage. |
| Opérateur 2 si compteur > 3 | Repris | MANAGER est notifié à la 4e lecture hors plage ou à t = 1 h, selon la première échéance atteinte. |
| Opérateur 3 si compteur > 6 | Repris | CEO est notifié à la 7e lecture hors plage ou à t = 2 h, selon la première échéance atteinte. |
| Accusé de réception et commentaire | Repris et étendu | Le CDC cible les rattache à une notification, avec auteur et horodatage. |
| Persistance des incidents | Repris et étendu | Ajout des notifications, accusés, commentaires, résolution et audit. |
| Archive et page détail | Repris et étendu | Devient le journal des incidents avec chronologie complète. |
| Incident unique global | Remplacé | Le CDC cible gère un incident par réfrigérateur et par type. |
| Absence d'authentification | Remplacé | Authentification humaine et credentials capteurs requis. |
| Absence de notifications | Remplacé | Escalade N1/N2/N3 avec rappels. |
| Absence d'export CSV | Remplacé | Export inclus pour N3/admin. |
| Absence d'audit | Remplacé | Journal d'audit append-only. |
| Absence de détection de perte de mesures | Remplacé | Incident réfrigérateur après 40 minutes sans mesure de tous les capteurs actifs. |
| Dashboard avec graphiques | Conservé et étendu | Ajout du filtre de dates, du multi-réfrigérateur et de la consultation mobile. |
| TP MQTT : broker Mosquitto | Transport V1 retenu | MQTT est le transport du capteur connecté ; HTTP(S) reste le chemin de compatibilité. |
| TP MQTT : publication toutes les 5 secondes | Non repris | La cadence cible reste 20 minutes ; 5 secondes seulement pour une démonstration courte. |
| TP MQTT : broker anonyme sur `1883` | Remplacé | Broker privé et authentifié, `allow_anonymous false` par défaut ; ACL par capteur en V2 ; TLS hors réseau maîtrisé. |
| TP MQTT : subscriber écrivant directement `Dht11` | Remplacé | Le subscriber valide le topic et appelle le même service d'ingestion (identité, idempotence, seuils, incidents). |
| TP MQTT : commande de LED | Exclu | La commande d'actionneurs est hors périmètre du produit. |

**Conclusion :** les deux TP sont des sous-ensembles pédagogiques cohérents avec le cœur métier. Le présent cahier des charges conserve ce cœur, traite le TP HTTP comme référence fonctionnelle et le TP MQTT comme transport V1 du capteur connecté (identité par topic, broker privé et authentifié), et remplace explicitement leurs règles simplifiées par les règles cibles du cahier des charges initial.

### B. Glossaire

- **Incident :** événement ouvert lorsqu'une mesure sort de l'intervalle autorisé ou lorsqu'un capteur ne donne plus signe de vie.
- **Escalade :** notification progressive des niveaux 1, 2 et 3 selon le temps écoulé depuis l'ouverture de l'incident.
- **Accusé de réception (ACK) :** confirmation par un opérateur qu'il a pris connaissance d'une notification.
- **Réfrigérateur sans mesure récente :** aucun capteur actif du réfrigérateur n'a transmis de mesure acceptée pendant 40 minutes.
- **Seuil / intervalle :** bornes minimale et maximale de température autorisées.
- **Mesure déclenchante :** mesure à l'origine de l'ouverture d'un incident.
- **Mesure de résolution :** mesure revenue dans la plage et qui clôture l'incident.
- **Idempotence :** propriété qui garantit qu'un rejeu de la même requête ne crée pas de doublon.
- **Audit append-only :** journal auquel on ajoute des événements sans pouvoir les modifier ni les supprimer.

### C. Validation du document

| Rôle | Nom | Date | Avis / signature |
|---|---|---|---|
| Porteur du besoin / encadrant | À renseigner |  |  |
| Équipe projet | Cold Chain | 10 décembre 2026 | Proposition |
| Vérificateur / recette | À renseigner |  |  |

---

*Document rédigé pour le projet Cold Chain Monitoring. Les points encore ouverts de la section 15.2 doivent être confirmés avant la recette finale.*

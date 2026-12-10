# Cahier des charges — Cold Chain Monitoring

**Version courte — proposition à valider**

**Version :** 1.2 · **Date :** 10 décembre 2026 · **Équipe :** Cold Chain
**Document détaillé :** `doc/cahier-des-charges-coldchain-v1.md`

---

## 1. En bref

Cold Chain Monitoring est une application web de supervision d'enceintes frigorifiques. Un capteur ESP8266/DHT11 relève la température et l'humidité toutes les 20 minutes et les publie par MQTT vers un broker privé. Le serveur détecte les sorties de plage, ouvre un incident et alerte progressivement les opérateurs.

L'objectif est simple : **ne jamais laisser une dérive de température passer inaperçue**, et garder une trace complète de ce qui s'est passé.

---

## 2. Notre proposition

- Acquérir automatiquement température et humidité toutes les 20 minutes, par capteur.
- Recevoir les mesures par MQTT, transport V1 du capteur : broker privé et authentifié, identité portée par l'UUID du capteur dans le topic et validée côté serveur. HTTP(S) reste disponible pour le simulateur et la compatibilité.
- Définir une plage autorisée globale ou propre à chaque réfrigérateur (2–8 °C par défaut).
- Ouvrir un incident dès qu'une mesure sort de la plage, et le clôturer au retour dans la plage.
- Alerter N1, puis N2 et N3 selon une escalade temporelle, avec rappels toutes les 20 minutes.
- Permettre à chaque opérateur d'accuser réception et de commenter, sans arrêter l'escalade.
- Conserver un journal complet des incidents, notifications, accusés et commentaires.
- Afficher un tableau de bord avec les dernières mesures et l'historique par plage de dates.
- Exporter les mesures et les incidents en CSV.
- Gérer les comptes, les rôles et les droits.
- Tracer les actions significatives dans un journal d'audit.
- Détecter un capteur muet après 40 minutes sans mesure *(règle à confirmer)*.

---

## 3. Acteurs et droits

| Capacité | Admin | N1 | N2 | N3 |
|---|:---:|:---:|:---:|:---:|
| Consulter le monitoring et les incidents ouverts | Oui (lecture) | Oui | Oui | Oui |
| Accuser réception et commenter | Non | Oui | Oui | Oui |
| Recevoir les notifications d'escalade | Non | t = 0 | t = 1 h | t = 2 h |
| Consulter l'historique | Oui (lecture) | Non | Non | Oui |
| Exporter en CSV | Oui (lecture) | Non | Non | Oui |
| Configurer les seuils | Oui | Non | Non | Oui |
| Gérer les réfrigérateurs et capteurs | Oui | Non | Non | Oui |
| Gérer les comptes et rôles | Oui | Non | Non | Non |
| Consulter le journal d'audit | Oui (lecture) | Non | Non | Non |

**En résumé :**

- **Administrateur** — profil IT : comptes, rôles, assistance technique sur l'infrastructure. Il supervise en lecture seule et ne traite pas les incidents.
- **N1** — premier niveau d'intervention, notifié dès l'ouverture.
- **N2** — responsable intermédiaire, notifié après 1 heure.
- **N3** — responsable métier : historiques, exports, seuils et équipements. Il ne gère pas les comptes.

---

## 4. Règles métier essentielles

### Cycle d'un incident

```text
Mesure hors plage  →  Incident ouvert
Mesure hors plage  →  même incident (pas de doublon)
Mesure dans la plage  →  Incident résolu
```

Un seul incident de température ouvert à la fois par réfrigérateur. L'accusé de réception ne clôture pas l'incident.

### Escalade

| Opérateur | Première alerte | Rappels |
|---|---|---|
| N1 | t = 0 | toutes les 20 min |
| N2 | t = 1 h | toutes les 20 min |
| N3 | t = 2 h | toutes les 20 min |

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
- MQTT est le transport V1 du capteur ; l'identité vient de l'UUID du topic, validée côté serveur. HTTP(S) reste le transport de compatibilité. Les deux appliquent les mêmes contrôles et le même service d'ingestion.
- Chaque mesure porte une clé d'idempotence : un rejeu ne crée pas de doublon.
- Les dates de mesure et de réception sont conservées.
- Une mesure ancienne reste dans l'historique mais ne pilote pas l'état courant.
- Un capteur muet depuis 40 minutes ouvre un incident de silence *(à confirmer)*.

---

## 5. Exigences fonctionnelles

| ID | Fonction | Priorité | Résumé |
|---|---|:---:|---|
| F1 | Acquisition | Must | Mesure toutes les 20 min, authentifiée et idempotente. |
| F2 | Seuils | Must | Plage globale ou par réfrigérateur, datée et versionnée. |
| F3 | Incident | Must | Ouverture et clôture automatiques, sans doublon. |
| F4 | Escalade | Must | N1 à t=0, N2 à 1 h, N3 à 2 h, rappels toutes les 20 min. |
| F5 | Accusé | Must | Accusé et commentaire par notification, sans arrêter l'escalade. |
| F6 | Journal | Must | Historique complet et chronologie des incidents. |
| F7 | Dashboard | Must | Dernières mesures et courbe avec plage de dates. |
| F8 | Export CSV | Must | Mesures et incidents filtrés. |
| F9 | Comptes | Must | Création, modification, désactivation et rôles. |
| F10 | Audit | Must | Journal append-only des actions significatives. |
| F11 | Capteur muet | Should | Incident après 40 min sans mesure. |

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

- Modèle utilisateur et rôles `ADMIN`, `OPERATOR_1`, `OPERATOR_2`, `OPERATOR_3`.
- Réfrigérateurs, capteurs, credentials hachés et révocables.
- Seuils globaux et par réfrigérateur, datés et non chevauchants.
- Ingestion authentifiée et idempotente.
- Détection et résolution automatiques des incidents de température.
- Escalade N1/N2/N3 et rappels toutes les 20 minutes via Telegram.
- Accusés de réception, commentaires et chronologie.
- 45 tests automatisés passent.

**Reste à faire :**

- API de lecture pour le dashboard et l'historique.
- Interface web React avec filtre de dates.
- Exports CSV.
- Journal d'audit générique.
- Incident de capteur muet.
- Droits de gestion du N3.
- Adaptateur MQTT V1 (transport requis, non implémenté).
- Vérification PostgreSQL, déploiement et documentation finale.

---

## 8. Points à valider ensemble

1. **Canal de notification** — Telegram en V1, application mobile en V2 ?
2. **Capteur muet** — confirmer l'incident après 40 minutes sans mesure.
3. **Droits du N3** — seuils et équipements par défaut, sans gestion des comptes.
4. **Rôle administrateur** — lecture seule sur les incidents, gestion des comptes et assistance technique.
5. **Audit** — administrateur uniquement, ou lecture également pour le N3 ?
6. **Gestion des comptes** — administration Django en V1, interface dédiée ensuite.
7. **Volumes et conservation** — nombre de réfrigérateurs, capteurs, utilisateurs ; conservation indéfinie sans purge.
8. **Temps réel** — polling périodique suffisant pour la V1, sans WebSocket.
9. **Profil de sécurité MQTT** — broker privé et authentifié avec un compte capteur partagé en V1, puis credentials par capteur et ACL par topic en V2 : ce compromis convient-il ?

---

## 9. Prochaines étapes

1. Valider ce cahier des charges et les points ci-dessus.
2. Finaliser la conception (architecture, modèle de données, maquettes, API).
3. Compléter le backend : lecture, dashboard, CSV, audit, capteur muet, droits N3.
4. Développer l'interface web et intégrer le capteur réel.
5. Tester de bout en bout, déployer et préparer la démonstration.

---

## Validation

| Rôle | Nom | Date | Avis |
|---|---|---|---|
| Encadrant | À renseigner | | |
| Équipe projet | Cold Chain | 10 décembre 2026 | Proposition |
| Recette | À renseigner | | |

---

*Version courte destinée à la validation. Le détail complet — règles, modèle de données, API, critères de recette et annexes — se trouve dans `doc/cahier-des-charges-coldchain-v1.md`.*

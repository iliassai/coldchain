# Email à l'encadrant

> **Document historique** — ne reflète plus l'état actuel du projet (capteurs, credentials, F11/silence, PostgreSQL et écrans de gestion retirés). Voir [README.md](../README.md), [progress.md](progress.md) et [deploy/README.md](../deploy/README.md).

**Objet :** Proposition de cahier des charges — Cold Chain Monitoring

---

Bonjour Professeur,

Nous avons avancé sur le projet **Cold Chain Monitoring** à partir du cahier des charges que vous nous avez fourni et des TP DHT11 (HTTP et MQTT).

Vous trouverez ci-joint une **version courte (quelques pages)** de notre proposition. Elle présente notre vision du système, les rôles, les règles d'escalade et les points qui restent à confirmer. La version complète et détaillée est disponible si vous le souhaitez.

Nous avons déjà un prototype backend qui couvre le cœur métier : ingestion des mesures, détection des incidents, escalade N1/N2/N3, accusés de réception et commentaires. L'adaptateur MQTT, le dashboard, les exports CSV, l'audit et la détection de capteur muet sont planifiés.

Nous aimerions vous présenter et valider les arbitrages retenus pour la V1 :

- Telegram comme canal de notification en V1, l'application mobile étant reportée en V2 ;
- la règle du capteur muet après 40 minutes sans mesure, résolu à la prochaine mesure valide ;
- l'opérateur N3 (OP3) qui reçoit toutes les permissions métier — historiques, exports, seuils, équipements — sans gestion des comptes ;
- l'administrateur (Django admin) qui conserve les comptes, rôles et l'assistance technique, en lecture seule sur les incidents ;
- le transport MQTT comme ingestion V1 : topic portant l'UUID du capteur, broker privé et authentifié, compte partagé accepté (la sécurité par capteur est volontairement faible en V1) ;
- l'accès au journal d'audit et le choix de l'hébergement hors PythonAnywhere, encore à définir.

Seriez-vous disponible pour un échange rapide cette semaine ou la semaine prochaine ? Nous pouvons aussi répondre par écrit si vous préférez.

Nous restons bien sûr ouverts à toute correction ou précision.

Bien cordialement,

**[Prénom Nom]**
Équipe Cold Chain
[email] · [téléphone]

---

**Pièce jointe :** `cdc-coldchain-version-courte.pdf`

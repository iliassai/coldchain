# Email à l'encadrant

**Objet :** Proposition de cahier des charges — Cold Chain Monitoring

---

Bonjour Professeur,

Nous avons avancé sur le projet **Cold Chain Monitoring** à partir du cahier des charges que vous nous avez fourni et des TP DHT11 (HTTP et MQTT).

Vous trouverez ci-joint une **version courte (quelques pages)** de notre proposition. Elle présente notre vision du système, les rôles, les règles d'escalade et les points qui restent à confirmer. La version complète et détaillée est disponible si vous le souhaitez.

Nous avons déjà un prototype backend qui couvre le cœur métier : ingestion des mesures, détection des incidents, escalade N1/N2/N3, accusés de réception et commentaires. L'adaptateur MQTT, le dashboard, les exports CSV, l'audit et la détection de capteur muet sont planifiés.

Nous aimerions avoir votre avis sur quelques points en particulier :

- Telegram comme canal de notification en V1, avec l'application mobile en V2 ;
- la règle du capteur muet après 40 minutes sans mesure ;
- les droits du N3 sur les seuils et les équipements, avec un administrateur en lecture seule sur les incidents ;
- l'accès au journal d'audit ;
- le transport MQTT comme mode d'ingestion V1 du capteur : topic portant l'UUID du capteur, broker privé et authentifié, compte capteur partagé accepté en V1 puis credentials par capteur en V2.

Seriez-vous disponible pour un échange rapide cette semaine ou la semaine prochaine ? Nous pouvons aussi répondre par écrit si vous préférez.

Nous restons bien sûr ouverts à toute correction ou précision.

Bien cordialement,

**[Prénom Nom]**
Équipe Cold Chain
[email] · [téléphone]

---

**Pièce jointe :** `cdc-coldchain-version-courte.pdf`

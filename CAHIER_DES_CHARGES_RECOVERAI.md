# CAHIER DES CHARGES TECHNIQUE ET FONCTIONNEL
# Projet RecoverAI

**Version :** 1.0  
**Date :** Novembre 2026  
**Type :** Projet de fin d'études — Cycle ingénieur  
**Durée de réalisation :** 2 mois  
**Équipe :** 2 étudiants ingénieurs  
**Langue du projet et de la documentation :** Français  
**Nom du projet :** RecoverAI

---

# 1. Présentation générale

## 1.1 Contexte

Dans les environnements informatiques modernes, les applications sont fréquemment déployées dans des conteneurs Docker. Leur fonctionnement nécessite une surveillance continue afin de détecter les pannes, les anomalies de consommation des ressources, les problèmes de disponibilité et les défaillances des dépendances.

La résolution de ces incidents nécessite souvent une intervention manuelle de la part des administrateurs système et des équipes DevOps.

RecoverAI vise à proposer une plateforme intelligente de supervision et de gestion des incidents capable de détecter les anomalies, analyser les causes probables, recommander des actions correctives et exécuter certaines remédiations de manière contrôlée.

## 1.2 Objectif principal

Développer une plateforme centralisée permettant de :

- Découvrir automatiquement les applications Docker.
- Surveiller leur état et leurs performances.
- Détecter les incidents et les anomalies.
- Corréler les alertes liées à un même problème.
- Identifier les causes probables des incidents.
- Recommander des actions correctives explicables.
- Exécuter des remédiations selon des politiques de sécurité.
- Vérifier le rétablissement des services.
- Conserver un historique exploitable des incidents.
- Mesurer l'efficacité des mécanismes de détection et de remédiation.

RecoverAI doit être une plateforme démontrable localement, entièrement conteneurisée et indépendante de services cloud payants ou d'API d'intelligence artificielle externes.

## 1.3 Positionnement

RecoverAI est une plateforme de type :

**Intelligent Docker Monitoring + Incident Management + Explainable Diagnosis + Controlled Self-Healing.**

L'intelligence repose principalement sur des règles, des analyses statistiques et l'exploitation des historiques. Le système ne doit jamais prétendre qu'une cause est certaine lorsqu'il ne dispose que d'indices.

---

# 2. Périmètre et contraintes

## 2.1 Contraintes principales

- Durée maximale : 2 mois.
- Équipe : 2 développeurs.
- Exécution locale avec Docker Compose.
- Aucun service cloud payant obligatoire.
- Aucune API IA payante.
- Architecture compréhensible et maintenable.
- Utilisation d'Antigravity comme agent de développement.
- Économie de tokens : prompts ciblés, documentation centralisée, pas de répétition inutile.
- Livraison d'une application réellement fonctionnelle.

## 2.2 Périmètre technique

La première version prend en charge :

- Une seule machine hôte.
- Plusieurs applications Docker Compose.
- Plusieurs conteneurs par application.
- Des environnements logiques : Development, Testing et Production.
- Des politiques de surveillance et de remédiation distinctes.

Kubernetes, les infrastructures multi-hôtes et les architectures distribuées ne font pas partie du périmètre obligatoire.

## 2.3 Niveaux de priorité

### P0 — Fonctionnalités obligatoires

Ces fonctionnalités doivent être développées et testées :

1. Authentification et autorisation.
2. Gestion des applications et conteneurs Docker.
3. Découverte des applications.
4. Collecte et monitoring.
5. Détection des incidents.
6. Corrélation des alertes.
7. Diagnostic explicable.
8. Recommandations correctives.
9. Gestion des approbations.
10. Exécution contrôlée des remédiations.
11. Vérification du rétablissement.
12. Gestion du cycle de vie des incidents.
13. Historique et audit.
14. Dashboard opérationnel.

### P1 — Fonctionnalités importantes

À développer après validation du P0 :

- Notifications.
- Analytics et indicateurs de performance.
- Gestion des environnements.
- Scénarios de Chaos Engineering.
- Export de rapports CSV/PDF.
- Recherche d'incidents similaires.

### P2 — Extensions facultatives

À réaliser uniquement si le temps le permet :

- Ollama et modèle local.
- Analyse prédictive avancée.
- Apprentissage automatique plus poussé.
- Backup Manager avancé.
- Mécanismes complexes de rollback.
- Intégrations externes supplémentaires.

Aucune fonctionnalité P2 ne doit retarder la livraison du P0.

---

# 3. Architecture technique

## 3.1 Stack technologique retenue

### Frontend

- React.
- TypeScript.
- Vite.
- Interface responsive.
- Communication REST et WebSocket.

### Backend

- Python 3.12.
- FastAPI.
- Pydantic.
- Pydantic Settings.
- SQLAlchemy 2.0.
- Alembic.
- JWT.
- Argon2.

### Base de données

- PostgreSQL.
- JSONB uniquement pour certaines données techniques variables.

### Traitement asynchrone

- Redis.
- Celery.
- Celery Beat.

### Monitoring

- Docker Engine API.
- Docker SDK for Python.
- Prometheus.
- Exporters adaptés.
- Vérifications HTTP.
- Health checks Docker.

### Infrastructure

- Docker Compose.
- Dockerfiles séparés.
- Volumes persistants.
- Fichiers `.env`.
- Git et GitHub.

### Qualité et tests

- Pytest.
- HTTPX.
- Tests unitaires.
- Tests d'intégration.
- Tests API.
- GitHub Actions.

## 3.2 Architecture générale

RecoverAI doit suivre une architecture de monolithe modulaire.

Il ne faut pas créer de microservices.

Le backend est une seule application FastAPI organisée par domaines fonctionnels.

Les workers Celery sont des processus séparés qui utilisent le même code métier et la même base de données.

Redis sert de broker pour les tâches asynchrones.

PostgreSQL conserve les données métier.

Prometheus conserve les séries temporelles de monitoring.

## 3.3 Organisation indicative du backend

backend/

- app/
  - main.py
  - core/
    - config.py
    - security.py
    - permissions.py
    - exceptions.py
    - logging.py
  - api/
    - v1/
      - router.py
  - modules/
    - auth/
    - users/
    - environments/
    - infrastructure/
    - discovery/
    - monitoring/
    - alerts/
    - incidents/
    - diagnosis/
    - recommendations/
    - approvals/
    - remediation/
    - recovery/
    - knowledge/
    - notifications/
    - analytics/
    - chaos/
    - audit/
  - integrations/
    - docker/
    - prometheus/
    - redis/
  - workers/
    - celery_app.py
    - tasks/
  - database/
    - models/
    - repositories/
    - migrations/
  - websocket/
  - utils/
- tests/
- alembic/
- pyproject.toml
- Dockerfile

Chaque module doit rester simple et ne contenir que les couches nécessaires :

- routers : endpoints HTTP.
- schemas : validation des entrées et sorties.
- services : logique métier.
- repositories : accès aux données.
- models : modèles SQLAlchemy.

Les intégrations externes doivent être isolées de la logique métier.

Cette structure est indicative : adapter les fichiers existants avant toute modification.

---

# 4. Utilisateurs et sécurité

## 4.1 Rôles

RecoverAI possède deux rôles.

### Administrateur (Admin)

L'administrateur peut :

- Gérer les utilisateurs.
- Gérer les environnements.
- Valider les nouvelles applications découvertes.
- Autoriser les conteneurs à être surveillés.
- Autoriser les conteneurs à recevoir des remédiations.
- Configurer les règles et les seuils.
- Définir les politiques de remédiation.
- Approuver ou refuser les remédiations sensibles.
- Consulter les audits.
- Gérer les notifications.
- Consulter les rapports et les statistiques.

### Opérateur (Operator)

L'opérateur peut :

- Consulter les applications et conteneurs autorisés.
- Consulter les métriques.
- Consulter les alertes.
- Gérer les incidents selon les permissions accordées.
- Consulter les diagnostics.
- Consulter les recommandations.
- Demander une remédiation.
- Suivre son exécution.
- Consulter l'historique.

L'opérateur ne peut pas approuver les remédiations sensibles ni modifier les politiques de sécurité.

## 4.2 Authentification

- Connexion avec email et mot de passe.
- Mots de passe hachés avec Argon2.
- JWT avec expiration.
- Protection des endpoints.
- Gestion des permissions côté backend.
- Validation des données entrantes.
- Limitation des tentatives de connexion.
- Secrets dans les variables d'environnement.

## 4.3 Sécurité Docker

La sécurité Docker est une exigence critique.

RecoverAI ne doit jamais accepter une commande shell arbitraire fournie par un utilisateur.

Les remédiations doivent être prédéfinies et autorisées par une liste blanche.

Le système doit distinguer :

1. Conteneurs découverts.
2. Conteneurs validés pour le monitoring.
3. Conteneurs autorisés pour les remédiations.

Les opérations sensibles doivent vérifier les autorisations, la cible, les préconditions et les politiques avant toute exécution.

Le périmètre de remédiation doit être limité aux conteneurs explicitement autorisés dans le laboratoire RecoverAI.

Aucune opération ne doit cibler l'hôte Windows ou Linux, les services système ou des conteneurs non autorisés.

---

# 5. Modules fonctionnels

# 5.1 Authentification et gestion des utilisateurs

Fonctionnalités :

- Connexion.
- Déconnexion côté client.
- Gestion des tokens.
- Gestion des utilisateurs.
- Attribution des rôles.
- Modification du profil.
- Protection des routes.
- Gestion des permissions.

# 5.2 Gestion des environnements

Créer et gérer trois environnements logiques :

- Development.
- Testing.
- Production.

Chaque environnement possède :

- Un nom.
- Une description.
- Des applications associées.
- Des seuils de monitoring.
- Des politiques de remédiation.
- Un historique des incidents.
- Des paramètres spécifiques.

Production doit appliquer des politiques plus strictes et exiger une approbation pour les remédiations sensibles.

# 5.3 Découverte automatique Docker

RecoverAI doit communiquer avec Docker Engine via son API.

Informations à collecter :

- Identifiant du conteneur.
- Nom.
- Image.
- État.
- Statut de santé.
- Ports.
- Labels.
- Date de création.
- Nombre de redémarrages.
- Ressources consommées.
- Application Compose associée.

Les labels Docker Compose doivent être utilisés pour regrouper les conteneurs appartenant à une même application.

Workflow :

1. Découvrir les conteneurs.
2. Récupérer leurs métadonnées.
3. Identifier les applications.
4. Comparer avec les données existantes.
5. Enregistrer les nouvelles découvertes.
6. Les placer en attente de validation.
7. Permettre à l'Admin de valider les applications.
8. Activer le monitoring après validation.
9. Autoriser séparément les remédiations.

La découverte ne doit jamais donner automatiquement le droit d'exécuter des actions correctives.

# 5.4 Monitoring et observabilité

RecoverAI utilise une approche hybride.

### Docker API

Collecter :

- État des conteneurs.
- Redémarrages.
- Événements Docker.
- CPU.
- RAM.
- Réseau.
- Logs disponibles.

### Prometheus

Collecter les métriques temporelles.

Utiliser des exporters adaptés lorsque cela est possible.

### Health checks

Effectuer des vérifications HTTP sur les applications configurées.

Mesurer :

- Disponibilité.
- Temps de réponse.
- Codes HTTP.
- Erreurs de connexion.

### Dépendances

Surveiller la connectivité avec les services PostgreSQL et Redis lorsque ces services sont présents et configurés.

### Fréquence

La fréquence par défaut est de 15 secondes.

Elle doit être configurable avec des limites minimales et maximales afin de ne pas surcharger la machine.

Le système doit gérer les données manquantes et les erreurs de collecte.

# 5.5 Détection intelligente des incidents

Deux approches complémentaires :

### Détection par règles

Exemples :

- CPU supérieur au seuil autorisé.
- RAM supérieure au seuil autorisé.
- Conteneur arrêté.
- Nombre de redémarrages anormal.
- HTTP 5xx.
- Endpoint inaccessible.
- Latence excessive.
- Échec de connexion à une dépendance.

Les seuils doivent être configurables.

### Détection statistique

Analyser les tendances pour identifier les comportements inhabituels.

Utiliser :

- Moyenne.
- Écart-type.
- Fenêtre glissante.
- Comparaison avec une baseline historique.

La baseline possède trois états :

- Collecting.
- Learning.
- Ready.

Utiliser une fenêtre récente de 30 à 60 minutes et une référence historique de plusieurs jours lorsque les données disponibles le permettent.

Ne pas déclencher de fausses conclusions lorsque l'historique est insuffisant.

# 5.6 Corrélation des alertes

Plusieurs alertes peuvent être provoquées par une seule défaillance.

RecoverAI doit :

- Identifier les alertes proches dans le temps.
- Utiliser les dépendances entre applications.
- Regrouper les alertes liées.
- Créer un incident principal.
- Identifier les applications potentiellement impactées.
- Conserver chaque alerte et sa preuve.
- Éviter la création de doublons.

La corrélation est une hypothèse de regroupement et ne constitue pas une preuve de causalité.

# 5.7 Diagnostic et analyse des causes probables

Le moteur de diagnostic combine :

- Règles métier.
- Métriques.
- Logs.
- État des conteneurs.
- Dépendances.
- Historique des incidents.

Exemple :

Un conteneur API est inaccessible.

Les métriques montrent :

- RAM élevée.
- Plusieurs redémarrages.
- Erreurs HTTP 500.
- Logs indiquant un problème de connexion à PostgreSQL.

Le moteur peut proposer une cause probable liée à la base de données ou à une consommation excessive de ressources.

Chaque diagnostic doit afficher :

- Cause probable.
- Niveau de confiance indicatif.
- Preuves observées.
- Métriques associées.
- Logs pertinents.
- Causes alternatives.
- Horodatage.

Les scores ne doivent pas être présentés comme des probabilités scientifiques sans calibration.

Aucun appel à une API IA externe n'est obligatoire.

# 5.8 Moteur de recommandations

Le système doit proposer des actions prédéfinies compatibles avec le diagnostic.

Le classement doit tenir compte de :

- Compatibilité avec la cause probable.
- Niveau de risque.
- Impact sur les dépendances.
- Préconditions.
- Historique de réussite.
- Temps estimé de récupération.

Chaque recommandation doit expliquer pourquoi elle est proposée.

Les actions doivent provenir exclusivement d'un catalogue autorisé.

# 5.9 Gestion des approbations

Les politiques de remédiation doivent être hybrides.

### Faible risque

Exécution automatique uniquement si la politique de l'environnement l'autorise.

### Risque moyen

Approbation selon la politique configurée.

### Risque élevé ou critique

Approbation obligatoire par un Admin.

Workflow :

1. Le moteur propose une action.
2. Le système vérifie les préconditions.
3. Il détermine le niveau de risque.
4. Il applique la politique.
5. Il exécute automatiquement ou crée une demande d'approbation.
6. L'Admin accepte ou refuse.
7. Les préconditions sont vérifiées une nouvelle fois.
8. L'action peut être exécutée si toutes les conditions sont satisfaites.
9. Le résultat est enregistré dans l'audit.

L'approbation ne doit jamais permettre de contourner une précondition de sécurité.

# 5.10 Moteur de remédiation

Le moteur doit exécuter des actions autorisées.

Exemples de catalogue initial :

- Redémarrer un conteneur autorisé.
- Arrêter un conteneur autorisé.
- Relancer une vérification de santé.
- Vérifier la connectivité d'une dépendance.
- Exécuter une séquence simple d'actions prédéfinies.

Chaque action doit disposer de :

- Identifiant.
- Description.
- Niveau de risque.
- Préconditions.
- Paramètres validés.
- Timeout.
- Nombre maximal de tentatives.
- Résultat.
- Logs.
- Horodatage.
- Utilisateur ou politique à l'origine de l'action.

Les séquences doivent s'exécuter étape par étape.

En cas d'échec, le moteur doit interrompre la séquence et enregistrer l'étape responsable.

Pas de moteur d'orchestration parallèle complexe dans la première version.

# 5.11 Vérification du rétablissement

Une action exécutée ne signifie pas nécessairement que l'application est rétablie.

RecoverAI doit vérifier plusieurs critères :

- État du conteneur.
- Health check Docker.
- Disponibilité HTTP.
- Connectivité des dépendances.
- Évolution des métriques.
- Présence de nouvelles erreurs critiques.

Statuts à distinguer :

- ACTION_REQUESTED.
- ACTION_APPROVED.
- ACTION_EXECUTED.
- TECHNICAL_SUCCESS.
- SERVICE_RECOVERED.
- RECOVERY_FAILED.

L'interface doit afficher clairement le résultat de chaque étape.

# 5.12 Gestion du cycle de vie des incidents

Un incident doit posséder :

- Identifiant.
- Titre.
- Description.
- Gravité.
- Priorité.
- Application concernée.
- Environnement.
- Alertes associées.
- Diagnostic.
- Causes probables.
- Responsable.
- Commentaires.
- Timeline.
- Remédiations associées.
- Statut.
- Dates de création et de résolution.

États possibles :

- Detected.
- Qualified.
- Investigating.
- Awaiting Approval.
- Remediating.
- Verifying Recovery.
- Resolved.
- Closed.
- Reopened.

Fonctionnalités :

- Attribution à un utilisateur.
- Ajout de commentaires.
- Consultation des preuves.
- Historique des changements.
- Résolution.
- Fermeture.
- Réouverture.
- Escalade des incidents critiques.

# 5.13 Base de connaissances

Enregistrer les incidents résolus et leurs informations.

Données :

- Symptômes.
- Diagnostic.
- Cause confirmée ou suspectée.
- Actions appliquées.
- Résultat.
- Temps de récupération.
- Efficacité de la remédiation.

Fonctionnalités :

- Recherche d'incidents similaires.
- Consultation des solutions précédentes.
- Comparaison des résultats.
- Influence de l'historique sur le classement des recommandations.
- Validation ou correction des connaissances par l'Admin.

Il ne faut pas prétendre à un apprentissage automatique autonome si aucun mécanisme réel n'est développé.

# 5.14 Notifications

Notifications internes obligatoires.

Notifications facultatives par email et webhook si le temps le permet.

Événements :

- Nouvel incident.
- Incident critique.
- Demande d'approbation.
- Approbation refusée.
- Remédiation démarrée.
- Remédiation échouée.
- Service rétabli.

Les notifications doivent être exécutées en arrière-plan et leur statut doit être conservé.

# 5.15 Analytics et indicateurs

Le système doit présenter :

- Nombre d'incidents.
- Incidents par gravité.
- Incidents par environnement.
- Incidents par application.
- MTTD.
- MTTR.
- MTBF lorsque les données le permettent.
- Taux de réussite des remédiations.
- Taux de faux positifs.
- Temps moyen de diagnostic.
- Résultats des scénarios de test.

Les calculs doivent être documentés.

Ne pas inclure les incidents non résolus dans le calcul du MTTR.

Les données utilisées doivent être traçables.

# 5.16 Chaos Engineering Lab

Créer une bibliothèque de scénarios contrôlés.

Exemples :

- Arrêt d'un conteneur de laboratoire.
- Redémarrages répétés.
- Indisponibilité HTTP.
- Surcharge de ressources dans des limites prédéfinies.

Chaque scénario doit préciser :

- Cible.
- Durée.
- Intensité si applicable.
- Préconditions.
- Procédure d'arrêt.
- Résultats observés.

Le système doit mesurer :

- Temps de détection.
- Temps de diagnostic.
- Temps de récupération.
- Réussite ou échec de la remédiation.

Règle absolue : les scénarios de chaos doivent uniquement cibler des conteneurs de laboratoire explicitement autorisés.

# 5.17 Backup Manager

Fonctionnalité secondaire.

Prévoir :

- Sauvegarde manuelle ou planifiée.
- Historique.
- Rétention configurable.
- Vérification d'intégrité.
- Restauration contrôlée.

Pour PostgreSQL, utiliser `pg_dump` et tester les restaurations dans une base isolée.

Ne jamais écraser une base existante sans confirmation explicite et vérifications préalables.

---

# 6. Modèle de données initial

Le modèle exact doit être conçu et validé avant la création des migrations.

Entités principales proposées :

1. User
2. Role
3. Environment
4. Application
5. Container
6. MonitoringTarget
7. MetricSnapshot
8. AlertRule
9. Alert
10. Incident
11. IncidentComment
12. IncidentEvent
13. Diagnosis
14. DiagnosisEvidence
15. RemediationAction
16. RemediationPolicy
17. RemediationExecution
18. RemediationStep
19. Approval
20. RecoveryVerification
21. KnowledgeEntry
22. Notification
23. AuditLog
24. ChaosScenario
25. ChaosExecution
26. BackupRecord

Relations principales :

- Un environnement contient plusieurs applications.
- Une application possède plusieurs conteneurs.
- Un conteneur peut être associé à plusieurs mesures.
- Une règle peut générer plusieurs alertes.
- Plusieurs alertes peuvent être liées à un incident.
- Un incident peut avoir plusieurs diagnostics.
- Un incident peut recevoir plusieurs recommandations.
- Une exécution peut contenir plusieurs étapes.
- Une exécution peut nécessiter une approbation.
- Une exécution possède des résultats de vérification.
- Un incident résolu peut enrichir la base de connaissances.

Attention :

Les métriques à haute fréquence ne doivent pas toutes être enregistrées dans PostgreSQL si cela crée une charge excessive.

Prometheus doit être privilégié pour les séries temporelles. PostgreSQL doit conserver les données métier, les incidents, les décisions et les historiques utiles.

---

# 7. API REST et WebSocket

Toutes les routes REST métier doivent être regroupées sous `/api/v1`.

Groupes d'endpoints attendus :

### Authentification

- POST `/api/v1/auth/login`
- POST `/api/v1/auth/logout`
- GET `/api/v1/auth/me`

### Utilisateurs

- GET `/api/v1/users`
- POST `/api/v1/users`
- GET `/api/v1/users/{id}`
- PATCH `/api/v1/users/{id}`
- DELETE `/api/v1/users/{id}`

### Environnements

- GET `/api/v1/environments`
- POST `/api/v1/environments`
- GET `/api/v1/environments/{id}`
- PATCH `/api/v1/environments/{id}`

### Infrastructure et découverte

- GET `/api/v1/infrastructure/applications`
- GET `/api/v1/infrastructure/containers`
- POST `/api/v1/discovery/scan`
- GET `/api/v1/discovery/pending`
- POST `/api/v1/discovery/{id}/validate`

### Monitoring

- GET `/api/v1/monitoring/overview`
- GET `/api/v1/monitoring/metrics`
- GET `/api/v1/monitoring/containers/{id}`
- GET `/api/v1/monitoring/health`

### Alertes et incidents

- GET `/api/v1/alerts`
- GET `/api/v1/incidents`
- POST `/api/v1/incidents`
- GET `/api/v1/incidents/{id}`
- PATCH `/api/v1/incidents/{id}`
- POST `/api/v1/incidents/{id}/comments`
- POST `/api/v1/incidents/{id}/resolve`
- POST `/api/v1/incidents/{id}/reopen`

### Diagnostic et recommandations

- POST `/api/v1/incidents/{id}/diagnose`
- GET `/api/v1/incidents/{id}/diagnosis`
- GET `/api/v1/incidents/{id}/recommendations`

### Approbations et remédiations

- GET `/api/v1/approvals`
- POST `/api/v1/approvals/{id}/approve`
- POST `/api/v1/approvals/{id}/reject`
- POST `/api/v1/remediations`
- GET `/api/v1/remediations/{id}`
- GET `/api/v1/remediations/{id}/verification`

### Analytics

- GET `/api/v1/analytics/overview`
- GET `/api/v1/analytics/incidents`
- GET `/api/v1/analytics/remediations`

### Audit

- GET `/api/v1/audit-logs`

Cette liste constitue une base de conception, pas une obligation de créer tous les endpoints immédiatement. Les endpoints doivent correspondre aux fonctionnalités réellement implémentées.

## WebSocket

Endpoint indicatif :

`/ws/events`

Événements :

- incident.created
- incident.updated
- diagnosis.completed
- approval.requested
- remediation.started
- remediation.completed
- remediation.failed
- service.recovered

Le WebSocket doit être authentifié et respecter les permissions.

Prévoir la reconnexion et la resynchronisation des données après une déconnexion.

---

# 8. Traitement asynchrone

Celery doit prendre en charge les opérations longues ou périodiques.

Tâches possibles :

- Découverte Docker.
- Collecte de métriques.
- Détection des anomalies.
- Corrélation des alertes.
- Diagnostic.
- Exécution des remédiations.
- Vérification du rétablissement.
- Envoi des notifications.
- Sauvegardes planifiées.

Celery Beat planifie les tâches périodiques.

Redis sert de broker.

Chaque tâche sensible doit disposer de :

- Timeout.
- Nombre limité de retries.
- Gestion des erreurs.
- Identifiant de suivi.
- Idempotence lorsque nécessaire.

Ne pas effectuer de traitement lourd directement dans les endpoints HTTP.

---

# 9. Exigences non fonctionnelles

## Performance

- Interface fluide sur une machine locale.
- Collecte configurable.
- Pagination pour les grandes listes.
- Requêtes SQL optimisées.
- Tâches lourdes asynchrones.

## Fiabilité

- Gestion des erreurs.
- Timeouts.
- Retries limités.
- Historique des opérations.
- Migrations contrôlées.
- Données persistantes.

## Sécurité

- Authentification obligatoire.
- RBAC.
- Validation des entrées.
- Protection des opérations Docker.
- Audit des actions sensibles.
- Aucun secret dans Git.

## Maintenabilité

- Code modulaire.
- Nommage cohérent.
- Fonctions courtes et lisibles.
- Documentation technique.
- Tests automatisés.
- Pas de duplication inutile.

## Démonstration

L'application doit pouvoir être lancée localement avec Docker Compose et présenter un scénario complet de panne, détection, diagnostic, décision, remédiation et vérification.

---

# 10. Scénario principal de démonstration

Le scénario suivant est essentiel pour la soutenance.

1. L'Admin se connecte à RecoverAI.
2. Il consulte les applications Docker découvertes.
3. Il valide une application de laboratoire.
4. RecoverAI commence à collecter les métriques.
5. Un conteneur autorisé rencontre une panne simulée.
6. RecoverAI détecte l'anomalie.
7. Le moteur crée une alerte.
8. Le moteur corrèle les alertes liées.
9. Un incident est créé.
10. Le moteur analyse les métriques, les logs et les dépendances.
11. Il présente une cause probable et ses preuves.
12. Il propose plusieurs actions correctives autorisées.
13. L'action adaptée est sélectionnée.
14. Selon le risque, elle est exécutée automatiquement ou soumise à approbation.
15. L'Admin approuve si nécessaire.
16. RecoverAI revérifie les préconditions.
17. Le moteur exécute la remédiation.
18. RecoverAI vérifie le rétablissement du conteneur et du service.
19. L'incident passe à Resolved si les critères sont satisfaits.
20. Le résultat est enregistré dans l'historique et l'audit.

Ce scénario doit fonctionner sans dépendance à un service cloud ou à une API IA externe.

---

# 11. Planning de réalisation

## Semaine 1 — Fondations

- Audit du dépôt existant.
- Architecture backend.
- Configuration.
- PostgreSQL.
- SQLAlchemy.
- Alembic.
- Authentification.
- Docker Compose.
- Tests initiaux.

## Semaine 2 — Infrastructure

- Intégration Docker.
- Découverte.
- Gestion des applications.
- Gestion des conteneurs.
- Validation Admin.
- Environnements.

## Semaine 3 — Monitoring

- Intégration Prometheus.
- Collecte des métriques.
- Health checks.
- Règles de détection.
- Anomalies statistiques.

## Semaine 4 — Intelligence opérationnelle

- Alertes.
- Corrélation.
- Gestion des incidents.
- Diagnostic.
- Preuves.
- Recommandations.

## Semaine 5 — Remédiation

- Catalogue d'actions.
- Politiques de risque.
- Approbations.
- Exécution contrôlée.
- Vérification du rétablissement.
- Audit.

## Semaine 6 — Frontend et communication

- Dashboard.
- Gestion des incidents.
- Gestion des approbations.
- WebSocket.
- Notifications internes.

## Semaine 7 — Fonctionnalités avancées

- Analytics.
- Base de connaissances.
- Chaos Engineering.
- Tests d'intégration.
- Sécurité.

## Semaine 8 — Stabilisation

- Corrections.
- Tests complets.
- Démonstration.
- Documentation.
- Préparation du rapport et de la soutenance.

Le planning est une cible. En cas de retard, protéger le scénario principal et les fonctionnalités P0.

---

# 12. Stratégie de développement avec Antigravity

Antigravity doit travailler progressivement.

## Règles impératives

1. Lire ce cahier des charges avant toute modification.
2. Examiner l'état réel du dépôt avant d'agir.
3. Ne jamais supposer qu'un fichier ou une fonctionnalité n'existe pas.
4. Ne jamais remplacer inutilement l'architecture déjà validée.
5. Ne pas réécrire les fichiers complets lorsqu'une petite modification suffit.
6. Ne pas ajouter de dépendance sans justification.
7. Ne pas ajouter de fonctionnalités non demandées.
8. Ne pas créer de microservices.
9. Ne pas utiliser d'API IA payante.
10. Ne jamais exposer les secrets.
11. Ne jamais exécuter de commandes Docker arbitraires.
12. Ne jamais cibler des conteneurs non autorisés.
13. Ne pas supprimer les volumes ou données existantes.
14. Ne pas effectuer de migrations destructives sans validation.
15. Ne pas pousser directement sur `main`.
16. Ne jamais effectuer de force-push.
17. Ne pas déclarer une fonctionnalité terminée sans preuve de test.

## Organisation des lots

Chaque lot doit être autonome et limité.

Pour chaque lot, Antigravity doit :

1. Lire les fichiers concernés.
2. Expliquer brièvement les modifications prévues.
3. Implémenter uniquement le périmètre demandé.
4. Ajouter les tests nécessaires.
5. Exécuter les tests.
6. Vérifier le fonctionnement avec Docker lorsque pertinent.
7. Mettre à jour la documentation.
8. Fournir un compte rendu.

Le compte rendu doit indiquer :

- Fichiers créés.
- Fichiers modifiés.
- Fonctionnalités réalisées.
- Tests exécutés.
- Résultats obtenus.
- Problèmes restants.
- Prochaine étape recommandée.

Les lots ne doivent pas être trop volumineux. Une validation humaine est obligatoire entre les lots importants.

## Git

Organisation recommandée :

- `main` : version stable.
- `develop` : intégration.
- `feature/*` : nouvelles fonctionnalités.
- `fix/*` : corrections.

Les modifications doivent passer par des branches et des Pull Requests.

---

# 13. Critères d'acceptation du projet

RecoverAI pourra être considéré comme livré lorsque les critères suivants seront satisfaits :

- L'application démarre avec Docker Compose.
- Le frontend communique correctement avec FastAPI.
- L'authentification fonctionne.
- Les rôles sont réellement appliqués.
- La découverte Docker fonctionne.
- L'Admin peut valider les applications.
- Les métriques sont collectées.
- Les anomalies peuvent être détectées.
- Les alertes peuvent être corrélées.
- Un incident possède un diagnostic explicable.
- Des recommandations sont générées à partir d'un catalogue autorisé.
- Les actions sensibles nécessitent une approbation.
- Les préconditions sont contrôlées avant exécution.
- Les remédiations sont auditées.
- Le rétablissement est vérifié indépendamment de l'exécution.
- Les incidents et leurs historiques sont consultables.
- Les tests critiques passent.
- Le scénario principal de démonstration fonctionne.

Une fonctionnalité partiellement développée ne doit pas être présentée comme entièrement opérationnelle.

---

# 14. Instruction finale destinée à Antigravity

Tu es l'agent de développement principal du projet RecoverAI.

Tu dois respecter ce cahier des charges comme référence fonctionnelle et technique.

**IMPORTANT : ne commence pas à développer l'ensemble du projet immédiatement.**

Commence par :

1. Examiner le dépôt et son état Git.
2. Examiner les dossiers frontend, backend et infrastructure.
3. Lire les fichiers Docker Compose, Dockerfiles, `.env.example`, README et dépendances.
4. Vérifier les fonctionnalités déjà présentes.
5. Identifier les écarts entre l'existant et ce cahier des charges.
6. Identifier les problèmes techniques ou les risques.
7. Proposer un plan de développement découpé en petits lots adaptés aux deux mois.

Pour cette première intervention, ne réalise aucune réécriture massive et ne supprime aucune donnée.

Présente un rapport d'audit contenant :

- État actuel du projet.
- Architecture existante.
- Fonctionnalités déjà opérationnelles.
- Fonctionnalités absentes.
- Problèmes identifiés.
- Écarts par rapport au cahier des charges.
- Plan de développement priorisé.

Attends la validation avant de commencer le lot suivant.

**Objectif final : livrer un RecoverAI fonctionnel, sécurisé, démontrable et techniquement défendable devant un jury d'ingénieurs, dans un délai maximal de deux mois.**


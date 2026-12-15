# État d'avancement — RecoverAI

_Dernière mise à jour : 15 décembre 2026 — branche `feature/lot-4.1-chaos-lab`. Référence : cahier des charges v2.1 (PFA)._

Les lots **1.1 à 1.4, 2.1, 2.2, 3.1 (application de laboratoire `recoverai-lab`, PR #8) et 3.2 (collecte des métriques avec Celery, PR #9)** sont fusionnés dans `develop`. Le **lot 3.2** ajoute un worker et un ordonnanceur Celery Beat (broker Redis) dans `docker-compose.yml`, qui partagent la configuration de l'API. Celery Beat lance la collecte toutes les 15 s (réglable de 5 à 60 s), la découverte toutes les 5 min et la purge de rétention toutes les 24 h. Seuls les conteneurs surveillés d'applications validées sont collectés. Pour chacun, la collecte lit via l'API Docker, toujours en lecture seule : l'état, la santé, les redémarrages, le code de sortie, `OOMKilled`, le CPU %, la mémoire (en % de la limite) et les compteurs de motifs `ERROR`, `Exception`, `connection refused` et `timeout` dans les logs depuis la collecte précédente. Si le conteneur porte le label `recoverai.healthcheck.url` (posé sur `lab-api`), elle fait aussi un health check HTTP : succès, code, latence et dépendances déclarées, par exemple `lab-db: down`. Une source en échec est enregistrée explicitement (statut `partial` ou `error`, avec le message) et la valeur manquante reste NULL, jamais 0. Les tables `metric_samples` et `health_check_results` (migration `d4e6a8b02c35`) sont indexées sur (conteneur, instant) et purgées après 7 jours. L'API expose `GET /api/v1/monitoring/overview` et `GET /api/v1/monitoring/containers/{id}/metrics` pour l'Admin et l'Operator. Les 105 tests backend passent, et la collecte a été vérifiée sur le lab réel avec le worker et Beat dans Docker. Le **lot 4.1 (Chaos Lab)** ajoute un catalogue fermé de 5 scénarios, un par classe de cause :
- `api_crash` (CONTAINER_CRASH) ;
- `api_memory_leak` (MEMORY_EXHAUSTION) ;
- `api_cpu_burn` (CPU_SATURATION) ;
- `db_down` (DEPENDENCY_DB_DOWN) ;
- `api_errors_5xx` (APP_ERROR_5XX).

La durée et l'intensité de chaque panne sont tirées au hasard dans des bornes, avec une graine enregistrée. Les tables `chaos_scenarios` et `chaos_runs` (migration `e5f7b9c13d46`) conservent la vérité terrain : début, fin et rétablissement de chaque panne.

L'API expose :
- `GET /api/v1/chaos/scenarios` et `GET /api/v1/chaos/runs`, pour l'Admin et l'Operator ;
- `POST /api/v1/chaos/runs`, pour l'Admin seul.

Le lancement ne fait qu'enregistrer la panne. Un worker Celery dédié (`chaos-worker`, file `chaos`, une panne à la fois) l'exécute. C'est le seul service qui peut arrêter ou redémarrer un conteneur, et seulement les cibles du projet `recoverai-lab` (vérifié en base puis avant chaque action Docker). La procédure d'arrêt est garantie, même en cas d'erreur : fin des pannes HTTP, redémarrage des conteneurs du lab, puis attente du health check.

Les campagnes reproductibles se lancent avec `python -m app.modules.chaos.campaign`. L'export du jeu de données se fait avec `python -m app.modules.ml.dataset` et produit un CSV et ses métadonnées. Une ligne correspond à une fenêtre de 2 min : 24 caractéristiques, plus 4 z-scores robustes calculés sur les 30 min précédentes. L'étiquette vient uniquement des horaires des pannes. Chaque ligne a un groupe `run-<id>` pour le découpage 70/30 sans fuite.

Les 143 tests backend passent. Une panne et une campagne pilote ont été vérifiées sur le lab réel.

Attention : les métriques sont purgées après 7 jours. Il faut exporter le jeu de données avant.

Prochaine étape : **campagne complète** (15 pannes par classe et 6 h de normal, environ 10 h), puis le **lot 4.2** (règles, z-score, alertes et incidents).

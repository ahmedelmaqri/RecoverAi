# État d'avancement — RecoverAI

_Dernière mise à jour : 23 décembre 2026 — branche `feature/lot-7-frontend`. Référence : cahier des charges v2.1 (PFA)._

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

Le lancement ne fait qu'enregistrer la panne. Un worker Celery dédié (`chaos-worker`, file `chaos`, une panne à la fois) l'exécute. Il ne peut arrêter ou redémarrer que les cibles du projet `recoverai-lab` (vérifié en base puis avant chaque action Docker). La procédure d'arrêt est garantie, même en cas d'erreur : fin des pannes HTTP, redémarrage des conteneurs du lab, puis attente du health check.

Les campagnes reproductibles se lancent avec `python -m app.modules.chaos.campaign`. L'export du jeu de données se fait avec `python -m app.modules.ml.dataset` et produit un CSV et ses métadonnées. Une ligne correspond à une fenêtre de 2 min : 24 caractéristiques, plus 4 z-scores robustes calculés sur les 30 min précédentes. L'étiquette vient uniquement des horaires des pannes. Chaque ligne a un groupe `run-<id>` pour le découpage 70/30 sans fuite.

Les 143 tests backend passent. Une panne et une campagne pilote ont été vérifiées sur le lab réel.

Attention : les métriques sont purgées après 7 jours. Il faut exporter le jeu de données avant.

## Lot 4.2 — Détection, alertes et incidents

Juste après chaque collecte, des règles et un z-score robuste examinent la dernière mesure de chaque conteneur surveillé. Les alertes d'une même application espacées de moins de 2 min sont regroupées en un seul incident (migration `f6a8c0d24e57`). Les réglages k = 6 et m = 3 viennent du jeu de validation.

Vérifié en direct sur le lab :
- avec les valeurs de départ (k = 3, m = 2) : 53 pannes sur 53 ont déclenché une alerte, dont 51 avec un seul incident ; 24 incidents ont été ouverts hors panne ;
- avec k = 6, m = 3 : 3 pannes sur 3 (CPU, base arrêtée, erreurs 5xx), un incident chacune. Une fausse alerte de mémoire est apparue juste après le démarrage du lab.

## Lots 5.1 et 5.2 — Jeu de données, Random Forest et évaluation

Campagne du 15 au 22 décembre 2026 : 81 pannes (16 ou 17 par classe), 6,54 h de fonctionnement normal, 2 060 fenêtres. Les deux minimums du cahier sont atteints. Les fichiers restent locaux (`backend/data/`, non versionné).

Résultats sur le jeu de test figé (25 pannes, 2,92 h de normal), produits par `python -m app.modules.ml.evaluate` :

| Mesure | Référence B1 | RecoverAI | Hypothèse |
|---|---|---|---|
| Détection, F1 par panne | 0,684 (0 fausse alerte) | 0,893 (6 fausses alertes) | H1 **non atteinte** : plus de fausses alertes |
| Diagnostic, macro-F1 | 0,986 | 1,000 | H2 **atteinte** (≥ 0,75) |

Le score de diagnostic est à lire avec prudence : les cinq pannes sont très distinctes, sur une seule application et une seule machine.

## Lots 6.1 et 6.2 — Diagnostic en ligne, remédiation, vérification et audit

Le Random Forest est maintenant branché sur les incidents. 30 s après la première alerte, il donne une cause et ses preuves (migration `a7b9d1e35f68`). Si la cause reste incertaine après 2 min, l'incident est confié à un humain et rien n'est exécuté.

**Ce qui se passe ensuite**
1. RecoverAI choisit l'action la mieux adaptée dans un catalogue fermé : démarrer, redémarrer, arrêter, relancer le health check. Pour une base arrêtée, l'action vise la base, jamais l'API.
2. En développement et en test, une action à faible risque part seule. En production, ou si le risque est élevé, un Admin doit approuver. L'Operator peut demander, pas approuver.
3. Un worker dédié (`remediation-worker`) revérifie toutes les conditions dans Docker, puis agit. Une approbation ne contourne jamais une condition. RecoverAI ne peut pas agir sur ses propres conteneurs.
4. Pendant 60 s au plus, il contrôle l'état, la santé, l'accès HTTP, les dépendances, les métriques et les nouvelles erreurs. Trois contrôles réussis d'affilée donnent `SERVICE_RECOVERED` ; sinon, l'incident revient à un humain.

Le journal d'audit (`GET /audit-logs`, Admin seulement) est en ajout seul : PostgreSQL refuse toute modification ou suppression.

**Mesures du 23 décembre 2026 sur le lab** (campagne `mttr_lot6_b`, graine 67, environnement de test, remédiation automatique). Le MTTR va du début de la panne à `SERVICE_RECOVERED`.

| Panne | Injectées | Cause juste | Rétablies | MTTR moyen (s) |
|---|---|---|---|---|
| CONTAINER_CRASH | 2 | 2 | 2 | 60,6 |
| MEMORY_EXHAUSTION | 2 | 2 | 2 | 94,2 |
| CPU_SATURATION | 2 | 2 | 2 | 99,8 |
| DEPENDENCY_DB_DOWN | 2 | 2 | 2 | 68,2 |
| APP_ERROR_5XX | 2 | 2 | 2 | 107,5 |
| **Total** | **10** | **10** | **10** | **86,1** (58,5 à 114,4) |

À lire avec prudence : deux pannes par classe seulement, sur la même application que l'entraînement. Une première campagne a été interrompue : elle a révélé que le redémarrage échouait (paramètre en double). Le bug est corrigé et testé, et les chiffres viennent d'une campagne entièrement relancée.

Le scénario en production a aussi été vérifié : base arrêtée, approbation refusée à l'Operator (403), accordée par l'Admin, service rétabli 68 s après la panne.

**H3, mesurée le 26 décembre 2026** : les 10 mêmes pannes (graine 67) ont été rejouées sur un lab séparé, avec `restart: always` seul (B0), 5 minutes d'observation au plus.

| Panne | RecoverAI | MTTR (s) | Docker seul | MTTR (s) |
|---|---|---|---|---|
| CONTAINER_CRASH | 2 sur 2 | 60,6 | 2 sur 2 | 12,9 |
| MEMORY_EXHAUSTION | 2 sur 2 | 94,2 | 2 sur 2 | 104,2 |
| CPU_SATURATION | 2 sur 2 | 99,8 | 0 sur 2 | — |
| DEPENDENCY_DB_DOWN | 2 sur 2 | 68,2 | **0 sur 2** | — |
| APP_ERROR_5XX | 2 sur 2 | 107,5 | 0 sur 2 | — |
| **Total** | **10 sur 10** | 86,1 | **4 sur 10** | 58,5 |

**H3 est atteinte** selon le critère du cahier (base arrêtée). À dire aussi : Docker est plus rapide sur un simple plantage, et il relance une base qui plante d'elle-même (2 sur 2, 15,2 s, hors total). Les deux MTTR totaux ne portent pas sur les mêmes pannes. Deux pannes par classe seulement. Commandes : en tête de `backend/app/modules/chaos/baseline_b0.py`.

**Mise en route** : reconstruire les images (`docker compose up -d --build`, scikit-learn est requis) et placer le modèle dans `backend/data/models/random_forest.joblib`. Sans modèle, aucune action n'est proposée automatiquement. L'environnement d'une application ne peut pas encore être changé après sa validation.

## Lot 7.1 — Interface web

L'interface React est en place, en thème clair, sur `http://localhost:5173`. Elle n'utilise aucun service en ligne : la police est incluse et les graphiques sont dessinés en SVG.

| Page | Contenu | Accès |
|---|---|---|
| État | Situation générale, incidents en cours, conteneurs, dernières réparations | Tous |
| Incidents | Liste, puis détail : courbe de la panne, diagnostic et preuves, réparation, contrôles, journal | Tous |
| Approbations | Demandes en attente, approuver ou refuser avec un motif | Admin |
| Applications | Recherche Docker, validation, autorisations par conteneur | Admin modifie, Operator consulte |
| Pannes de test | Les 5 scénarios du Chaos Lab | Admin lance, Operator consulte |
| Résultats | Détection, matrice de confusion, MTTD, MTTR, comparaison avec B1 | Tous |
| Audit | Journal complet, filtrable | Admin |

La page Résultats lit les fichiers produits par les scripts d'évaluation (`GET /api/v1/ml/results`). Elle affiche aussi que H1 n'est pas atteinte, et la comparaison avec Docker seul (H3).

Vérifié dans le navigateur le 23 décembre 2026, sur le lab réel :
- scénario de soutenance complet : base arrêtée, cause trouvée, approbation, service rétabli (116 s, dont 46 s d'attente de l'approbation) ;
- saturation du processeur : cause trouvée, réparation refusée avec un motif, puis redemandée par l'Operator ;
- affichage sur ordinateur et sur téléphone.

L'interface n'a pas encore de tests automatiques. Les 272 tests backend passent.

Prochaine étape : **S8** (rapport, slides, vidéo de secours).

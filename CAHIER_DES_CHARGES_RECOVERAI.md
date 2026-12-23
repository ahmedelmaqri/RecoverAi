# CAHIER DES CHARGES TECHNIQUE ET FONCTIONNEL
# Projet RecoverAI

**Version :** 2.1 — adaptée au cadre d'un PFA (remplace les versions 1.0 et 2.0)
**Date :** Décembre 2026
**Type :** Projet de Fin d'Année (PFA) — Cycle ingénieur
**Durée de réalisation :** 2 mois
**Équipe :** 2 étudiants ingénieurs
**Budget :** 0 € en dehors de l'abonnement Claude Pro déjà souscrit (section 2.2)
**Langue du projet et de la documentation :** Français

> **Ce qui change par rapport aux versions précédentes**
> 1. L'intelligence devient **mesurable** : détection d'anomalies par **z-score robuste** et classification des causes par **apprentissage supervisé (Random Forest)**, évaluées par **précision, rappel, F1 et matrice de confusion**.
> 2. Le **Chaos Lab devient central** : chaque panne injectée produit un exemple **étiqueté**, qui sert à entraîner et à évaluer le modèle.
> 3. Le périmètre est **dimensionné pour un PFA** : un socle obligatoire réaliste, et des **bonus** clairement séparés, à faire seulement s'il reste du temps.
> 4. Le projet est réalisable **sans aucune dépense** : uniquement des outils gratuits et open source, tout en local.

---

# 1. Présentation générale

## 1.1 Contexte

Les applications modernes tournent dans des conteneurs Docker. Pour qu'elles restent disponibles, il faut détecter les pannes, comprendre leur cause et appliquer la bonne correction rapidement.

Les mécanismes simples répondent mal à ce besoin :

- `restart: always` (Docker) **redémarre sans comprendre**. Si la base de données est tombée, l'API redémarre en boucle sans jamais se rétablir.
- Les alertes à seuil fixe (CPU > 90 %) produisent **beaucoup de fausses alertes** et ne disent pas quelle est la cause.

## 1.2 Problématique

> **Peut-on, sur une machine locale et sans service payant, détecter les pannes de conteneurs Docker avec moins de fausses alertes que des seuils fixes, identifier automatiquement leur cause de façon explicable et mesurée, et rétablir le service plus sûrement qu'un simple redémarrage automatique ?**

## 1.3 Objectifs

RecoverAI doit :

1. Découvrir les applications Docker et ne surveiller que celles validées par un Admin.
2. Collecter des métriques, des health checks et des signaux de logs.
3. **Détecter les anomalies** par des règles et un **z-score robuste**.
4. **Identifier la cause probable** de chaque incident avec un modèle **Random Forest**, en affichant les preuves.
5. **Recommander** des actions d'un catalogue autorisé.
6. **Exécuter** la remédiation selon le niveau de risque, avec approbation de l'Admin pour les actions sensibles.
7. **Vérifier** que le service est réellement rétabli.
8. **Mesurer** ses performances (précision, rappel, F1, MTTD, MTTR) face à des baselines, sur des pannes injectées et étiquetées.

## 1.4 Contributions du projet

| # | Contribution | Preuve attendue |
|---|---|---|
| C1 | Détection par règles + z-score robuste | F1 de détection supérieur à celui des seuils fixes |
| C2 | Diagnostic des causes par Random Forest, avec preuves | Précision, rappel, F1 par classe et matrice de confusion |
| C3 | Données étiquetées produites automatiquement par le Chaos Lab | Jeu de données reproductible, avec son protocole |
| C4 | Remédiation sûre et vérifiée | MTTR comparé à `restart: always` |

## 1.5 Positionnement honnête

RecoverAI est une plateforme **Docker Monitoring + Incident Management + diagnostic par apprentissage automatique + Self-Healing contrôlé**.

- L'intelligence repose sur des **statistiques** et un **modèle d'apprentissage automatique classique** (scikit-learn), entraîné localement et **évalué par des métriques**.
- Aucun modèle de langage n'est utilisé. Aucune API IA externe n'est appelée.
- Le système affiche toujours une **cause probable** avec ses preuves, jamais une cause certaine.
- Toute métrique annoncée doit être **reproductible** avec le protocole de la section 7.

---

# 2. Périmètre et contraintes

## 2.1 Contraintes principales

- Durée : 2 mois. Équipe : 2 développeurs.
- Exécution **entièrement locale** avec Docker Compose, sur un PC personnel.
- Architecture simple : un **monolithe modulaire**, pas de microservices.
- Livraison d'une application **qui fonctionne** et de **résultats mesurés réels**.

## 2.2 Contrainte budgétaire : zéro dépense

Le projet ne doit entraîner **aucune dépense** en dehors de l'abonnement **Claude Pro** déjà souscrit, utilisé comme assistant de développement.

| Besoin | Outil retenu | Coût |
|---|---|---|
| Langages, frameworks | Python, FastAPI, React, Vite, TypeScript | gratuit, open source |
| Base de données, broker | PostgreSQL, Redis | gratuit, open source |
| Tâches asynchrones | Celery, Celery Beat | gratuit, open source |
| Apprentissage automatique | scikit-learn, NumPy, pandas, joblib | gratuit, open source |
| Conteneurs | Docker Desktop (usage personnel / éducatif) | gratuit |
| Code et CI | GitHub (dépôt) et GitHub Actions (quota gratuit) | gratuit |
| Graphiques du rapport | matplotlib | gratuit, open source |
| Assistant de développement | Claude Pro (abonnement existant) | déjà payé |

**Interdit** : toute API payante (OpenAI, Anthropic API, etc.), tout service cloud (hébergement, base managée, monitoring SaaS), tout GPU loué, toute licence payante.

Conséquences pratiques :

- **Aucune fonctionnalité ne dépend d'Internet** à l'exécution : la démonstration doit marcher hors ligne.
- Les modèles sont **légers** (Random Forest) et s'entraînent en quelques secondes sur le CPU d'un PC portable.
- Les conteneurs de laboratoire ont des **limites de mémoire et de CPU** (`mem_limit`, `cpus`) pour que les pannes simulées ne saturent jamais le PC.
- L'abonnement Claude Pro a des limites d'utilisation : le développement se fait en **petits lots ciblés** (section 13) pour économiser les messages.

## 2.3 Périmètre technique

- Une machine, plusieurs applications Docker Compose, plusieurs conteneurs par application.
- Trois environnements logiques : Development, Testing, Production.
- Une **application de laboratoire** fournie avec le projet (section 5.12), seule cible autorisée pour les pannes injectées.

Hors périmètre : Kubernetes, multi-machines, deep learning, cloud.

## 2.4 Priorités

### Socle obligatoire (à livrer en entier)

1. Authentification, rôles Admin/Operator. *(réalisé : lots 1.1 à 1.4)*
2. Gestion des utilisateurs et des environnements. *(réalisé : lot 2.1)*
3. Découverte Docker et validation par l'Admin. *(réalisé : lot 2.2)*
4. Collecte : métriques Docker, health checks HTTP, dépendances, signaux de logs. *(réalisé : lot 3.2)*
5. Application de laboratoire et générateur de charge. *(réalisé : lot 3.1)*
6. Chaos Lab : 5 scénarios de panne étiquetés.
7. Détection : règles + z-score robuste.
8. Alertes regroupées en incidents, avec leur cycle de vie.
9. Diagnostic par Random Forest, avec preuves.
10. Recommandations depuis un catalogue autorisé.
11. Approbations, remédiation contrôlée, vérification du rétablissement.
12. Audit des actions sensibles.
13. Script d'évaluation : précision, rappel, F1, matrice de confusion, MTTD, MTTR.
14. Frontend : dashboard, incidents, approbations, page « Résultats ».

### Bonus (seulement si le socle est terminé et testé)

Par ordre de priorité :

1. Isolation Forest, en complément du z-score.
2. Calibration de la confiance du modèle (score de Brier).
3. Retours de l'Admin sur les diagnostics et réentraînement (champion / challenger).
4. Classes de pannes supplémentaires (Redis en panne, lenteur, boucle de redémarrages).
5. Baselines supplémentaires (z-score seul, Isolation Forest seul) et ablation.
6. WebSocket temps réel (le socle utilise un rafraîchissement périodique).
7. Notifications internes, export CSV.

**Aucun bonus ne doit être commencé tant que le socle n'est pas fonctionnel et testé.**

---

# 3. Architecture technique

## 3.1 Stack technologique

| Couche | Technologies |
|---|---|
| Frontend | React, TypeScript, Vite |
| Backend | Python 3.12+, FastAPI, Pydantic, Pydantic Settings, SQLAlchemy 2.0, Alembic, JWT, Argon2 |
| Base de données | PostgreSQL |
| Asynchrone | Redis (broker), Celery, Celery Beat |
| Collecte | Docker SDK for Python, health checks HTTP, sondes PostgreSQL / Redis |
| Apprentissage | scikit-learn, NumPy, pandas, joblib |
| Infrastructure | Docker Compose, Dockerfiles, volumes persistants, fichiers `.env` |
| Qualité | Pytest, HTTPX, GitHub Actions |

Prometheus et Grafana ne sont **pas** utilisés : les statistiques de l'API Docker, stockées dans PostgreSQL, suffisent et allègent le PC.

## 3.2 Architecture générale

- **Une seule application FastAPI**, organisée par domaines.
- **Workers Celery** : même code, même base. Ils font la collecte, la détection, le diagnostic, la remédiation et la vérification.
- **PostgreSQL** stocke les données métier et les échantillons de métriques, avec une rétention limitée (section 6.2).
- **Modèle entraîné** : un fichier `joblib` dans un volume `models_data`, référencé en base.

```
 Docker Engine ──► Collecte (15 s) ──► Métriques / health checks / logs
                                              │
                                              ▼
                          Règles + z-score robuste ──► Alertes ──► Incident
                                                                      │
                                                                      ▼
                                          Random Forest : cause probable + preuves
                                                                      │
                                                                      ▼
                                          Recommandations (catalogue autorisé)
                                                                      │
                                         Politique de risque ─► Approbation Admin
                                                                      │
                                                                      ▼
                                 Remédiation ──► Vérification du rétablissement ──► Audit

 Chaos Lab ──► pannes étiquetées ──► jeu de données ──► entraînement et évaluation
```

## 3.3 Organisation du backend

L'existant (lots 1.1 à 1.4) est conservé. Les nouveaux modules s'ajoutent sous `app/modules/` :

```
backend/app/
  core/            config, security, permissions, rate_limit, exceptions, logging   (existant)
  database/        models/, seeds, session, bootstrap                               (existant)
  api/v1/router.py                                                                  (existant)
  modules/
    auth/                                                                           (existant)
    users/  environments/  discovery/  monitoring/  chaos/
    detection/  incidents/  diagnosis/  remediation/  ml/  audit/
  integrations/docker/
  workers/celery_app.py, tasks/
```

Chaque module contient seulement les couches utiles : `router`, `schemas`, `service`. L'accès à Docker est isolé derrière une interface pour pouvoir être simulé dans les tests.

---

# 4. Utilisateurs et sécurité

## 4.1 Rôles

**Admin** : gère les utilisateurs et les environnements, valide les applications découvertes, autorise le monitoring et la remédiation conteneur par conteneur, approuve ou refuse les remédiations sensibles, lance les scénarios de chaos et l'entraînement, consulte l'audit.

**Operator** : consulte les applications, métriques, alertes, incidents, diagnostics et recommandations ; gère les incidents ; demande une remédiation et suit son exécution ; consulte les résultats.

L'Operator ne peut ni approuver une remédiation sensible, ni modifier une politique, ni lancer un scénario de chaos.

## 4.2 Authentification *(réalisée : lots 1.3 et 1.4)*

Connexion par email et mot de passe, hachage Argon2, JWT avec expiration, contrôle des permissions côté backend, limitation des tentatives de connexion, secrets uniquement dans les variables d'environnement.

## 4.3 Sécurité Docker (exigence critique)

- Aucune commande shell arbitraire n'est jamais acceptée.
- Remédiations et scénarios de chaos proviennent **uniquement de catalogues prédéfinis**.
- Niveaux d'autorisation distincts sur chaque conteneur : **découvert → surveillé → remédiation autorisée**, plus **cible de laboratoire** (`is_chaos_target`) pour le Chaos Lab.
- Avant toute action : vérification des droits, de la cible, des préconditions et de la politique.
- Aucune action ne cible l'hôte, les conteneurs de RecoverAI lui-même ou des conteneurs non autorisés.
- Une approbation ne permet **jamais** de contourner une précondition de sécurité.

---

# 5. Modules fonctionnels

## 5.1 Utilisateurs

CRUD des utilisateurs (Admin), attribution des rôles, activation et désactivation. Un Admin ne peut pas se désactiver lui-même ni supprimer le dernier Admin.

## 5.2 Environnements

Development, Testing et Production *(créés par les seeds)*. Chaque environnement a sa politique de remédiation :

| Risque de l'action | Development | Testing | Production |
|---|---|---|---|
| Faible | automatique | automatique | approbation |
| Élevé | approbation | approbation | approbation Admin obligatoire |

L'Admin peut désactiver l'exécution automatique des actions à faible risque d'un environnement (elles passent alors en approbation). En production, elle est toujours interdite, y compris par une contrainte en base de données.

## 5.3 Découverte Docker

Collecte via l'API Docker : identifiant, nom, image, état, santé, ports, labels, nombre de redémarrages, projet et service Compose.

Workflow : scan → regroupement par projet Compose → nouvelles applications en `PENDING` → validation par l'Admin → activation du monitoring → autorisation séparée de la remédiation.

**La découverte ne donne jamais le droit d'exécuter une action corrective.**

## 5.4 Collecte

| Source | Signaux |
|---|---|
| API Docker (stats) | CPU %, mémoire (% de la limite) |
| API Docker (état) | état, santé, compteur de redémarrages, code de sortie, OOMKilled |
| Health checks HTTP | disponibilité, code HTTP, latence |
| Dépendances | connexion PostgreSQL réussie ou non |
| Logs Docker | compteurs de motifs : `ERROR`, `Exception`, `connection refused`, `timeout` |

Fréquence par défaut : 15 s (réglable entre 5 et 60 s). Les erreurs de collecte sont enregistrées explicitement et ne sont jamais remplacées par zéro.

## 5.5 Détection des anomalies (C1)

### Règles (faits certains)

Conteneur arrêté, code de sortie non nul, OOMKilled, health check `unhealthy`, endpoint injoignable, dépendance injoignable, nouveau redémarrage. Une règle déclenchée est un **fait observé**.

### Z-score robuste

Pour chaque métrique et chaque conteneur, sur une fenêtre glissante récente (30 à 60 min) :

- z-score classique : `z = (x − μ) / σ`
- **z-score robuste** (retenu, car peu sensible aux valeurs extrêmes) :
  `z_r = 0,6745 × (x − médiane) / MAD`, avec `MAD = médiane(|x − médiane|)`
- Une anomalie est signalée si `|z_r| > k` pendant `m` mesures consécutives (par défaut `k = 3`, `m = 2`). Ces deux valeurs sont **réglées sur le jeu de validation**, jamais sur le jeu de test.

La baseline de chaque conteneur passe par trois états : **Collecting** (pas assez de données, aucune décision statistique), **Learning** (alertes marquées « faible fiabilité »), **Ready** (au moins 240 mesures, soit 1 h).

Chaque alerte enregistre le détecteur à l'origine de l'alerte, la valeur observée et son z-score (preuves).

## 5.6 Alertes et incidents

- Les alertes d'une même application dans une fenêtre de 2 minutes sont rattachées au **même incident**, ce qui évite les doublons.
- Cycle de vie : `Detected → Investigating → Awaiting Approval → Remediating → Verifying Recovery → Resolved → Closed`, avec `Reopened` possible.
- Chaque transition est horodatée, attribuable à un utilisateur et commentable.

## 5.7 Diagnostic par apprentissage supervisé (C2)

### Caractéristiques

Calculées sur une fenêtre de 2 minutes autour de l'alerte :

| Famille | Exemples |
|---|---|
| Ressources | CPU moyenne / max, mémoire moyenne / pente / % de la limite |
| Stabilité | redémarrages, code de sortie, OOMKilled |
| Service | taux d'erreurs 5xx, latence, échecs du health check |
| Dépendance | échecs de connexion PostgreSQL |
| Logs | compteurs `connection refused`, `timeout`, `Exception` |
| Statistiques | z-score robuste des métriques principales |

### Classes de causes

| Classe | Scénario de chaos correspondant |
|---|---|
| `NORMAL` | fonctionnement normal sous charge |
| `CONTAINER_CRASH` | arrêt brutal du conteneur de l'API de lab |
| `MEMORY_EXHAUSTION` | endpoint de lab qui consomme de la mémoire |
| `CPU_SATURATION` | endpoint de lab qui consomme du CPU |
| `DEPENDENCY_DB_DOWN` | arrêt du PostgreSQL de lab |
| `APP_ERROR_5XX` | endpoint de lab qui renvoie des erreurs 500 |

### Modèles

- **Baseline** : règles écrites à la main (point de comparaison).
- **Modèle principal** : **Random Forest** (scikit-learn), avec des classes pondérées.

### Ce qu'affiche chaque diagnostic

- La cause probable et la confiance du modèle, présentée comme un **score indicatif** (sans calibration, ce n'est pas une probabilité).
- Les deux causes alternatives suivantes.
- Les **preuves** : règles déclenchées, métriques anormales avec leur z-score, extraits de logs.
- Les caractéristiques les plus importantes du modèle.
- Sous un score de 0,5 : la mention **« Cause incertaine — investigation manuelle recommandée »**.

## 5.8 Recommandations

Chaque action du catalogue indique les causes pour lesquelles elle est adaptée. Les actions sont classées par compatibilité avec la cause probable, puis par taux de réussite passé, puis par niveau de risque. Chaque recommandation explique pourquoi elle est proposée.

Règle métier : si la cause est `DEPENDENCY_DB_DOWN`, l'action proposée en premier vise la base de données, **pas** un redémarrage de l'API.

## 5.9 Approbations et remédiation

Workflow : proposition → vérification des préconditions → niveau de risque → politique de l'environnement → exécution automatique ou demande d'approbation → décision de l'Admin → **nouvelle vérification des préconditions** → exécution → audit.

Catalogue : redémarrer un conteneur autorisé, démarrer un conteneur arrêté autorisé, arrêter un conteneur autorisé, relancer un health check.

Chaque action a : un identifiant, une description, un niveau de risque, ses préconditions, un timeout et un nombre maximal de tentatives. Chaque exécution enregistre : son résultat, ses logs, l'heure et son origine (utilisateur ou politique).

## 5.10 Vérification du rétablissement

Une action exécutée ne signifie pas que le service est rétabli. Pendant 60 s, RecoverAI vérifie : l'état du conteneur, son health check, la disponibilité HTTP, la dépendance, le retour des métriques à la normale et l'absence de nouvelles erreurs critiques.

Statuts : `ACTION_REQUESTED`, `ACTION_APPROVED`, `ACTION_EXECUTED`, `TECHNICAL_SUCCESS`, `SERVICE_RECOVERED`, `RECOVERY_FAILED`.

## 5.11 Audit

Toute action sensible est tracée : connexion, validation, approbation ou refus, remédiation, scénario de chaos, entraînement. Le journal n'est consultable que par l'Admin et n'est jamais modifiable.

## 5.12 Chaos Lab et application de laboratoire (C3)

### Application de laboratoire

Un projet Compose séparé, `recoverai-lab`, livré avec RecoverAI, avec des **limites de ressources** pour protéger le PC :

- `lab-api` : petite API FastAPI, avec des **endpoints de panne protégés par un jeton de lab** (consommation mémoire, boucle CPU, erreurs 500) ;
- `lab-db` : PostgreSQL dont `lab-api` dépend ;
- `lab-load` : générateur de trafic **variable** (pics, creux, bruit), pour que le fonctionnement « normal » ne soit pas artificiellement plat.

### Scénarios

Chaque scénario précise : sa cible (obligatoirement `is_chaos_target`), sa classe de cause (l'étiquette), sa durée, son intensité (tirée au hasard dans des bornes) et sa procédure d'arrêt garantie.

Chaque exécution enregistre l'heure de début et de fin de la panne, sa classe et ses paramètres. **C'est la vérité terrain.**

**Règle absolue** : un scénario ne peut cibler qu'un conteneur du projet `recoverai-lab` marqué `is_chaos_target`.

## 5.13 Frontend

- **Dashboard** : applications et leur état, incidents ouverts, remédiations en cours.
- **Incident** : timeline, alertes, diagnostic et preuves, recommandations, bouton de demande de remédiation.
- **Approbations** : liste des demandes en attente (Admin).
- **Résultats** : précision, rappel et F1 de la détection, matrice de confusion du diagnostic, MTTD et MTTR, comparaison avec les baselines.

---

# 6. Modèle de données

## 6.1 Entités

**Existantes (lots 1.2 à 1.4) :** `Role`, `User`, `Environment`, `Application`, `Container`.

**À ajouter :**

| Domaine | Entités |
|---|---|
| Collecte | `MetricSample`, `HealthCheckResult` |
| Détection | `Alert` |
| Incidents | `Incident`, `IncidentEvent` |
| Diagnostic | `Diagnosis` (preuves en JSONB) |
| Remédiation | `RemediationAction`, `RemediationExecution`, `Approval`, `RecoveryVerification` |
| Chaos | `ChaosScenario`, `ChaosRun` |
| ML | `ModelVersion` (type, paramètres, métriques, chemin du fichier) |
| Transverse | `AuditLog` |

Ajout sur `Container` : `is_chaos_target` (booléen, `False` par défaut).

## 6.2 Stockage des métriques

Les métriques sont stockées dans PostgreSQL avec une **rétention de 7 jours** et un index sur `(container_id, collected_at)`. Ordre de grandeur : environ 400 000 lignes pour 10 conteneurs, ce qui est léger pour PostgreSQL.

Le jeu de données d'apprentissage est **exporté en CSV** et n'est jamais purgé.

---

# 7. Protocole d'évaluation

## 7.1 Hypothèses

| # | Hypothèse | Critère |
|---|---|---|
| H1 | La détection règles + z-score robuste fait mieux que des seuils fixes | F1 de RecoverAI supérieur au F1 des seuils fixes, avec moins de fausses alertes |
| H2 | Le Random Forest identifie correctement la cause | macro-F1 ≥ 0,75 sur le jeu de test |
| H3 | RecoverAI rétablit mieux qu'un redémarrage aveugle | Sur `DEPENDENCY_DB_DOWN`, RecoverAI rétablit le service alors que `restart: always` échoue ; MTTR comparé sur les autres pannes |

Ces valeurs sont des **objectifs**. Les résultats obtenus, même décevants, sont rapportés tels quels et expliqués.

## 7.2 Baselines

| Code | Détection | Diagnostic | Remédiation |
|---|---|---|---|
| B0 | aucune (Docker `restart: always`) | aucun | redémarrage aveugle |
| B1 | seuils fixes (CPU > 90 %, RAM > 90 %, HTTP ≠ 200) | règles écrites à la main | catalogue |
| **RecoverAI** | **règles + z-score robuste** | **Random Forest** | **catalogue** |

## 7.3 Jeu de données

- **Au moins 15 pannes par classe** (5 classes de panne, soit au moins 75 pannes), avec intensité et durée tirées au hasard.
- **Au moins 6 heures cumulées de fonctionnement normal** sous charge variable.
- Graine aléatoire fixée et enregistrée.
- Export CSV, accompagné de la date et de la version du code.

Les campagnes de chaos tournent **automatiquement**, par exemple la nuit, sans intervention.

## 7.4 Découpage sans fuite de données

- Le découpage se fait **par panne**, jamais par mesure : les fenêtres d'une même panne ne peuvent pas être à la fois en entraînement et en test.
- Répartition : **70 % entraînement / 30 % test**, stratifiée par classe. Les seuils du z-score sont réglés sur une partie de l'entraînement.
- Le **jeu de test est figé** et ne sert qu'aux mesures finales.

## 7.5 Métriques

**Détection (par événement)**

- **Vrai positif** : une alerte entre le début de la panne et 60 s après sa fin.
- **Faux positif** : une alerte en dehors de toute panne.
- **Faux négatif** : une panne sans aucune alerte.
- **Précision** = VP / (VP + FP) ; **Rappel** = VP / (VP + FN) ; **F1** = 2 × P × R / (P + R).
- Fausses alertes par heure de fonctionnement normal.
- **MTTD** : délai moyen entre le début de la panne et la première alerte.

**Diagnostic**

- Précision, rappel et F1 **par classe**, et **macro-F1**.
- **Matrice de confusion**.

**Remédiation**

- Taux de `SERVICE_RECOVERED` par classe de panne.
- **MTTR** : du début de la panne à `SERVICE_RECOVERED`. Les pannes non rétablies sont **exclues** du MTTR et comptées à part.

## 7.6 Restitution

Un script unique (`python -m app.modules.ml.evaluate`) recalcule toutes les métriques à partir du CSV et produit les tableaux et graphiques (matplotlib) utilisés dans le rapport et dans la page « Résultats ».

---

# 8. API REST

Toutes les routes métier sont sous `/api/v1`. Un endpoint n'est créé qu'avec la fonctionnalité correspondante.

| Domaine | Endpoints principaux |
|---|---|
| Auth *(fait)* | `POST /auth/login`, `POST /auth/logout`, `GET /auth/me` |
| Utilisateurs | `GET/POST /users`, `GET/PATCH/DELETE /users/{id}` |
| Environnements | `GET /environments`, `GET/PATCH /environments/{id}` |
| Découverte | `POST /discovery/scan`, `GET /discovery/pending`, `POST /discovery/{id}/validate` |
| Infrastructure | `GET /infrastructure/applications`, `GET /infrastructure/containers`, `PATCH /infrastructure/containers/{id}` |
| Monitoring | `GET /monitoring/overview`, `GET /monitoring/containers/{id}/metrics` |
| Incidents | `GET /alerts`, `GET /incidents`, `GET/PATCH /incidents/{id}`, `POST /incidents/{id}/comments`, `POST /incidents/{id}/resolve` |
| Diagnostic | `GET /incidents/{id}/diagnosis`, `GET /incidents/{id}/recommendations` |
| Remédiation | `GET /approvals`, `POST /approvals/{id}/approve`, `POST /approvals/{id}/reject`, `POST /remediations`, `GET /remediations/{id}` |
| Chaos | `GET /chaos/scenarios`, `POST /chaos/runs`, `GET /chaos/runs` |
| ML | `GET /ml/models`, `POST /ml/train`, `GET /ml/results` |
| Audit | `GET /audit-logs` |

Les listes sont paginées.

---

# 9. Traitement asynchrone

Tâches Celery : découverte, collecte (toutes les 15 s via Celery Beat), détection, diagnostic, remédiation, vérification, campagnes de chaos, entraînement, purge de rétention.

Chaque tâche sensible a : un timeout, un nombre limité de retries et une gestion des erreurs. **Aucun traitement lourd (entraînement, campagne de chaos) n'est fait dans un endpoint HTTP.**

---

# 10. Exigences non fonctionnelles

- **Légèreté** : toute la stack (RecoverAI + lab) tourne sur un PC portable de 8 à 16 Go de RAM.
- **Hors ligne** : la démonstration fonctionne sans connexion Internet.
- **Sécurité** : authentification obligatoire, rôles, validation des entrées, protection des opérations Docker, audit, aucun secret dans Git.
- **Reproductibilité** : graines fixées, jeu de données exporté, un script qui recalcule les résultats.
- **Qualité** : tests automatisés sur les parties critiques (sécurité, détection, diagnostic, remédiation) ; CI GitHub Actions sur chaque Pull Request.

---

# 11. Scénario de démonstration (soutenance)

1. L'Admin se connecte. Le dashboard affiche `recoverai-lab`, découvert et en attente de validation.
2. Il valide l'application, active le monitoring et autorise la remédiation.
3. La collecte démarre et la baseline passe à **Ready**.
4. L'Admin lance le scénario **« PostgreSQL de lab indisponible »**.
5. Des alertes apparaissent (dépendance injoignable, hausse des erreurs 5xx détectée par z-score) et sont **regroupées en un seul incident**.
6. Le diagnostic affiche **`DEPENDENCY_DB_DOWN`**, avec ses preuves : échecs de connexion, logs `connection refused`, z-score des erreurs 5xx.
7. La recommandation propose **« démarrer `lab-db` »**, et non un redémarrage de l'API.
8. L'environnement étant Production, l'Admin doit approuver. Il approuve.
9. Les préconditions sont revérifiées, puis l'action est exécutée.
10. La vérification confirme `SERVICE_RECOVERED`. L'incident passe en `Resolved`, et tout est dans l'audit.
11. Comparaison : avec `restart: always` seul, l'API redémarre en boucle sans se rétablir.
12. **Page Résultats** : matrice de confusion, F1 face aux seuils fixes, MTTR.

**Une vidéo enregistrée de cette démonstration sert de secours** en cas de problème le jour de la soutenance.

---

# 12. Planning

Chaque lot est limité, testé, puis validé avant le suivant. ✅ = réalisé.

| Semaine | Lots | Livrable vérifiable |
|---|---|---|
| S1 ✅ | 1.1 Base technique · 1.2 Modèles et migration · 1.3 Auth et rôles · 1.4 Stabilisation | La stack démarre, l'Admin se connecte, 40 tests passent |
| S2 ✅ | 2.1 Utilisateurs et environnements · 2.2 Découverte Docker et validation Admin | Le lab est découvert puis validé via l'API |
| S3 ✅ | 3.1 Application de lab et générateur de charge · 3.2 Collecte Celery | Les métriques du lab sont collectées |
| S4 ✅ | 4.1 Chaos Lab (5 scénarios) · 4.2 Règles, z-score, alertes et incidents | Une panne injectée crée un incident automatiquement |
| S5 ✅ | 5.1 Caractéristiques et export CSV · campagnes de chaos automatiques · 5.2 Random Forest et script d'évaluation | Premiers F1 et matrice de confusion réels |
| S6 ✅ | 6.1 Recommandations, approbations, remédiation · 6.2 Vérification du rétablissement et audit | Le scénario complet fonctionne via l'API, MTTR mesuré |
| S7 ✅ | 7.1 Frontend : dashboard, incidents, approbations, résultats | Démonstration complète dans l'interface |
| S8 | Campagne finale, corrections, rapport de PFA, slides, vidéo de secours, répétition | Livrables finaux |

En cas de retard : les bonus sont abandonnés en premier, puis l'interface est simplifiée. **Le scénario de démonstration et les mesures H1 / H2 ne sont jamais sacrifiés.**

---

# 13. Règles de développement (agent : Claude Pro, Antigravity)

1. Lire ce cahier des charges et l'état réel du dépôt avant toute modification.
2. Ne jamais supposer qu'un fichier ou une fonctionnalité n'existe pas.
3. Ne pas réécrire l'architecture validée ni un fichier entier quand une petite modification suffit.
4. N'ajouter une dépendance qu'avec une justification, et **uniquement si elle est gratuite et open source**.
5. Ne jamais introduire d'API payante, de service cloud ou de clé d'API externe.
6. Ne pas ajouter de fonctionnalité non demandée ; ne pas commencer un bonus avant la fin du socle.
7. Ne jamais exposer de secrets ; ne jamais exécuter de commande Docker arbitraire ; ne jamais cibler un conteneur non autorisé.
8. Ne pas supprimer de volumes ou de données ; pas de migration destructive sans validation.
9. **Ne jamais évaluer un modèle sur des données ayant servi à son entraînement ou au réglage de ses seuils.**
10. **Ne jamais annoncer une métrique qui n'a pas été produite par le protocole de la section 7.**
11. Git : `main` stable, `develop` intégration, `feature/*`, `fix/*`, `docs/*`. **Toute Pull Request vise `develop`.** Jamais de push direct sur `main`, jamais de force-push.
12. Ne pas déclarer une fonctionnalité terminée sans preuve de test.
13. **Économie de messages** : un lot par session, demandes ciblées, pas de relecture inutile de tout le dépôt.

Compte rendu de chaque lot : fichiers créés et modifiés, fonctionnalités réalisées, tests exécutés et résultats, problèmes restants, prochaine étape.

---

# 14. Livrables

1. **L'application** RecoverAI et l'application de laboratoire, lancées avec Docker Compose.
2. **Le jeu de données** étiqueté (CSV) et **le modèle** entraîné, avec le script d'évaluation.
3. **Les résultats** : F1 de détection face aux seuils fixes, matrice de confusion et macro-F1 du diagnostic, MTTD et MTTR face à `restart: always`.
4. **Le rapport de PFA** : contexte, architecture, méthode, résultats, limites, perspectives.
5. **Les slides de soutenance**, la **démonstration** et sa **vidéo de secours**.
6. **Le dépôt GitHub** propre : un lot par Pull Request, tests et CI.

---

# 15. Critères d'acceptation

**Fonctionnels**

- L'application démarre avec Docker Compose ; le frontend communique avec l'API.
- L'authentification et les rôles sont réellement appliqués.
- La découverte fonctionne et l'Admin valide les applications.
- Les pannes du Chaos Lab sont injectées, étiquetées et détectées.
- Chaque incident a un diagnostic avec ses preuves.
- Les recommandations proviennent du catalogue ; les actions sensibles exigent une approbation ; les préconditions sont revérifiées.
- Le rétablissement est vérifié indépendamment de l'exécution ; tout est audité.
- Le scénario de démonstration fonctionne de bout en bout, hors ligne.

**Évaluation**

- Le jeu de données respecte la section 7.3 et le découpage la section 7.4.
- Les résultats présentent précision, rappel, F1, matrice de confusion, macro-F1, MTTD et MTTR, comparés à B0 et B1.
- Les hypothèses H1 à H3 sont testées, et leur résultat est discuté honnêtement.

**Budget**

- Aucune dépense n'a été engagée en dehors de l'abonnement Claude Pro.

Une fonctionnalité partiellement développée n'est jamais présentée comme opérationnelle.

---

**Objectif final :** livrer un RecoverAI qui fonctionne, sûr, démontrable, **dont l'intelligence est prouvée par des mesures**, réalisé en deux mois sans aucune dépense supplémentaire.

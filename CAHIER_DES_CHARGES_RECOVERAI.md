# CAHIER DES CHARGES TECHNIQUE ET FONCTIONNEL
# Projet RecoverAI

**Version :** 2.0 (remplace la version 1.0 de novembre 2026)
**Date :** Décembre 2026
**Type :** Projet de fin d'études — Cycle ingénieur
**Durée de réalisation :** 2 mois
**Équipe :** 2 étudiants ingénieurs
**Langue du projet et de la documentation :** Français
**Nom du projet :** RecoverAI

> **Ce qui change par rapport à la v1.0**
> 1. L'intelligence devient **mesurable** : détection d'anomalies (z-score, z-score robuste, Isolation Forest) et classification des causes (apprentissage supervisé), évaluées par **précision, rappel, F1, matrice de confusion, PR-AUC et score de Brier**.
> 2. Le **Chaos Lab devient central** : chaque panne injectée produit une **vérité terrain étiquetée**. C'est elle qui permet d'entraîner et d'évaluer les modèles.
> 3. Une **boucle d'apprentissage contrôlée** est ajoutée : retours de l'Admin, réentraînement, et promotion d'un nouveau modèle uniquement s'il fait mieux sur le jeu de test (champion / challenger).
> 4. Une **étude expérimentale comparative** est ajoutée : baselines, hypothèses chiffrées, protocole reproductible.
> 5. Le **périmètre P0 est réduit** au scénario de bout en bout. Prometheus, WebSocket, notifications et rapports PDF passent en P1.

---

# 1. Présentation générale

## 1.1 Contexte

Les applications modernes sont déployées dans des conteneurs Docker. Pour qu'elles restent disponibles, il faut détecter les pannes, comprendre leur cause et appliquer la bonne correction rapidement.

Les mécanismes existants répondent mal à ce besoin :

- `restart: always` (Docker) ou les sondes Kubernetes **redémarrent sans comprendre**. Une base de données indisponible provoque une boucle de redémarrages de l'API qui ne règle rien.
- Les alertes à seuil fixe (CPU > 90 %) produisent **beaucoup de faux positifs** et ne disent pas quelle est la cause.
- Les plateformes AIOps commerciales sont payantes, opaques, et n'expliquent pas leurs décisions.

## 1.2 Problématique

> **Peut-on, sur une infrastructure Docker locale et sans service cloud, détecter les incidents plus tôt et avec moins de fausses alertes que des seuils statiques, identifier automatiquement leur cause probable de façon explicable et mesurée, et réduire le temps de rétablissement par une remédiation contrôlée ?**

## 1.3 Objectif principal

Concevoir et évaluer une plateforme **AIOps explicable** qui :

1. Découvre les applications Docker et ne surveille que celles validées par un Admin.
2. Collecte des métriques, des health checks et des signaux de logs.
3. **Détecte les anomalies** en combinant règles, statistiques (z-score) et apprentissage non supervisé (Isolation Forest).
4. **Classe la cause probable** de l'incident par apprentissage supervisé, avec une confiance **calibrée** et les preuves associées.
5. **Recommande** des actions d'un catalogue autorisé, classées selon leur taux de réussite historique.
6. **Exécute** la remédiation selon des politiques de risque, avec approbation pour les actions sensibles.
7. **Vérifie** le rétablissement réel du service, indépendamment de l'exécution.
8. **Apprend** des retours de l'Admin, sans jamais déployer un modèle moins performant que le modèle en place.
9. **Mesure** sa propre performance (F1, MTTD, MTTR) face à des baselines, sur des pannes injectées et étiquetées.

## 1.4 Contributions attendues (ce que le jury doit retenir)

| # | Contribution | Preuve attendue |
|---|---|---|
| C1 | Détection hybride (règles + z-score robuste + Isolation Forest) | F1 de détection supérieur aux seuils statiques, à rappel égal ou meilleur |
| C2 | Diagnostic des causes par apprentissage supervisé, explicable et calibré | Macro-F1, matrice de confusion, score de Brier, preuves affichées |
| C3 | Génération automatique de données étiquetées par le Chaos Lab | Jeu de données reproductible, versionné, avec son protocole |
| C4 | Boucle d'apprentissage contrôlée (champion / challenger) | Historique des versions de modèle et de leurs métriques |
| C5 | Remédiation sûre avec vérification du rétablissement | MTTR mesuré face à `restart: always` et à une intervention manuelle simulée |

## 1.5 Positionnement honnête

RecoverAI est une plateforme **Docker Monitoring + Incident Management + AIOps explicable + Self-Healing contrôlé**.

- L'« intelligence » repose sur des **statistiques** et sur des **modèles d'apprentissage automatique classiques** (scikit-learn), entraînés localement et **évalués quantitativement**.
- Aucun modèle de langage n'est nécessaire. Aucune API IA externe n'est utilisée.
- Le système ne présente **jamais une cause comme certaine**. Il affiche une **cause probable**, une confiance calibrée et les preuves.
- Toute métrique de performance annoncée doit être **reproductible** à partir du protocole de la section 7.

---

# 2. Périmètre et contraintes

## 2.1 Contraintes principales

- Durée maximale : 2 mois. Équipe : 2 développeurs.
- Exécution locale avec Docker Compose, sur une seule machine hôte.
- Aucun service cloud payant, aucune API IA payante.
- Bibliothèques d'apprentissage gratuites et locales uniquement : **scikit-learn, NumPy, pandas, joblib**.
- Architecture compréhensible et maintenable : monolithe modulaire.
- Utilisation d'un agent de développement (Antigravity, Claude Code) encadré par les règles de la section 12.
- Livraison d'une application **réellement fonctionnelle** et de **résultats expérimentaux réels**.

## 2.2 Périmètre technique

- Une machine hôte, plusieurs applications Docker Compose, plusieurs conteneurs par application.
- Trois environnements logiques : Development, Testing, Production.
- Une **application de laboratoire** fournie avec le projet (section 5.13), seule cible autorisée pour les pannes injectées.

Hors périmètre : Kubernetes, multi-hôtes, architectures distribuées, deep learning.

## 2.3 Niveaux de priorité

### P0 — Obligatoire (le scénario de démonstration et l'étude expérimentale)

1. Authentification, RBAC Admin/Operator, audit. *(déjà réalisé en partie : lots 1.1 à 1.4)*
2. Environnements et gestion des utilisateurs.
3. Découverte Docker et validation par l'Admin.
4. Collecte des métriques (API Docker), health checks HTTP, vérification des dépendances, signaux de logs.
5. Application de laboratoire et générateur de charge.
6. Chaos Lab : scénarios de panne étiquetés.
7. Détection : règles + z-score robuste + Isolation Forest.
8. Alertes et regroupement simple en incident.
9. Diagnostic : classification supervisée des causes, avec preuves.
10. Recommandations depuis un catalogue autorisé.
11. Approbations et remédiation contrôlée.
12. Vérification du rétablissement.
13. Cycle de vie des incidents.
14. Module d'évaluation : jeux de données, entraînement, métriques, versions de modèle.
15. Dashboard opérationnel et page « Performance des modèles ».

### P1 — Important (après validation du P0)

- Retours de l'Admin sur les diagnostics et réentraînement champion / challenger (C4).
- Corrélation avancée par dépendances entre applications.
- Recherche d'incidents similaires (plus proches voisins sur les vecteurs de caractéristiques).
- WebSocket temps réel (le P0 utilise un rafraîchissement périodique).
- Notifications internes.
- Export Prometheus / Grafana.
- Export des rapports CSV/PDF.

### P2 — Facultatif

- Explications locales SHAP.
- Modèles séquentiels (LSTM, autoencodeur).
- Prévision de pannes (time-to-failure).
- Ollama pour rédiger des résumés d'incident.
- Backup Manager.

Aucune fonctionnalité P1 ou P2 ne doit retarder le P0.

---

# 3. Architecture technique

## 3.1 Stack technologique

| Couche | Technologies |
|---|---|
| Frontend | React, TypeScript, Vite, interface responsive, REST (WebSocket en P1) |
| Backend | Python 3.12+, FastAPI, Pydantic, Pydantic Settings, SQLAlchemy 2.0, Alembic, JWT, Argon2 |
| Base de données | PostgreSQL (JSONB réservé aux données techniques variables) |
| Asynchrone | Redis (broker), Celery, Celery Beat |
| Collecte | Docker Engine API (Docker SDK for Python), health checks HTTP, sondes PostgreSQL/Redis |
| Apprentissage | scikit-learn, NumPy, pandas, joblib |
| Infrastructure | Docker Compose, Dockerfiles séparés, volumes persistants, fichiers `.env` |
| Qualité | Pytest, HTTPX, tests unitaires, d'intégration et d'API, GitHub Actions |

## 3.2 Architecture générale

- **Monolithe modulaire** : une seule application FastAPI organisée par domaines. Pas de microservices.
- **Workers Celery** : même code, même base. Ils exécutent la collecte, la détection, le diagnostic, la remédiation, la vérification et l'entraînement.
- **PostgreSQL** conserve les données métier **et les échantillons de métriques nécessaires à l'apprentissage**, avec une rétention limitée (section 6.2).
- **Artefacts de modèles** : fichiers `joblib` stockés dans un volume dédié `models_data`, référencés par la table `model_versions`.

```
 Docker Engine ──► Collecte (15 s) ──► MetricSample / HealthCheckResult / LogSignal
                                              │
                                              ▼
                            Fenêtres de caractéristiques (FeatureVector)
                                              │
                 ┌────────────────────────────┼─────────────────────────────┐
                 ▼                            ▼                             ▼
          Règles (faits)         z-score robuste / EWMA           Isolation Forest
                 └──────────────► Détecteur hybride ◄────────────────────────┘
                                              │ Alert
                                              ▼
                                  Incident (regroupement)
                                              │
                                              ▼
                    Classifieur de causes (supervisé, calibré) + preuves
                                              │
                                              ▼
                Recommandations (catalogue × taux de réussite bayésien)
                                              │
                         Politique de risque ─┴─► Approbation Admin
                                              │
                                              ▼
                  Remédiation ──► Vérification du rétablissement ──► Audit
                                              │
                                              ▼
                  Retour de l'Admin ──► Réentraînement ──► Champion / Challenger

 Chaos Lab ──► pannes étiquetées (vérité terrain) ──► jeux de données ──► Évaluation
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
    detection/  incidents/  diagnosis/  recommendations/
    approvals/  remediation/  recovery/  ml/  evaluation/  audit/
  integrations/docker/
  workers/celery_app.py, tasks/
```

Couches par module : `router` (HTTP), `schemas` (validation), `service` (logique métier), `repository` (accès aux données si nécessaire). Les intégrations externes (Docker) sont isolées derrière une interface, ce qui permet de les simuler dans les tests.

---

# 4. Utilisateurs et sécurité

## 4.1 Rôles

**Admin** : gère les utilisateurs et les environnements, valide les applications découvertes, autorise le monitoring et la remédiation conteneur par conteneur, configure les règles et les politiques, approuve ou refuse les remédiations sensibles, lance les scénarios de chaos, déclenche les entraînements, promeut les modèles, valide ou corrige les diagnostics, consulte l'audit.

**Operator** : consulte les applications, métriques, alertes, incidents, diagnostics et recommandations ; gère les incidents qui lui sont attribués ; demande une remédiation et suit son exécution ; consulte les performances des modèles.

L'Operator ne peut ni approuver une remédiation sensible, ni modifier une politique, ni lancer un scénario de chaos, ni promouvoir un modèle.

## 4.2 Authentification *(réalisée : lots 1.3 et 1.4)*

- Connexion par email et mot de passe, hachage Argon2, JWT avec expiration.
- Contrôle des permissions côté backend, validation des entrées.
- Limitation des tentatives de connexion (429 après 5 échecs en 5 minutes par IP + email).
- Secrets uniquement dans les variables d'environnement.

## 4.3 Sécurité Docker (exigence critique)

- Aucune commande shell arbitraire n'est jamais acceptée.
- Les remédiations et les scénarios de chaos proviennent **exclusivement de catalogues prédéfinis**.
- Trois niveaux d'autorisation distincts : **découvert → surveillé → remédiation autorisée**. Le Chaos Lab exige un quatrième indicateur : **cible de laboratoire** (`is_chaos_target`).
- Avant toute opération : vérification des droits, de la cible, des préconditions et de la politique.
- Aucune opération ne cible l'hôte, les services système, les conteneurs de RecoverAI lui-même ou des conteneurs non autorisés.
- Une approbation ne permet **jamais** de contourner une précondition de sécurité.

---

# 5. Modules fonctionnels

## 5.1 Utilisateurs

CRUD des utilisateurs (Admin), attribution des rôles, activation et désactivation, modification du profil. Un Admin ne peut pas se désactiver lui-même ni retirer le dernier Admin.

## 5.2 Environnements

Development, Testing et Production *(créés par les seeds)*. Chaque environnement porte : une description, ses applications, ses seuils de détection, sa politique de remédiation et ses paramètres.

Politique par défaut :

| Risque de l'action | Development | Testing | Production |
|---|---|---|---|
| Faible | automatique | automatique | approbation |
| Moyen | automatique | approbation | approbation |
| Élevé | approbation | approbation | approbation Admin obligatoire |

## 5.3 Découverte Docker

Collecte, via l'API Docker : identifiant, nom, image, état, statut de santé, ports, labels, date de création, nombre de redémarrages, projet Compose (`com.docker.compose.project`) et service (`com.docker.compose.service`).

Workflow : scan → regroupement par projet Compose → comparaison avec l'existant → nouvelles applications en `PENDING` → validation par l'Admin → activation du monitoring → autorisation séparée de la remédiation.

**La découverte ne donne jamais le droit d'exécuter une action corrective.**

## 5.4 Collecte et observabilité

| Source | Signaux | Fréquence |
|---|---|---|
| API Docker (stats) | CPU %, mémoire (octets et % de la limite), réseau, I/O | 15 s (configurable de 5 à 60 s) |
| API Docker (état) | état, health, compteur de redémarrages, code de sortie, OOMKilled | 15 s |
| Health checks HTTP | disponibilité, code HTTP, latence | 15 s |
| Dépendances | connexion PostgreSQL / Redis réussie, temps de connexion | 15 s |
| Logs Docker | compteurs de motifs : `ERROR`, `Exception`, `connection refused`, `timeout`, `OOM`, `5xx` | fenêtre glissante |

Les données manquantes et les erreurs de collecte sont enregistrées explicitement (`collection_status`) et ne sont jamais remplacées silencieusement par zéro.

## 5.5 Détection des anomalies (C1)

La détection est **hybride**. Chaque détecteur produit un score, et la décision finale est expliquée.

### 5.5.1 Règles (faits certains)

Conteneur arrêté, code de sortie non nul, `OOMKilled`, health check Docker `unhealthy`, endpoint injoignable, dépendance injoignable, augmentation du compteur de redémarrages. Une règle déclenchée est un **fait observé**, pas une hypothèse.

### 5.5.2 Statistiques : z-score et z-score robuste

Pour chaque métrique `x` et chaque conteneur, sur une fenêtre glissante récente (30 à 60 min) :

- z-score classique : `z = (x − μ) / σ`
- **z-score robuste** (retenu par défaut, car peu sensible aux valeurs extrêmes) :
  `z_r = 0,6745 × (x − médiane) / MAD`, avec `MAD = médiane(|x − médiane|)`
- Lissage **EWMA** (moyenne mobile exponentielle) pour réduire le bruit.
- Une anomalie est signalée si `|z_r| > k` pendant `m` échantillons consécutifs (par défaut `k = 3`, `m = 2`). Ces deux valeurs sont **optimisées sur le jeu de validation**, jamais sur le jeu de test.

La baseline de chaque conteneur passe par trois états : **Collecting** (pas assez de données : aucune décision statistique), **Learning** (estimation en cours : alertes marquées « faible fiabilité ») et **Ready** (au moins N échantillons, N configurable, 240 par défaut soit 1 h).

### 5.5.3 Apprentissage non supervisé : Isolation Forest

- Entrée : le vecteur de caractéristiques multivariées de la fenêtre (section 5.7.1).
- Entraîné **uniquement sur des périodes normales** de l'application de laboratoire.
- Il détecte des combinaisons inhabituelles qu'aucun seuil isolé ne voit (par exemple une latence modérée **et** une mémoire en hausse lente).
- Le seuil de décision est choisi sur le jeu de validation pour maximiser le F1.

### 5.5.4 Fusion

```
anomalie = règle_déclenchée
           OU (z_robuste_anormal ET baseline Ready)
           OU (score_IsolationForest > seuil)
```

Chaque alerte enregistre le détecteur à l'origine de l'alerte, son score et les valeurs observées (preuves).

## 5.6 Alertes et incidents

- **Regroupement** : les alertes d'une même application dans une fenêtre de 2 minutes sont rattachées au même incident ouvert, ce qui évite les doublons.
- En P1 : regroupement selon les dépendances entre applications (une panne PostgreSQL rattache les alertes de l'API qui en dépend).
- Le regroupement est présenté comme une **hypothèse**, pas comme une preuve de causalité.

Cycle de vie : `Detected → Investigating → Awaiting Approval → Remediating → Verifying Recovery → Resolved → Closed`, avec `Reopened` possible. Chaque transition est horodatée (timeline), attribuable à un utilisateur et commentable.

## 5.7 Diagnostic des causes par apprentissage supervisé (C2)

### 5.7.1 Caractéristiques (features)

Calculées sur une fenêtre de 2 minutes avant et autour de l'alerte, par conteneur :

| Famille | Exemples |
|---|---|
| Ressources | CPU moyenne / max / pente, mémoire moyenne / pente / % de la limite |
| Stabilité | delta de redémarrages, code de sortie, OOMKilled, état |
| Service | taux d'erreurs HTTP 5xx, latence p95, taux d'échec du health check |
| Dépendances | échec de connexion PostgreSQL, échec de connexion Redis |
| Logs | compteurs de motifs (`connection refused`, `timeout`, `OOM`, `Exception`) |
| Statistiques | z-score robuste de chaque métrique principale |

### 5.7.2 Classes de causes (taxonomie)

| Classe | Description | Scénario de chaos correspondant |
|---|---|---|
| `NORMAL` | aucun incident | périodes de charge normale |
| `CONTAINER_CRASH` | arrêt brutal du processus | `kill` du conteneur de lab |
| `RESTART_LOOP` | redémarrages répétés | crash au démarrage via variable de lab |
| `MEMORY_EXHAUSTION` | fuite mémoire / OOM | endpoint de lab qui alloue de la mémoire |
| `CPU_SATURATION` | saturation CPU | endpoint de lab qui consomme du CPU |
| `DEPENDENCY_DB_DOWN` | PostgreSQL indisponible | arrêt du conteneur PostgreSQL de lab |
| `DEPENDENCY_CACHE_DOWN` | Redis indisponible | arrêt du conteneur Redis de lab |
| `APP_ERROR_5XX` | erreurs applicatives | endpoint de lab renvoyant des 500 |
| `LATENCY_DEGRADATION` | lenteur | délai artificiel injecté dans l'API de lab |

### 5.7.3 Modèles

- **Baseline** : arbre de décision à règles métier écrites à la main (sert de point de comparaison).
- **Modèle principal** : **Random Forest** (scikit-learn), avec des classes pondérées pour compenser le déséquilibre.
- **Alternative évaluée** : Gradient Boosting (`HistGradientBoostingClassifier`).
- **Calibration** de la confiance par `CalibratedClassifierCV` (méthode isotonique ou sigmoïde), mesurée par le **score de Brier** et une courbe de fiabilité. Après calibration, on peut dire « confiance 0,8 » de façon défendable.

### 5.7.4 Ce qu'affiche chaque diagnostic

- Cause probable et **confiance calibrée**.
- Causes alternatives classées (top 3, avec leur confiance).
- **Preuves** : règles déclenchées, métriques avec leur z-score, extraits de logs correspondants.
- **Caractéristiques les plus influentes** (importance par permutation globale, et écart à la normale des features pour cet incident).
- Version du modèle utilisée et horodatage.
- Si la confiance est sous un seuil (0,5 par défaut) : la mention **« Cause incertaine — investigation manuelle recommandée »**.

## 5.8 Recommandations

Chaque action du catalogue déclare les causes avec lesquelles elle est compatible. Le classement combine :

1. la compatibilité avec la cause probable, pondérée par la confiance du diagnostic ;
2. le **taux de réussite historique**, estimé par une loi Beta (lissage bayésien : `(succès + 1) / (essais + 2)`), ce qui évite de surestimer une action testée deux fois ;
3. le niveau de risque et l'impact sur les dépendances ;
4. le temps moyen de rétablissement observé.

Chaque recommandation explique pourquoi elle est proposée. **Aucune action ne peut provenir d'ailleurs que du catalogue.**

Règle métier importante : si la cause est `DEPENDENCY_*_DOWN`, redémarrer l'API **n'est pas** recommandé en premier ; l'action proposée vise la dépendance, si elle est autorisée.

## 5.9 Approbations

Workflow : proposition → vérification des préconditions → niveau de risque → application de la politique de l'environnement → exécution automatique ou demande d'approbation → décision de l'Admin → **nouvelle vérification des préconditions** → exécution → audit.

## 5.10 Remédiation

Catalogue initial : redémarrer un conteneur autorisé, démarrer un conteneur arrêté autorisé, arrêter un conteneur autorisé, relancer un health check, vérifier la connectivité d'une dépendance, et une séquence simple d'actions prédéfinies.

Chaque action a : un identifiant, une description, un niveau de risque, ses préconditions, des paramètres validés, un timeout, un nombre maximal de tentatives, et ses causes compatibles. Chaque exécution enregistre : son résultat, ses logs, son horodatage et son origine (utilisateur ou politique).

Les séquences s'exécutent étape par étape. Au premier échec, la séquence s'interrompt et l'étape fautive est enregistrée.

## 5.11 Vérification du rétablissement

Une action exécutée ne signifie pas que le service est rétabli. Critères vérifiés pendant une fenêtre d'observation (60 s par défaut) : état du conteneur, health check Docker, disponibilité HTTP, dépendances joignables, métriques revenues dans la normale (z-score robuste), absence de nouvelles erreurs critiques dans les logs.

Statuts : `ACTION_REQUESTED`, `ACTION_APPROVED`, `ACTION_EXECUTED`, `TECHNICAL_SUCCESS`, `SERVICE_RECOVERED`, `RECOVERY_FAILED`.

## 5.12 Module ML et boucle d'apprentissage (C4)

### 5.12.1 Versions de modèle

Chaque modèle entraîné est enregistré avec : son type, ses hyperparamètres, le jeu de données utilisé (et son empreinte), ses métriques sur validation et sur test, la date et l'auteur, le chemin de l'artefact et son statut (`CANDIDATE`, `CHAMPION`, `RETIRED`).

### 5.12.2 Boucle d'apprentissage contrôlée *(P1)*

1. L'Admin **confirme ou corrige** la cause d'un incident résolu. Cette information devient une nouvelle étiquette.
2. Un réentraînement est déclenché (manuellement, ou planifié par Celery Beat).
3. Le nouveau modèle (challenger) est évalué sur le **même jeu de test figé** que le champion.
4. Il n'est **promu** que si son macro-F1 dépasse celui du champion sans dégrader le rappel de la détection. Sinon, il est conservé comme `CANDIDATE`, avec ses métriques.
5. Toute promotion est auditée et réversible (retour au champion précédent).

C'est un apprentissage **réel, mesuré et contrôlé**, pas un apprentissage autonome invérifiable.

## 5.13 Chaos Lab et application de laboratoire (C3)

### 5.13.1 Application de laboratoire

Un projet Compose séparé, `recoverai-lab`, livré avec RecoverAI :

- `lab-api` : petite API FastAPI avec des endpoints métier, et des **endpoints de panne activables uniquement avec un jeton de lab** (allocation mémoire, boucle CPU, délai, erreurs 500, crash au démarrage) ;
- `lab-db` (PostgreSQL) et `lab-cache` (Redis), dont `lab-api` dépend ;
- `lab-load` : générateur de trafic **réaliste et variable** (pics, creux, bruit aléatoire), pour que les périodes « normales » ne soient pas artificiellement plates.

### 5.13.2 Scénarios

Chaque scénario précise : sa cible (obligatoirement `is_chaos_target`), sa classe de cause (l'étiquette), sa durée, son intensité (tirée aléatoirement dans des bornes), ses préconditions et sa procédure d'arrêt garantie.

Chaque exécution (`ChaosRun`) enregistre `fault_start`, `fault_end`, la classe et les paramètres. **C'est la vérité terrain.**

### 5.13.3 Mesures par exécution

Temps de détection (MTTD), temps de diagnostic, cause prédite comparée à la cause réelle, action choisie, temps de rétablissement (MTTR), et succès ou échec de la remédiation.

**Règle absolue** : un scénario ne peut cibler qu'un conteneur marqué `is_chaos_target`, appartenant au projet `recoverai-lab`.

## 5.14 Audit

Toute action sensible est tracée : connexion, validation, changement de politique, approbation ou refus, remédiation, scénario de chaos, entraînement, promotion de modèle, correction de diagnostic. Le journal d'audit n'est consultable que par l'Admin et n'est jamais modifiable.

## 5.15 Dashboard et page « Performance des modèles »

- **Dashboard opérationnel** : applications et état, incidents ouverts, timeline, remédiations en cours.
- **Page Performance** : version du champion, précision / rappel / F1 de la détection, macro-F1 et **matrice de confusion** du diagnostic, courbe de fiabilité, MTTD / MTTR moyens, comparaison avec les baselines, historique des versions.

---

# 6. Modèle de données

## 6.1 Entités

**Existantes (lots 1.2 à 1.4) :** `Role`, `User`, `Environment`, `Application`, `Container`.

**À ajouter :**

| Domaine | Entités |
|---|---|
| Collecte | `MetricSample`, `HealthCheckResult`, `LogSignal` |
| Détection | `DetectionRule`, `Baseline`, `Alert` |
| Incidents | `Incident`, `IncidentEvent`, `IncidentComment` |
| Diagnostic | `Diagnosis`, `DiagnosisEvidence`, `DiagnosisFeedback` |
| Remédiation | `RemediationAction`, `RemediationPolicy`, `RemediationExecution`, `RemediationStep`, `Approval`, `RecoveryVerification` |
| Chaos | `ChaosScenario`, `ChaosRun` |
| ML / évaluation | `FeatureVector`, `Dataset`, `ModelVersion`, `Prediction`, `EvaluationReport` |
| Transverse | `AuditLog` |

Ajout sur `Container` : `is_chaos_target` (booléen, `False` par défaut).

## 6.2 Stockage des métriques

Les métriques sont stockées dans PostgreSQL (`MetricSample`), avec une **rétention de 7 jours** (purge planifiée), et des index sur `(container_id, collected_at)`.

Ordre de grandeur : 10 conteneurs × 5 760 échantillons par jour × 7 jours ≈ 400 000 lignes. C'est largement supportable, et ça évite d'ajouter Prometheus au P0.

Les `FeatureVector` liés à un `ChaosRun` ou à un `Dataset` ne sont **jamais purgés** : ils constituent le corpus d'apprentissage.

---

# 7. Protocole expérimental et évaluation (cœur scientifique)

## 7.1 Hypothèses

| # | Hypothèse | Critère de validation |
|---|---|---|
| H1 | La détection hybride fait mieux que les seuils statiques | F1 hybride − F1 seuils ≥ 0,10, avec un taux de fausses alertes ≤ 1 par heure de fonctionnement normal |
| H2 | Le classifieur supervisé identifie correctement la cause | macro-F1 ≥ 0,80 sur le jeu de test ; aucune classe avec un rappel < 0,60 |
| H3 | La confiance affichée est fiable | score de Brier du modèle calibré inférieur à celui du modèle non calibré |
| H4 | RecoverAI réduit le temps de rétablissement | MTTR médian réduit d'au moins 40 % par rapport à la baseline B0 sur les pannes `DEPENDENCY_*` et `MEMORY_EXHAUSTION` |
| H5 | La boucle d'apprentissage améliore le modèle | macro-F1 du champion après réentraînement ≥ macro-F1 initial (P1) |

Ces valeurs sont des **objectifs**. Les résultats obtenus, y compris un échec, sont rapportés tels quels et analysés.

## 7.2 Baselines de comparaison

| Code | Détection | Diagnostic | Remédiation |
|---|---|---|---|
| B0 | aucune (Docker `restart: always`) | aucun | redémarrage aveugle |
| B1 | seuils statiques (CPU > 90 %, RAM > 90 %, HTTP ≠ 200) | règles écrites à la main | catalogue |
| B2 | z-score robuste seul | règles écrites à la main | catalogue |
| B3 | Isolation Forest seul | Random Forest | catalogue |
| **RecoverAI** | **hybride** | **Random Forest calibré** | **catalogue + taux de réussite bayésien** |

Une **ablation** est réalisée en retirant tour à tour chaque détecteur du modèle hybride, pour mesurer sa contribution.

## 7.3 Construction du jeu de données

- **Au moins 30 exécutions par classe de panne** (8 classes, soit au moins 240 pannes), avec intensité, durée et heure de déclenchement tirées aléatoirement.
- **Au moins 24 heures cumulées de fonctionnement normal**, avec le générateur de charge variable.
- Graine aléatoire fixée et enregistrée pour chaque campagne.
- Le jeu de données est exporté (CSV ou Parquet), accompagné de son empreinte SHA-256 et de la version du code utilisée.

## 7.4 Découpage sans fuite de données

- Le découpage se fait **par exécution de chaos** (`ChaosRun`), jamais par échantillon : les fenêtres d'une même panne ne peuvent pas se retrouver à la fois en entraînement et en test.
- Répartition : **60 % entraînement / 20 % validation / 20 % test**, stratifiée par classe.
- Validation croisée sur l'entraînement avec `StratifiedGroupKFold` (5 plis, groupes = exécutions).
- Le **jeu de test est figé** une fois pour toutes. Il ne sert qu'aux mesures finales et aux comparaisons champion / challenger.
- **Test de généralisation** : une campagne supplémentaire avec des intensités hors des bornes d'entraînement.

## 7.5 Métriques

### Détection (évaluation par événement)

- **Vrai positif** : une alerte émise entre `fault_start` et `fault_end + 60 s`.
- **Faux positif** : une alerte émise hors de toute fenêtre de panne.
- **Faux négatif** : une panne sans aucune alerte.
- Précision = VP / (VP + FP) ; Rappel = VP / (VP + FN) ; **F1** = 2 × P × R / (P + R).
- Fausses alertes par heure de fonctionnement normal.
- **PR-AUC** pour les détecteurs à score (z-score, Isolation Forest).
- **MTTD** : délai moyen et médian entre `fault_start` et la première alerte.

### Diagnostic (classification)

- Précision, rappel et F1 **par classe**, **macro-F1** (métrique principale) et F1 pondéré.
- **Matrice de confusion** normalisée.
- Exactitude top-1 et top-3.
- **Score de Brier** et courbe de fiabilité (calibration).

### Remédiation et rétablissement

- Taux de `SERVICE_RECOVERED` par classe de panne.
- **MTTR** = `fault_start` → `SERVICE_RECOVERED`. Les incidents non rétablis sont **exclus** du MTTR et comptés à part.
- Exactitude top-1 de la recommandation par rapport à l'action de référence du scénario.

## 7.6 Restitution

Un **rapport d'évaluation** est généré automatiquement (`EvaluationReport`) et affiché dans la page Performance. Il contient : les tableaux comparatifs des baselines, les matrices de confusion, les courbes PR et de fiabilité, les intervalles de confiance à 95 % (bootstrap sur les exécutions), et l'analyse des erreurs (quelles classes sont confondues, et pourquoi).

---

# 8. API REST

Toutes les routes métier sont sous `/api/v1`. Les endpoints ne sont créés qu'avec la fonctionnalité correspondante.

| Domaine | Endpoints principaux |
|---|---|
| Auth *(fait)* | `POST /auth/login`, `POST /auth/logout`, `GET /auth/me` |
| Utilisateurs | `GET/POST /users`, `GET/PATCH/DELETE /users/{id}` |
| Environnements | `GET /environments`, `GET/PATCH /environments/{id}` |
| Découverte | `POST /discovery/scan`, `GET /discovery/pending`, `POST /discovery/{id}/validate`, `POST /discovery/{id}/reject` |
| Infrastructure | `GET /infrastructure/applications`, `GET /infrastructure/containers`, `PATCH /infrastructure/containers/{id}` (drapeaux d'autorisation) |
| Monitoring | `GET /monitoring/overview`, `GET /monitoring/containers/{id}/metrics` |
| Alertes / incidents | `GET /alerts`, `GET /incidents`, `GET/PATCH /incidents/{id}`, `POST /incidents/{id}/comments`, `POST /incidents/{id}/resolve`, `POST /incidents/{id}/reopen` |
| Diagnostic | `POST /incidents/{id}/diagnose`, `GET /incidents/{id}/diagnosis`, `POST /incidents/{id}/diagnosis/feedback` |
| Recommandations | `GET /incidents/{id}/recommendations` |
| Approbations / remédiation | `GET /approvals`, `POST /approvals/{id}/approve`, `POST /approvals/{id}/reject`, `POST /remediations`, `GET /remediations/{id}`, `GET /remediations/{id}/verification` |
| Chaos | `GET /chaos/scenarios`, `POST /chaos/runs`, `GET /chaos/runs`, `POST /chaos/campaigns` |
| ML | `GET /ml/models`, `POST /ml/train`, `GET /ml/models/{id}`, `POST /ml/models/{id}/promote` |
| Évaluation | `GET /evaluation/reports`, `GET /evaluation/reports/{id}`, `POST /evaluation/run` |
| Audit | `GET /audit-logs` |

La pagination est obligatoire sur les listes.

---

# 9. Traitement asynchrone

Tâches Celery : découverte, collecte (Beat, toutes les 15 s), calcul des features et détection, diagnostic, remédiation, vérification, campagnes de chaos, entraînement et évaluation, purge de rétention.

Chaque tâche sensible a : un timeout, un nombre limité de retries, une gestion des erreurs, un identifiant de suivi et, si nécessaire, de l'idempotence. **Aucun traitement lourd (entraînement, campagne de chaos) n'est fait dans un endpoint HTTP.**

---

# 10. Exigences non fonctionnelles

- **Performance** : la collecte de 10 conteneurs toutes les 15 s consomme moins de 10 % d'un cœur CPU ; un diagnostic prend moins de 2 s ; l'interface reste fluide.
- **Fiabilité** : timeouts, retries limités, données persistantes, migrations contrôlées.
- **Sécurité** : authentification obligatoire, RBAC, validation des entrées, protection des opérations Docker, audit, aucun secret dans Git.
- **Reproductibilité** : graines fixées ; jeux de données, versions de modèle et code tous versionnés ; `make evaluate` (ou un script équivalent) régénère le rapport d'évaluation.
- **Maintenabilité** : code modulaire, tests automatisés, documentation, pas de duplication.
- **Qualité** : couverture de tests ≥ 70 % sur les modules `detection`, `diagnosis`, `remediation` et `ml` ; CI GitHub Actions sur chaque Pull Request.

---

# 11. Scénario de démonstration (soutenance)

1. L'Admin se connecte. Le dashboard affiche `recoverai-lab`, découverte et en attente de validation.
2. Il valide l'application, active le monitoring, autorise la remédiation et marque les conteneurs comme cibles de laboratoire.
3. La collecte démarre. La baseline passe de **Collecting** à **Ready**.
4. L'Admin lance le scénario **« PostgreSQL de lab indisponible »**.
5. Des alertes apparaissent : dépendance injoignable (règle), hausse des 5xx de `lab-api` (z-score), Isolation Forest. Elles sont **regroupées en un seul incident**.
6. Le diagnostic affiche **`DEPENDENCY_DB_DOWN` — confiance 0,91**, avec les preuves : échecs de connexion, logs `connection refused`, z-score des 5xx. **Alternative** : `APP_ERROR_5XX` à 0,06.
7. Les recommandations proposent d'abord **« démarrer `lab-db` »**, et non un redémarrage de l'API, avec un taux de réussite historique de 29/30.
8. L'environnement étant Production, l'action exige une approbation. L'Admin approuve.
9. Les préconditions sont revérifiées, puis l'action est exécutée.
10. La vérification confirme `SERVICE_RECOVERED` (health check, 5xx revenus à la normale, dépendance joignable). L'incident passe en `Resolved`.
11. Comparaison en direct avec **B0** : avec `restart: always` seul, l'API redémarre en boucle sans jamais se rétablir.
12. **Page Performance** : matrice de confusion, F1 de détection face aux baselines, MTTR, calibration.
13. *(P1)* L'Admin confirme le diagnostic. Le réentraînement produit un challenger, qui est comparé au champion sur le jeu de test.

Ce scénario fonctionne entièrement en local, sans service cloud ni API IA externe.

---

# 12. Planning et lots

Les lots sont autonomes et limités ; chacun est validé par un humain avant le suivant. ✅ = réalisé.

| Semaine | Lots | Livrable vérifiable |
|---|---|---|
| S1 ✅ | 1.1 Base technique · 1.2 Modèles et migration · 1.3 Auth JWT/Argon2/RBAC · 1.4 Stabilisation | Stack Compose démarre, connexion Admin, 40 tests |
| S2 | 2.1 Utilisateurs et environnements · 2.2 Intégration Docker et découverte · 2.3 Validation Admin et drapeaux d'autorisation | Le lab est découvert puis validé depuis l'API |
| S3 | 3.1 Application de lab et générateur de charge · 3.2 Collecte Celery (métriques, health, dépendances, logs) · 3.3 Chaos Lab (scénarios, `ChaosRun`) | Pannes injectables et étiquetées, données collectées |
| S4 | 4.1 Règles + z-score robuste + baselines · 4.2 Alertes et incidents · 4.3 Features et export du jeu de données · lancement de la 1ʳᵉ campagne de données | Incident créé automatiquement ; jeu de données v1 |
| S5 | 5.1 Isolation Forest et fusion · 5.2 Classifieur de causes, calibration, versions de modèle · 5.3 Module d'évaluation (métriques, rapport) | Premiers F1 / macro-F1 mesurés face aux baselines |
| S6 | 6.1 Catalogue, recommandations, politiques · 6.2 Approbations et remédiation · 6.3 Vérification du rétablissement et audit | Scénario de bout en bout via l'API, MTTR mesuré |
| S7 | 7.1 Frontend : dashboard, incidents, approbations · 7.2 Frontend : page Performance · 7.3 *(P1)* Retours de l'Admin et champion / challenger | Démonstration complète dans l'interface |
| S8 | Campagne d'évaluation finale, analyse des erreurs, corrections, CI, documentation, répétition de la soutenance | Rapport d'évaluation final et démonstration répétée |

En cas de retard, l'ordre de sacrifice est : P1 d'abord, puis l'alternative Gradient Boosting, puis le test de généralisation. **Le scénario de démonstration et l'évaluation H1 / H2 ne sont jamais sacrifiés.**

---

# 13. Règles pour l'agent de développement

1. Lire ce cahier des charges et l'état réel du dépôt avant toute modification.
2. Ne jamais supposer qu'un fichier ou une fonctionnalité n'existe pas.
3. Ne pas remplacer l'architecture validée ; ne pas réécrire un fichier entier quand une petite modification suffit.
4. N'ajouter une dépendance qu'avec une justification (scikit-learn, NumPy, pandas et joblib sont prévus).
5. Ne pas ajouter de fonctionnalités non demandées ; pas de microservices ; pas d'API IA payante.
6. Ne jamais exposer de secrets ; ne jamais exécuter de commande Docker arbitraire ; ne jamais cibler un conteneur non autorisé.
7. Ne pas supprimer de volumes ou de données ; pas de migration destructive sans validation.
8. **Ne jamais évaluer un modèle sur des données utilisées pour son entraînement ou le réglage de ses seuils.**
9. **Ne jamais annoncer une métrique qui n'a pas été produite par le protocole de la section 7.**
10. Git : `main` stable, `develop` intégration, `feature/*`, `fix/*`, `docs/*`. Toute Pull Request vise **`develop`**. Jamais de push direct sur `main`, jamais de force-push.
11. Ne pas déclarer une fonctionnalité terminée sans preuve de test.

Compte rendu de chaque lot : fichiers créés et modifiés, fonctionnalités réalisées, tests exécutés et résultats, problèmes restants, prochaine étape recommandée.

---

# 14. Critères d'acceptation

**Fonctionnels**

- L'application démarre avec Docker Compose ; le frontend communique avec FastAPI.
- L'authentification et les rôles sont réellement appliqués.
- La découverte fonctionne et l'Admin valide les applications.
- Les métriques sont collectées ; les pannes du Chaos Lab sont injectées et étiquetées.
- Les anomalies sont détectées et regroupées en incidents.
- Chaque incident a un diagnostic explicable avec une confiance calibrée.
- Les recommandations proviennent du catalogue ; les actions sensibles exigent une approbation ; les préconditions sont revérifiées.
- Le rétablissement est vérifié indépendamment de l'exécution ; tout est audité.
- Le scénario de démonstration fonctionne de bout en bout.

**Scientifiques**

- Un jeu de données reproductible et versionné existe (section 7.3).
- Le rapport d'évaluation présente la précision, le rappel, le F1, la PR-AUC, la matrice de confusion, le macro-F1, le score de Brier, le MTTD et le MTTR, comparés aux baselines B0 à B3.
- Les hypothèses H1 à H4 sont testées, et leur résultat (validé ou non) est discuté honnêtement.

**Qualité**

- Les tests critiques passent en CI ; la couverture cible est atteinte sur les modules d'intelligence.

Une fonctionnalité partiellement développée n'est jamais présentée comme entièrement opérationnelle.

---

**Objectif final :** livrer un RecoverAI fonctionnel, sécurisé, démontrable, **et dont l'intelligence est prouvée par des mesures** : défendable devant un jury d'ingénieurs dans un délai de deux mois.

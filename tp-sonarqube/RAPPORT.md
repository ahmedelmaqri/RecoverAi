# Rapport — TP SAST avec SonarQube (Jenkins)

**Étudiant :** Ahmed Elmaqri
**Branche :** `SonarQubePipeLine-ElmaqriAhmed`
**Projet analysé :** `sonar-demo/` — *VulnApp*, petite application Java 21 / JavaScript
contenant des vulnérabilités **volontaires** (injection SQL, XSS, injection de commande, mauvaises pratiques).

## 1. Objectif

Mettre en place une analyse de sécurité statique (**SAST**) avec **SonarQube** lancé via **Docker**,
et l'intégrer à un pipeline CI **Jenkins** qui compile, teste, analyse, puis applique une **Quality Gate**.

## 2. Environnement

| Élément | Version / valeur |
|---|---|
| SonarQube | Community Build 26.12 (image Docker `sonarqube:community`, port 9000) |
| Jenkins | 2.580.3 LTS en local (`http://localhost:8080`) |
| Build | Maven 3.9, JDK 21 (Corretto), JUnit 5, JaCoCo, H2 (tests) |
| Scanner | `sonar-maven-plugin` 5.0 (`mvn sonar:sonar`) |

Lancement de SonarQube :

```bash
docker run -d --name sonarqube-tp -p 9000:9000 \
  -v sonarqube_tp_data:/opt/sonarqube/data \
  -v sonarqube_tp_ext:/opt/sonarqube/extensions \
  sonarqube:community
```

Configuration :

1. Changement du mot de passe `admin/admin` par défaut.
2. Génération d'un **jeton d'analyse global** (`My Account → Security`), enregistré dans Jenkins
   comme credential *Secret text* d'ID `sonar-token` (jamais écrit dans le dépôt).
3. Création d'une Quality Gate **TP-SAST** (définie par défaut). Elle garde les conditions standard
   sur le *nouveau code* (aucun nouveau problème, couverture ≥ 80 %, duplication ≤ 3 %, hotspots revus)
   et ajoute ces conditions sur **tout le code** :

| Condition | Seuil d'échec |
|---|---|
| Vulnérabilités | > 0 |
| Security Rating | pire que A |
| Security Hotspots revus | < 100 % |
| Problèmes bloquants | > 0 |

> La gate par défaut « Sonar way » ne contrôle que le *nouveau code* : à la première analyse elle
> passe toujours. La gate TP-SAST rend le contrôle de sécurité effectif dès la première analyse.

## 3. Vulnérabilités introduites volontairement

| Fichier | Vulnérabilité | CWE |
|---|---|---|
| `UserDao.findByName` / `login` | Injection SQL (concaténation dans `Statement`) | CWE-89 |
| `UserDao` | Identifiants de base codés en dur | CWE-798 |
| `HtmlRenderer.renderComment` / `renderSearch` | XSS (HTML sans échappement) | CWE-79 |
| `SecurityUtils.hashPassword` | Hachage faible MD5 | CWE-328 |
| `SecurityUtils.resetToken` | `java.util.Random` pour un jeton | CWE-338 |
| `SecurityUtils.ping` | Injection de commande OS | CWE-78 |
| `SecurityUtils.isAdmin` | Comparaison de chaînes avec `==` | CWE-597 |
| `web/app.js` | XSS DOM (`innerHTML`), `eval`, secret en dur, redirection ouverte | CWE-79/95/601 |

Les tests JUnit **prouvent** l'exploitabilité : la charge `x' OR '1'='1` renvoie toute la table
et `alice' --` contourne l'authentification, alors que la version corrigée (`PreparedStatement`)
bloque l'attaque.

## 4. Pipeline Jenkins

| Étape | Rôle |
|---|---|
| Checkout | Récupère la branche |
| Build | `mvn clean compile` (le projet compile sans erreur) |
| Tests unitaires | `mvn test` — 5 tests, rapport JUnit + couverture JaCoCo |
| Analyse SAST SonarQube | `mvn sonar:sonar` avec le jeton injecté par `withCredentials` |
| Quality Gate | Attend la fin du traitement (`ceTaskUrl`), lit le statut via l'API web, marque le build **UNSTABLE** si la gate échoue |
| post | Notification Slack (`#jenkins-ci`) avec le statut de la gate et le nombre de vulnérabilités |

Choix : le build est marqué **instable** (et non cassé) pour un projet volontairement vulnérable,
afin de garder les rapports. En conditions réelles, on remplacerait `unstable` par `error` pour
**bloquer** la livraison.

## 5. Résultats (build #3)

- Compilation : **OK** — Tests : **5/5** — Couverture : **70 %**
- Quality Gate TP-SAST : **FAILED** (Security Rating **D**, **5 vulnérabilités**)
- Build Jenkins : **UNSTABLE** (attendu)

Problèmes détectés par SonarQube :

| Règle | Gravité | Emplacement | Constat |
|---|---|---|---|
| java:S2077 | Majeure | `UserDao.java` l. 38 et 51 | Requête SQL formatée dynamiquement (injection SQL) |
| java:S4790 | Critique | `SecurityUtils.java` l. 21 | Algorithme de hachage faible (MD5) |
| java:S2245 | Majeure | `SecurityUtils.java` l. 27 | Générateur pseudo-aléatoire non sûr |
| javascript:S1523 | Critique | `app.js` l. 12 | Exécution de code dynamique (`eval`) |
| java:S2119 | Bug | `SecurityUtils.java` l. 27 | `Random` recréé à chaque appel |
| java:S4973 | Bug | `SecurityUtils.java` l. 39 | Chaînes comparées avec `==` |

## 6. Analyse critique

- **Détecté** : injection SQL, crypto faible, aléatoire non sûr, `eval`, comparaison `==`.
- **Non détecté** par l'édition Community : XSS Java (concaténation HTML), injection de commande,
  XSS DOM `innerHTML`, secrets en dur. Ces failles demandent l'**analyse de flux (taint analysis)**,
  réservée aux éditions Developer et supérieures, ou d'autres règles.
- Conclusion : un SAST ne remplace pas la revue de code ni les tests de sécurité ; il faut le combiner
  avec d'autres outils (détection de secrets type Gitleaks, DAST type OWASP ZAP, SCA des dépendances).

## 7. Corrections recommandées

| Vulnérabilité | Correction |
|---|---|
| Injection SQL | `PreparedStatement` paramétré (déjà montré dans `findByNameSafe`) |
| XSS | Échapper les sorties (`renderCommentSafe`), `textContent` au lieu de `innerHTML` côté JS |
| MD5 | `BCrypt` / `Argon2` pour les mots de passe |
| `Random` | `SecureRandom` |
| Commande OS | Liste blanche + `ProcessBuilder` avec arguments séparés |
| Secrets en dur | Variables d'environnement / gestionnaire de secrets |
| `eval` | Supprimer ; parser l'expression explicitement |

## 8. Difficultés rencontrées

- **API des hotspots** : le jeton d'analyse n'a pas le droit *Browse* sur les hotspots (HTTP 400/403) ;
  le pipeline compte donc les vulnérabilités et le total des problèmes via `api/issues/search`.
- **Quality Gate toujours « OK »** à la première analyse avec « Sonar way » (nouveau code seulement) :
  résolu par la gate TP-SAST sur l'ensemble du code.
- **Webhook SonarQube → Jenkins** inutile : la Quality Gate est interrogée directement par l'API
  (`api/ce/task` puis `api/qualitygates/project_status`), ce qui évite d'exposer Jenkins au conteneur.
- **Protection des secrets GitHub** : la fausse clé de démonstration au format Stripe (`sk_live_…`)
  a été bloquée au push par *GitHub Push Protection*. Elle a été remplacée par une valeur neutre
  (`DEMO-API-KEY-…`) : preuve qu'un contrôle de secrets en amont complète utilement le SAST.

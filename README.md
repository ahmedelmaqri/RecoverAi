# TP SAST — SonarQube (Docker) intégré à un pipeline Jenkins

**Étudiant :** Ahmed Elmaqri — **Branche :** `SonarQubePipeLine-ElmaqriAhmed`

Analyse de sécurité statique d'un projet **volontairement vulnérable** (`sonar-demo/`, *VulnApp* :
injection SQL, XSS, injection de commande, crypto faible, mauvaises pratiques) avec **SonarQube**
lancé dans **Docker**, intégrée à un pipeline **Jenkins** ([`Jenkinsfile`](Jenkinsfile)).

📄 Rapport : [tp-sonarqube/RAPPORT.md](tp-sonarqube/RAPPORT.md)

> ⚠️ Le code de `sonar-demo/` contient des failles **intentionnelles** à des fins pédagogiques.
> Ne pas le déployer.

## Démarrage rapide

```bash
# 1. SonarQube via Docker
docker run -d --name sonarqube-tp -p 9000:9000 sonarqube:community

# 2. Compilation et tests du projet
cd sonar-demo
mvn clean verify

# 3. Analyse manuelle (optionnelle, hors Jenkins)
mvn sonar:sonar -Dsonar.host.url=http://localhost:9000 -Dsonar.token=<jeton>
```

Dans Jenkins : credential *Secret text* `sonar-token`, puis un job *Pipeline script from SCM*
sur cette branche (script : `Jenkinsfile`).

## Pipeline

`Checkout` → `Build` (mvn compile) → `Tests unitaires` (JUnit + JaCoCo) → `Analyse SAST SonarQube`
→ `Quality Gate` (build **UNSTABLE** si la gate échoue) → notification Slack.

## Résultats

| Indicateur | Valeur |
|---|---|
| Compilation | ✅ OK |
| Tests | ✅ 5/5 — couverture 70 % |
| Quality Gate TP-SAST | ❌ Failed — Security Rating D |
| Vulnérabilités | 5 (injection SQL ×2, MD5, Random, `eval`) |
| Bugs | 2 |
| Build Jenkins | ⚠️ UNSTABLE (attendu pour un projet vulnérable) |

## Captures d'exécution

### Jenkins — Stage View
![Stage View](tp-sonarqube/captures/01-jenkins-stage-view.png)

### Jenkins — Build #3
![Build](tp-sonarqube/captures/02-jenkins-build.png)

### Jenkins — Console : analyse SonarQube
![Console analyse](tp-sonarqube/captures/03-jenkins-console-sonar.png)

### Jenkins — Console : Quality Gate en échec → UNSTABLE
![Console Quality Gate](tp-sonarqube/captures/04-jenkins-console-quality-gate.png)

### Jenkins — Tests unitaires
![Tests](tp-sonarqube/captures/05-jenkins-tests.png)

### SonarQube — Tableau de bord du projet (Quality Gate Failed)
![Dashboard SonarQube](tp-sonarqube/captures/06-sonar-dashboard.png)

### SonarQube — Liste des problèmes
![Issues](tp-sonarqube/captures/07-sonar-issues.png)

### SonarQube — Détail : injection SQL (java:S2077)
![Injection SQL](tp-sonarqube/captures/08-sonar-sql-injection.png)

### SonarQube — Quality Gate TP-SAST
![Quality Gate](tp-sonarqube/captures/09-sonar-quality-gate.png)

### Slack — notifications du pipeline SonarQube (`#jenkins-ci`)
![Slack](tp-sonarqube/captures/10-slack-notifications.png)

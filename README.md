# RecoverAI — TP Intégration Slack (Jenkins)

**Étudiant :** Ahmed Elmaqri — **Branche :** `SlackPipeLine-ElmaqriAhmed`

Pipeline Jenkins déclaratif ([`Jenkinsfile`](Jenkinsfile)) qui compile et teste le projet RecoverAI
(backend FastAPI + frontend React/Vite) et envoie l'état de chaque build sur le canal Slack `#jenkins-ci`.

📄 Rapport : [tp-slack/RAPPORT.md](tp-slack/RAPPORT.md)

## Étapes du pipeline

| Étape | Rôle |
|---|---|
| Checkout | Récupère le code et envoie « Démarrage » sur Slack |
| Backend — installation | Virtualenv + `pip install -e ".[dev]"` |
| Backend — compilation | `python -m compileall app` |
| Backend — tests | `pytest` (173 tests) + rapport JUnit |
| Frontend — build | `npm ci` + `npm run build` (TypeScript `tsc` + Vite) |
| post | Message Slack : ✅ succès / ⚠️ instable / ❌ échec |

## Lancer le pipeline

1. Jenkins avec les plugins **Pipeline**, **Git**, **Slack Notification**, **JUnit**, **Timestamper**.
2. Ajouter l'app Slack **Jenkins CI** au canal `#jenkins-ci` et créer dans Jenkins un credential
   *Secret text* d'ID `slack-token` contenant son Integration Token.
3. Créer un job *Pipeline script from SCM* sur cette branche (script : `Jenkinsfile`), puis **Lancer un build**.

## Captures d'exécution

### Tableau de bord Jenkins
![Tableau de bord](tp-slack/captures/01-dashboard.png)

### Stage View — toutes les étapes en succès
![Stage View](tp-slack/captures/02-stage-view.png)

### Build #5 — SUCCESS
![Build 5](tp-slack/captures/03-build-5.png)

### Slack — notifications reçues dans `#jenkins-ci`
![Slack](tp-slack/captures/04-slack-jenkins-ci.png)

### Console — envoi Slack et `Finished: SUCCESS`
![Console](tp-slack/captures/05-console-fin.png)

### Résultats des tests — 173/173
![Tests](tp-slack/captures/06-tests.png)

### Credential Slack (le jeton reste dans Jenkins, jamais dans le dépôt)
![Credential](tp-slack/captures/07-credential-slack.png)

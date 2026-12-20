# Rapport — TP Intégration Slack (Jenkins)

**Étudiant :** Ahmed Elmaqri
**Projet :** RecoverAI (backend FastAPI + frontend React/Vite)
**Branche :** `SlackPipeLine-ElmaqriAhmed`

## 1. Objectif

Mettre en place un pipeline Jenkins déclaratif (`Jenkinsfile`) qui compile et teste le projet
RecoverAI, et qui notifie automatiquement un canal Slack de l'état de chaque exécution
(démarrage, succès, échec, instabilité).

## 2. Environnement

| Élément | Version / valeur |
|---|---|
| Jenkins | 2.580.3 LTS (`jenkins.war`, exécuté en local sur `http://localhost:8080`) |
| Java | OpenJDK Corretto 21 |
| Plugins | Pipeline, Git, Slack Notification, JUnit, Timestamper, Pipeline Stage View |
| Agent | Windows 11 (étapes `bat`) — le Jenkinsfile gère aussi Linux (`sh`) |
| Python / Node.js | Python 3.13, Node.js (npm) |
| Slack | App Slack avec un bot (scope `chat:write`), canal `#jenkins-ci` |

## 3. Configuration de Slack

1. Création d'une application sur <https://api.slack.com/apps> (« From scratch »).
2. Ajout du scope **Bot Token** `chat:write`, puis installation de l'app dans l'espace de travail.
3. Récupération du **Bot User OAuth Token** (`xoxb-…`).
4. Création du canal `#jenkins-ci` et invitation du bot (`/invite @<nom-du-bot>`).

## 4. Configuration de Jenkins

1. Installation des plugins listés ci-dessus.
2. Ajout d'un credential de type **Secret text**, identifiant `slack-token`, contenant le jeton du bot.
   Le jeton n'apparaît jamais dans le code : le Jenkinsfile ne référence que l'identifiant.
3. Création d'un job **Pipeline** « RecoverAI-SlackPipeline » de type *Pipeline script from SCM*
   (Git, branche `SlackPipeLine-ElmaqriAhmed`, script `Jenkinsfile`).

## 5. Description du pipeline

| Étape | Rôle |
|---|---|
| Checkout | Récupère le code, calcule le hash court du commit, envoie « Démarrage » sur Slack |
| Backend — installation | Crée un virtualenv et installe le backend avec ses dépendances de test |
| Backend — compilation | `python -m compileall` : échoue à la moindre erreur de syntaxe |
| Backend — tests | `pytest` (base SQLite en mémoire) + publication du rapport JUnit |
| Frontend — build | `npm ci` puis `npm run build` (compilation TypeScript `tsc` + bundle Vite), archivage de `dist/` |
| post | Message Slack coloré : vert (succès), orange (instable), rouge (échec, avec l'étape fautive) |

Choix techniques :

- **Fonction `notifySlack`** encapsulée dans un `try/catch` : une panne de Slack ne fait pas échouer le build.
- **Fonction `runCmd`** : choisit `sh` ou `bat` selon l'agent, le même Jenkinsfile fonctionne sous Linux et Windows.
- **Options** : horodatage des logs, timeout de 30 min, pas de builds concurrents, conservation des 10 derniers builds.

## 6. Résultats

- Compilation backend : OK — **173 tests passés**.
- Build frontend : OK (TypeScript sans erreur, bundle Vite généré).
- Notifications reçues dans `#jenkins-ci` (voir captures dans le [README](../README.md)).

## 7. Difficultés et solutions

- **Agent Windows** : les commandes `sh` ne fonctionnent pas ; ajout d'une fonction `runCmd` qui bascule vers `bat`.
- **Sécurité du jeton** : stocké dans le gestionnaire de credentials de Jenkins, jamais dans le dépôt.
- **Nom réservé** : une fonction nommée `run` entre en conflit avec une étape Jenkins existante (« Step does not take a single required parameter ») ; elle a été renommée `runCmd`.
- **Bot absent du canal** : Slack renvoie `not_in_channel` ; il faut inviter le bot dans le canal.

## 8. Conclusion

Le pipeline compile et teste automatiquement le backend et le frontend de RecoverAI, et
l'équipe est informée en temps réel sur Slack du résultat de chaque build, avec un lien
direct vers la console Jenkins en cas d'échec.

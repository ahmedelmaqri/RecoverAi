// =============================================================================
// RecoverAI — Pipeline CI avec notifications Slack
// TP Intégration Slack — branche SlackPipeLine-ElmaqriAhmed
//
// Prérequis Jenkins :
//   - Plugins : Pipeline, Git, Slack Notification
//   - App Slack « Jenkins CI » ajoutée au canal #jenkins-ci
//   - Credential "slack-token" (Secret text) : Integration Token de l'app Jenkins CI
//   - Python >= 3.12 et Node.js >= 18 sur l'agent
// =============================================================================

pipeline {
    agent any

    options {
        timestamps()
        disableConcurrentBuilds()
        buildDiscarder(logRotator(numToKeepStr: '10'))
        timeout(time: 30, unit: 'MINUTES')
    }

    environment {
        SLACK_TEAM       = 'ahmed-6b02368'
        SLACK_CHANNEL    = '#jenkins-ci'
        SLACK_CREDENTIAL = 'slack-token'
        VENV_DIR         = '.venv-ci'
    }

    stages {
        stage('Checkout') {
            steps {
                checkout scm
                script {
                    env.GIT_SHORT = isUnix()
                        ? sh(script: 'git rev-parse --short HEAD', returnStdout: true).trim()
                        : bat(script: '@git rev-parse --short HEAD', returnStdout: true).trim()
                }
                notifySlack('#439FE0', ":rocket: *Démarrage* du pipeline `${env.JOB_NAME}` #${env.BUILD_NUMBER} (commit `${env.GIT_SHORT}`)")
            }
        }

        stage('Backend — installation') {
            steps {
                dir('backend') {
                    runCmd 'python -m venv ' + env.VENV_DIR
                    runCmd venvCmd('python -m pip install --upgrade pip --quiet')
                    runCmd venvCmd('python -m pip install -e ".[dev]" --quiet')
                }
            }
        }

        stage('Backend — compilation') {
            steps {
                dir('backend') {
                    // Compile tous les modules Python : échoue à la moindre erreur de syntaxe
                    runCmd venvCmd('python -m compileall -q app')
                }
            }
        }

        stage('Backend — tests') {
            steps {
                dir('backend') {
                    runCmd venvCmd('python -m pytest -q --junitxml=test-results.xml')
                }
            }
            post {
                always {
                    junit allowEmptyResults: true, testResults: 'backend/test-results.xml'
                }
            }
        }

        stage('Frontend — build') {
            steps {
                dir('frontend') {
                    runCmd 'npm ci --no-audit --no-fund'
                    // tsc (compilation TypeScript) puis bundle Vite
                    runCmd 'npm run build'
                }
            }
            post {
                success {
                    archiveArtifacts artifacts: 'frontend/dist/**', fingerprint: true
                }
            }
        }
    }

    post {
        success {
            notifySlack('good', ":white_check_mark: *Succès* — `${env.JOB_NAME}` #${env.BUILD_NUMBER} en ${currentBuild.durationString.replace(' and counting', '')}\n${env.BUILD_URL}")
        }
        unstable {
            notifySlack('warning', ":warning: *Instable* — `${env.JOB_NAME}` #${env.BUILD_NUMBER} (tests en échec)\n${env.BUILD_URL}")
        }
        failure {
            notifySlack('danger', ":x: *Échec* — `${env.JOB_NAME}` #${env.BUILD_NUMBER} à l'étape « ${env.STAGE_NAME} »\n${env.BUILD_URL}console")
        }
    }
}

// Exécute une commande sur Linux (sh) ou Windows (bat)
def runCmd(String cmd) {
    if (isUnix()) { sh cmd } else { bat cmd }
}

// Préfixe la commande pour utiliser le virtualenv du backend
def venvCmd(String cmd) {
    return isUnix()
        ? ". ${env.VENV_DIR}/bin/activate && ${cmd}"
        : "call ${env.VENV_DIR}\\Scripts\\activate.bat && ${cmd}"
}

// Envoie un message Slack sans faire échouer le build si Slack est injoignable
def notifySlack(String color, String message) {
    try {
        slackSend(channel: env.SLACK_CHANNEL,
                  tokenCredentialId: env.SLACK_CREDENTIAL,
                  teamDomain: env.SLACK_TEAM,
                  color: color,
                  message: message)
    } catch (err) {
        echo "Notification Slack non envoyée : ${err}"
    }
}

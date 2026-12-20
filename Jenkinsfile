// =============================================================================
// TP SAST — Analyse SonarQube intégrée à un pipeline CI
// Branche : SonarQubePipeLine-ElmaqriAhmed
// Projet analysé : sonar-demo/ (VulnApp, volontairement vulnérable)
//
// Prérequis Jenkins :
//   - Plugins : Pipeline, Git, JUnit, Credentials Binding, Timestamper
//     (+ Slack Notification, facultatif)
//   - Credential "sonar-token" (Secret text) : jeton d'analyse SonarQube
//   - Maven 3.9+ et JDK 21 sur l'agent
//   - Quality Gate « TP-SAST » par défaut (échoue si vulnérabilité > 0)
//   - SonarQube lancé via Docker :
//       docker run -d --name sonarqube-tp -p 9000:9000 sonarqube:community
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
        SONAR_HOST_URL = 'http://localhost:9000'
        SONAR_PROJECT  = 'vulnapp-elmaqri'
        APP_DIR        = 'sonar-demo'
        SLACK_TEAM     = 'ahmed-6b02368'
        SLACK_CHANNEL  = '#jenkins-ci'
    }

    stages {
        stage('Checkout') {
            steps {
                checkout scm
            }
        }

        stage('Build') {
            steps {
                dir(env.APP_DIR) {
                    runCmd 'mvn -B -ntp clean compile'
                }
            }
        }

        stage('Tests unitaires') {
            steps {
                dir(env.APP_DIR) {
                    // Les tests produisent aussi le rapport de couverture JaCoCo lu par SonarQube
                    runCmd 'mvn -B -ntp test'
                }
            }
            post {
                always {
                    junit allowEmptyResults: true, testResults: "${env.APP_DIR}/target/surefire-reports/*.xml"
                }
            }
        }

        stage('Analyse SAST SonarQube') {
            steps {
                dir(env.APP_DIR) {
                    withCredentials([string(credentialsId: 'sonar-token', variable: 'SONAR_TOKEN')]) {
                        runCmd 'mvn -B -ntp sonar:sonar ' +
                               "-Dsonar.host.url=${env.SONAR_HOST_URL} " +
                               (isUnix() ? '-Dsonar.token=$SONAR_TOKEN' : '-Dsonar.token=%SONAR_TOKEN%')
                    }
                }
            }
        }

        stage('Quality Gate') {
            steps {
                script {
                    def taskUrl = readFile("${env.APP_DIR}/target/sonar/report-task.txt")
                            .readLines().find { it.startsWith('ceTaskUrl=') }.substring('ceTaskUrl='.length())

                    // 1) Attendre la fin du traitement de l'analyse côté SonarQube
                    def taskStatus = 'PENDING'
                    timeout(time: 5, unit: 'MINUTES') {
                        waitUntil(initialRecurrencePeriod: 3000) {
                            taskStatus = sonarApi(taskUrl, 'task.status')
                            return !(taskStatus in ['PENDING', 'IN_PROGRESS'])
                        }
                    }
                    if (taskStatus != 'SUCCESS') {
                        error "Traitement SonarQube en échec : ${taskStatus}"
                    }

                    // 2) Lire le statut de la Quality Gate
                    def analysisId = sonarApi(taskUrl, 'task.analysisId')
                    env.QG_STATUS = sonarApi("${env.SONAR_HOST_URL}/api/qualitygates/project_status?analysisId=${analysisId}",
                                             'projectStatus.status')
                    env.VULNS = sonarApi("${env.SONAR_HOST_URL}/api/issues/search?componentKeys=${env.SONAR_PROJECT}&types=VULNERABILITY&ps=1",
                                         'total')
                    env.ISSUES = sonarApi("${env.SONAR_HOST_URL}/api/issues/search?componentKeys=${env.SONAR_PROJECT}&ps=1",
                                          'total')
                    echo "Quality Gate : ${env.QG_STATUS} — vulnérabilités : ${env.VULNS} — problèmes au total : ${env.ISSUES}"
                    echo "Rapport : ${env.SONAR_HOST_URL}/dashboard?id=${env.SONAR_PROJECT}"

                    // Le projet est volontairement vulnérable : la gate échoue,
                    // le build est marqué INSTABLE (et non cassé) pour garder le rapport.
                    if (env.QG_STATUS != 'OK') {
                        unstable "Quality Gate SonarQube : ${env.QG_STATUS}"
                    }
                }
            }
        }
    }

    post {
        always {
            archiveArtifacts allowEmptyArchive: true, artifacts: "${env.APP_DIR}/target/*.jar"
            notifySlack(currentBuild.currentResult == 'SUCCESS' ? 'good' : (currentBuild.currentResult == 'UNSTABLE' ? 'warning' : 'danger'),
                        ":shield: *SonarQube* — `${env.JOB_NAME}` #${env.BUILD_NUMBER} : ${currentBuild.currentResult}\n" +
                        "Quality Gate : *${env.QG_STATUS ?: 'n/a'}* — vulnérabilités : ${env.VULNS ?: '?'} — problèmes : ${env.ISSUES ?: '?'}\n" +
                        "${env.SONAR_HOST_URL}/dashboard?id=${env.SONAR_PROJECT}")
        }
    }
}

// Exécute une commande sur Linux (sh) ou Windows (bat)
def runCmd(String cmd) {
    if (isUnix()) { sh cmd } else { bat cmd }
}

// Appelle l'API web de SonarQube (authentifiée par le jeton) et renvoie le champ demandé
def sonarApi(String url, String field) {
    withCredentials([string(credentialsId: 'sonar-token', variable: 'SONAR_TOKEN')]) {
        if (isUnix()) {
            return sh(returnStdout: true, script: """curl -s -u "\$SONAR_TOKEN:" '${url}' | python3 -c "import sys,json;d=json.load(sys.stdin);print(eval('d'+''.join('[%r]'%k for k in '${field}'.split('.'))))" """).trim()
        }
        return powershell(returnStdout: true, script: """
            \$pair = [Convert]::ToBase64String([Text.Encoding]::ASCII.GetBytes("\$env:SONAR_TOKEN" + ':'))
            \$r = Invoke-RestMethod -Uri '${url}' -Headers @{ Authorization = "Basic \$pair" }
            Write-Output (\$r.${field})
        """).trim()
    }
}

// Notification Slack facultative : n'échoue jamais le build
def notifySlack(String color, String message) {
    try {
        slackSend(channel: env.SLACK_CHANNEL, teamDomain: env.SLACK_TEAM,
                  tokenCredentialId: 'slack-token', color: color, message: message)
    } catch (err) {
        echo "Notification Slack non envoyée : ${err}"
    }
}

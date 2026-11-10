# RecoverAI — Intelligent Docker Monitoring & Self-Healing Platform

RecoverAI est une plateforme de supervision intelligente, de diagnostic explicable et d'auto-remédiation contrôlée pour les environnements Docker.

> **Type :** Projet de fin d'études — Cycle ingénieur (2026)  
> **Durée :** 2 mois  
> **Architecture :** Monolithe modulaire conteneurisé (FastAPI + React + PostgreSQL + Redis/Celery + Prometheus)  
> **Documentation de référence :** `CAHIER_DES_CHARGES_RECOVERAI.md`

---

## 🏛️ Architecture globale

- **Backend :** FastAPI (Python 3.12), SQLAlchemy 2.0, Pydantic v2, Alembic, Celery.
- **Frontend :** React 18, TypeScript, Vite, Tailwind CSS.
- **Bases de données & Broker :** PostgreSQL 16, Redis 7.
- **Monitoring :** Docker Engine API, Prometheus.

---

## 🚀 Démarrage rapide (Local)

### Prérequis
- Docker Desktop (avec moteur Linux / WSL2)
- Git

### 1. Variables d'environnement
Copiez le fichier d'exemple et ajustez les secrets locaux :
```bash
cp .env.example .env
```

### 2. Lancement des conteneurs
```bash
docker compose up -d --build
```

- **Frontend :** `http://localhost:5173`
- **Backend API Docs (Swagger) :** `http://localhost:8000/docs`
- **Healthcheck :** `http://localhost:8000/health`

---

## 🔒 Principes directeurs & Sécurité
1. **Pas de commande shell arbitraire :** Les remédiations s'appuient strictement sur un catalogue prédéfini et validé.
2. **Isolation des conteneurs cibles :** Seuls les conteneurs de laboratoire explicitement autorisés peuvent recevoir des actions correctives.
3. **Approbations humaines :** Toute action à risque moyen ou élevé exige la validation d'un Administrateur.
4. **Vérification post-remédiation :** L'exécution technique d'une action ne garantit pas la reprise du service ; une phase de vérification objective est systématiquement requise.

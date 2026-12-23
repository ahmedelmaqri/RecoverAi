from functools import lru_cache
from typing import List, Optional

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Environnement et mode debug
    app_env: str = "dev"
    debug: bool = False
    app_name: str = "RecoverAI"
    app_version: str = "0.1.0"

    # Base de données PostgreSQL
    database_url: str = "postgresql+psycopg2://recoverai:recoverable_local_pwd@db:5432/recoverai"
    test_database_url: Optional[str] = "sqlite:///:memory:"

    # Cache & Broker Redis
    redis_url: str = "redis://redis:6379/0"

    # Sécurité & Authentification JWT (Argon2 pour le hash)
    jwt_secret: str = "change_me_super_secret_local_key_recoverai_2026"
    jwt_algorithm: str = "HS256"
    jwt_access_token_expire_minutes: int = 30

    # Limitation des tentatives de connexion (échecs par IP + email)
    login_max_attempts: int = Field(default=5, ge=1)
    login_lockout_window_seconds: int = Field(default=300, ge=1)

    # CORS
    cors_origins: List[str] = Field(
        default=["http://localhost:5173", "http://127.0.0.1:5173"]
    )

    # Administrateur initial (optionnel via variables d'environnement)
    initial_admin_email: Optional[str] = None
    initial_admin_password: Optional[str] = None

    # Découverte Docker (lot 2.2)
    # Projet Compose de RecoverAI lui-même : jamais découvert ni ciblé.
    recoverai_compose_project: str = "recoverai"
    # Seul projet dont les conteneurs peuvent devenir cibles du Chaos Lab.
    chaos_lab_compose_project: str = "recoverai-lab"

    # Collecte (lot 3.2, cahier §5.4 et §6.2)
    collection_interval_seconds: int = Field(default=15, ge=5, le=60)
    discovery_interval_seconds: int = Field(default=300, ge=30)
    metrics_retention_days: int = Field(default=7, ge=1)
    health_check_timeout_seconds: float = Field(default=3.0, gt=0, le=10)

    # Chaos Lab (lot 4.1, cahier §5.12)
    # URL de lab-api vue depuis le worker de chaos (port publié sur l'hôte).
    chaos_lab_api_url: str = "http://host.docker.internal:18080"
    # Jeton exigé par les endpoints /faults de lab-api (même valeur que LAB_FAULT_TOKEN du lab).
    lab_fault_token: str = ""
    # Délai maximal pour que le lab redevienne sain après la procédure d'arrêt.
    chaos_recovery_timeout_seconds: float = Field(default=120.0, gt=0, le=600)

    # Détection (lot 4.2, cahier §5.5, §5.6) — k et m réglés sur le jeu de validation du 22/12/2026
    # (valeurs de départ du cahier : k = 3, m = 2).
    zscore_k: float = Field(default=6.0, gt=0)
    zscore_m: int = Field(default=3, ge=1, le=20)
    # Baseline : Collecting sous le minimum, Learning ensuite, Ready à 240 mesures (1 h à 15 s).
    baseline_min_samples: int = Field(default=40, ge=20)
    baseline_ready_samples: int = Field(default=240, ge=20)
    incident_grouping_seconds: int = Field(default=120, ge=10)

    # Diagnostic en ligne (lot 6, cahier §5.7)
    # Modèle produit par app.modules.ml.evaluate. Absent : diagnostic « indéterminé », jamais d'action automatique.
    diagnosis_model_path: str = "data/models/random_forest.joblib"
    # La panne doit durer un peu pour être visible dans la fenêtre (même délai qu'à l'entraînement).
    diagnosis_delay_seconds: int = Field(default=30, ge=0, le=300)
    # Résultats des scripts d'évaluation, affichés par la page « Résultats » (lot 7).
    results_dir: str = "data/results"
    # Passé ce délai sans cause sûre, l'incident est confié à un humain.
    diagnosis_deadline_seconds: int = Field(default=120, ge=30, le=900)

    # Remédiation (lot 6, cahier §5.9, §5.10)
    remediation_verify_seconds: int = Field(default=60, ge=10, le=600)
    remediation_verify_poll_seconds: float = Field(default=5.0, gt=0, le=30)
    # Contrôles réussis d'affilée avant de déclarer le service rétabli.
    remediation_verify_successes: int = Field(default=3, ge=1, le=10)
    # Une remédiation confiée au worker mais jamais démarrée est annulée.
    remediation_stale_seconds: int = Field(default=600, ge=60)


@lru_cache
def get_settings() -> Settings:
    return Settings()

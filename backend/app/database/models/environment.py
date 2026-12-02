from typing import TYPE_CHECKING, List
from sqlalchemy import Boolean, CheckConstraint, Integer, String, false
from sqlalchemy.orm import Mapped, mapped_column, relationship, validates

from app.database.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.database.models.application import Application


class Environment(Base, TimestampMixin):
    """Environnement logique (development, testing, production)."""

    __tablename__ = "environments"

    __table_args__ = (
        CheckConstraint(
            "(name = 'production' AND is_production = true) OR (name != 'production' AND is_production = false)",
            name="chk_environment_production_consistency",
        ),
        CheckConstraint(
            "is_production = false OR auto_remediate_low_risk = false",
            name="chk_environment_production_no_auto_remediation",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(50), unique=True, index=True, nullable=False)
    description: Mapped[str] = mapped_column(String(255), nullable=True)
    is_production: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # Politique (cahier §5.2) : remédiation automatique des actions à faible risque.
    # Toujours False en production ; les actions à risque élevé exigent toujours une approbation.
    auto_remediate_low_risk: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=false(), nullable=False
    )

    # Relation vers les applications avec restriction pour protéger l'historique
    applications: Mapped[List["Application"]] = relationship(
        "Application",
        back_populates="environment",
        passive_deletes="all",
    )

    @validates("name", "is_production")
    def validate_production_consistency(self, key: str, value):
        """Valide au niveau Python la cohérence entre name et is_production."""
        if key == "name":
            expected_prod = (value == "production")
            if hasattr(self, "is_production") and self.is_production is not None and self.is_production != expected_prod:
                raise ValueError(
                    f"Incohérence: l'environnement '{value}' doit avoir is_production={expected_prod}"
                )
        elif key == "is_production":
            if hasattr(self, "name") and self.name is not None:
                expected_prod = (self.name == "production")
                if value != expected_prod:
                    raise ValueError(
                        f"Incohérence: l'environnement '{self.name}' ne peut pas avoir is_production={value}"
                    )
        return value

    def __repr__(self) -> str:
        return f"<Environment(id={self.id}, name='{self.name}', is_production={self.is_production})>"

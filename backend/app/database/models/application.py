import enum
from typing import TYPE_CHECKING, List
from sqlalchemy import Enum, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.models.base import Base, TimestampMixin

if TYPE_CHECKING:
    from app.database.models.container import Container
    from app.database.models.environment import Environment


class ApplicationStatus(str, enum.Enum):
    PENDING = "PENDING"
    VALIDATED = "VALIDATED"
    REJECTED = "REJECTED"
    INACTIVE = "INACTIVE"


class Application(Base, TimestampMixin):
    """Application regroupant un ensemble de conteneurs Docker (ex: projet Compose)."""

    __tablename__ = "applications"

    __table_args__ = (
        UniqueConstraint("name", "environment_id", name="uq_application_name_environment"),
        UniqueConstraint("compose_project", "environment_id", name="uq_application_compose_project_environment"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(100), index=True, nullable=False)
    environment_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("environments.id", ondelete="RESTRICT"),
        index=True,
        nullable=False,
    )
    status: Mapped[ApplicationStatus] = mapped_column(
        Enum(ApplicationStatus, name="application_status_enum", native_enum=False),
        default=ApplicationStatus.PENDING,
        nullable=False,
        index=True,
    )
    compose_project: Mapped[str] = mapped_column(String(100), nullable=True)

    # Relations
    environment: Mapped["Environment"] = relationship("Environment", back_populates="applications")
    containers: Mapped[List["Container"]] = relationship(
        "Container",
        back_populates="application",
        passive_deletes="all",
    )

    def __repr__(self) -> str:
        return f"<Application(id={self.id}, name='{self.name}', status='{self.status}', env_id={self.environment_id})>"

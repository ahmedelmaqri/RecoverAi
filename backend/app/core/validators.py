"""Validateurs partagés entre les schémas Pydantic."""
import re

_EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def normalize_email(value: str) -> str:
    """Met l'email en minuscules sans espaces et vérifie son format."""
    cleaned = value.strip().lower()
    if not _EMAIL_PATTERN.match(cleaned):
        raise ValueError("Format d'adresse email invalide.")
    return cleaned

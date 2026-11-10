from typing import Any, Dict, Optional
from fastapi import HTTPException, status


class RecoverAIException(Exception):
    """Exception de base pour les erreurs applicatives RecoverAI."""

    def __init__(self, message: str, details: Optional[Dict[str, Any]] = None):
        super().__init__(message)
        self.message = message
        self.details = details or {}


class ResourceNotFoundException(RecoverAIException):
    """Levée lorsqu'une ressource demandée est introuvable."""
    pass


class UnauthorizedActionException(RecoverAIException):
    """Levée lors d'une violation des autorisations ou politiques de sécurité."""
    pass


class PreconditionFailedException(RecoverAIException):
    """Levée lorsqu'une précondition requise n'est pas remplie."""
    pass

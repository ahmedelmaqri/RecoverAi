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


class ConflictException(RecoverAIException):
    """Levée lorsqu'une opération entre en conflit avec l'état actuel (doublon, règle métier)."""
    pass


def register_exception_handlers(app) -> None:
    """Traduit les exceptions applicatives en réponses HTTP JSON."""
    from fastapi import Request
    from fastapi.responses import JSONResponse

    status_by_exception = {
        ResourceNotFoundException: status.HTTP_404_NOT_FOUND,
        UnauthorizedActionException: status.HTTP_403_FORBIDDEN,
        PreconditionFailedException: status.HTTP_409_CONFLICT,
        ConflictException: status.HTTP_409_CONFLICT,
    }

    for exception_class, status_code in status_by_exception.items():
        def handler(request: Request, exc: RecoverAIException, _code: int = status_code) -> JSONResponse:
            return JSONResponse(status_code=_code, content={"detail": exc.message})

        app.add_exception_handler(exception_class, handler)

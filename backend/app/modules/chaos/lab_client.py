"""Client HTTP des endpoints /faults de lab-api (protégés par le jeton de lab)."""
from typing import Protocol

import httpx

from app.core.config import get_settings


class LabFaultClient(Protocol):
    def start_cpu(self, workers: int, duration_seconds: float) -> None: ...

    def start_memory(self, mb_per_step: int, step_seconds: float, duration_seconds: float) -> None: ...

    def start_errors(self, error_rate: float, duration_seconds: float) -> None: ...

    def reset(self) -> None: ...

    def healthy(self) -> bool: ...


class HttpLabFaultClient:
    def __init__(self, base_url: str | None = None, token: str | None = None, timeout: float = 5.0):
        settings = get_settings()
        self._http = httpx.Client(
            base_url=(base_url or settings.chaos_lab_api_url).rstrip("/"),
            headers={"X-Lab-Token": token if token is not None else settings.lab_fault_token},
            timeout=timeout,
        )

    def _post(self, path: str, payload: dict | None = None) -> None:
        response = self._http.post(path, json=payload)
        response.raise_for_status()

    def start_cpu(self, workers: int, duration_seconds: float) -> None:
        self._post("/faults/cpu", {"workers": workers, "duration_seconds": duration_seconds})

    def start_memory(self, mb_per_step: int, step_seconds: float, duration_seconds: float) -> None:
        self._post(
            "/faults/memory",
            {"mb_per_step": mb_per_step, "step_seconds": step_seconds, "duration_seconds": duration_seconds},
        )

    def start_errors(self, error_rate: float, duration_seconds: float) -> None:
        self._post("/faults/errors", {"error_rate": error_rate, "duration_seconds": duration_seconds})

    def reset(self) -> None:
        self._post("/faults/reset")

    def healthy(self) -> bool:
        try:
            return self._http.get("/health").status_code == 200
        except httpx.HTTPError:
            return False

    def crash(self) -> None:
        self._post("/faults/crash")

    def active_faults(self) -> list[str] | None:
        """Pannes encore actives dans lab-api ; None si l'API ne répond pas."""
        try:
            response = self._http.get("/faults")
            response.raise_for_status()
            return [fault["kind"] for fault in response.json()["active"]]
        except (httpx.HTTPError, ValueError, KeyError):
            return None

    def close(self) -> None:
        self._http.close()

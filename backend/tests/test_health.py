import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_health_endpoint(client: AsyncClient):
    """Vérifie que l'endpoint /health répond avec le statut ok et les métadonnées de l'app."""
    response = await client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["app"] == "RecoverAI"
    assert data["version"] == "0.1.0"
    assert "env" in data

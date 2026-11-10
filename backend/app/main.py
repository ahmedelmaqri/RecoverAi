from fastapi import FastAPI

app = FastAPI(title="RecoverAI", version="0.1.0")


@app.get("/health")
def health() -> dict[str, str]:
    """Indique que le backend est accessible."""
    return {"status": "ok"}

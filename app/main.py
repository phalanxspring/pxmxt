from fastapi import FastAPI

from app.api.routes.alerts import router as alerts_router


app = FastAPI(
    title="Trading Platform API",
    description="Portfolio monitoring and alert lifecycle API",
    version="1.0.0",
)

app.include_router(alerts_router)


@app.get("/health", tags=["health"])
def health_check() -> dict[str, str]:
    """Return basic application health."""
    return {"status": "ok"}

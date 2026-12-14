
from fastapi import FastAPI

from app.api.routes.ticket import router as ticket_router
from app.api.routes.dashboard import router as dashboard_router
from app.api.routes.signin import router as signin_router
from app.api.routes.paper import router as paper_router
from app.api.routes.alerts import router as alerts_router
from app.api.routes.research import router as research_router
from app.api.routes.market_data import router as market_data_router
from app.api.routes.live import router as live_router
from app.api.routes.opportunities import router as opportunities_router


app = FastAPI(
    title="Trading Platform API",
    description=(
        "Portfolio monitoring, market data, "
        "and option opportunity discovery API"
    ),
    version="1.0.0",
)

app.include_router(signin_router)
app.include_router(ticket_router)
app.include_router(dashboard_router)
app.include_router(paper_router)
app.include_router(alerts_router)
app.include_router(research_router)
app.include_router(market_data_router)
app.include_router(live_router)
app.include_router(opportunities_router)


@app.get("/health", tags=["health"])
def health_check() -> dict[str, str]:
    """Return basic application health."""
    return {"status": "ok"}

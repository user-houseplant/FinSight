from fastapi import APIRouter

from app.api.v1 import (
    accounts,
    analytics,
    auth,
    categories,
    forecasts,
    insights,
    ml,
    planning,
    recurring,
    transactions,
    uploads,
    workspace,
)

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(workspace.router)
api_router.include_router(accounts.router)
api_router.include_router(categories.router)
api_router.include_router(uploads.router)
api_router.include_router(transactions.router)
api_router.include_router(analytics.router)
api_router.include_router(ml.router)
api_router.include_router(recurring.router)
api_router.include_router(forecasts.router)
api_router.include_router(planning.router)
api_router.include_router(insights.router)

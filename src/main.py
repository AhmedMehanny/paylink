from fastapi import FastAPI

from src.accounts.router import router as accounts_router
from src.payments.router import router as payments_router
from src.reconciliation.router import router as reconciliation_router
from src.shared.health import router as health_router

app = FastAPI(
    title="PayLink API",
    description="Wallet and Bill Payment Backend",
    version="1.0.0",
)

app.include_router(accounts_router)
app.include_router(payments_router)
app.include_router(reconciliation_router)
app.include_router(health_router)


@app.get("/")
def root():
    return {"message": "Welcome to PayLink API"}

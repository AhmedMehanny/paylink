from fastapi import FastAPI

from src.accounts.router import router as accounts_router
from src.payments.router import router as payments_router

app = FastAPI(
    title="PayLink API",
    description="Wallet and Bill Payment Backend",
    version="1.0.0",
)

app.include_router(accounts_router)
app.include_router(payments_router)


@app.get("/")
def root():
    return {"message": "Welcome to PayLink API"}
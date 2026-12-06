from fastapi import FastAPI

from src.accounts.router import router as accounts_router

app = FastAPI(
    title="PayLink API",
    description="Wallet and Bill Payment Backend",
    version="1.0.0",
)

app.include_router(accounts_router)


@app.get("/")
def root():
    return {"message": "Welcome to PayLink API"}
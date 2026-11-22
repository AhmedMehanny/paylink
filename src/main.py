from fastapi import FastAPI

app = FastAPI(
    title="PayLink API",
    description="Wallet and Bill Payment Backend",
    version="1.0.0"
)


@app.get("/")
def root():
    return {"message": "Welcome to PayLink API"}
from fastapi import FastAPI

app = FastAPI(
    title="Payment MVP",
    description="Payment gateway service in Python/FastAPI",
    version="0.1.0",
)


@app.get("/index")
def index():
    return {"status": "ok"}

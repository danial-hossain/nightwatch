import asyncio

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.session import session_manager
from app.validation import decode_body

app = FastAPI()


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/decide")
async def decide(request: Request) -> JSONResponse:
    event, error = decode_body(await request.body())
    if error is not None:
        status, body = error
        return JSONResponse(status_code=status, content=body)
    assert event is not None

    try:
        status, body = await asyncio.wait_for(
            session_manager.handle(event), timeout=7.75
        )
    except TimeoutError:
        return JSONResponse(status_code=504, content={"error": "TIMEOUT"})
    return JSONResponse(status_code=status, content=body)

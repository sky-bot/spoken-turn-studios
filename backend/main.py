from typing import Annotated, Literal

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field, StringConstraints, ValidationError

app = FastAPI()


class TurnStart(BaseModel):
    type: Literal["turn_start"]
    turn_id: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    sample_rate: Annotated[int, Field(strict=True, gt=0)]
    channels: Annotated[int, Field(strict=True, ge=1, le=1)]
    format: Literal["pcm_s16le"]


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.websocket("/ws")
async def audio_turn(websocket: WebSocket) -> None:
    await websocket.accept()
    active_turn: TurnStart | None = None

    try:
        while True:
            message = await websocket.receive()
            if message["type"] == "websocket.disconnect":
                return

            payload = message.get("text")
            if payload is None:
                await websocket.send_json({"type": "error", "code": "expected_text"})
                continue

            try:
                turn = TurnStart.model_validate_json(payload)
            except ValidationError:
                await websocket.send_json({"type": "error", "code": "invalid_turn_start"})
                continue

            if active_turn is not None:
                await websocket.send_json({
                    "type": "error",
                    "code": "turn_already_active",
                    "turn_id": active_turn.turn_id,
                })
                continue

            active_turn = turn
            await websocket.send_json({"type": "turn_started", "turn_id": active_turn.turn_id})
    except WebSocketDisconnect:
        return

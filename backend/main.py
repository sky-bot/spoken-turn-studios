import json
from typing import Annotated, Literal

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field, StringConstraints, ValidationError

app = FastAPI()
TurnId = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class TurnStart(BaseModel):
    type: Literal["turn_start"]
    turn_id: TurnId
    sample_rate: Annotated[int, Field(strict=True, gt=0)]
    channels: Annotated[int, Field(strict=True, ge=1, le=1)]
    format: Literal["pcm_s16le"]


class TurnEnd(BaseModel):
    type: Literal["turn_end"]
    turn_id: TurnId
    pcm_bytes: Annotated[int, Field(strict=True, ge=0)]


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.websocket("/ws")
async def audio_turn(websocket: WebSocket) -> None:
    await websocket.accept()
    active_turn: TurnStart | None = None
    pcm = bytearray()

    try:
        while True:
            message = await websocket.receive()
            if message["type"] == "websocket.disconnect":
                return

            chunk = message.get("bytes")
            if chunk is not None:
                if active_turn is None:
                    await websocket.send_json({"type": "error", "code": "no_active_turn"})
                elif len(chunk) % 2:
                    await websocket.send_json({"type": "error", "code": "invalid_pcm_chunk"})
                else:
                    pcm.extend(chunk)
                continue

            try:
                payload = json.loads(message["text"])
            except (ValueError, RecursionError):
                await websocket.send_json({"type": "error", "code": "invalid_turn_start"})
                continue

            if isinstance(payload, dict) and payload.get("type") == "turn_end":
                try:
                    end = TurnEnd.model_validate(payload)
                except ValidationError:
                    await websocket.send_json({"type": "error", "code": "invalid_turn_end"})
                    continue

                if active_turn is None:
                    await websocket.send_json({"type": "error", "code": "no_active_turn"})
                    continue
                if end.turn_id != active_turn.turn_id:
                    await websocket.send_json({"type": "error", "code": "turn_id_mismatch"})
                    continue

                received_bytes = len(pcm)
                active_turn = None
                pcm.clear()
                if end.pcm_bytes != received_bytes:
                    await websocket.send_json({
                        "type": "error",
                        "code": "pcm_byte_count_mismatch",
                        "turn_id": end.turn_id,
                        "received_bytes": received_bytes,
                    })
                    continue

                await websocket.send_json({
                    "type": "turn_ended",
                    "turn_id": end.turn_id,
                    "received_bytes": received_bytes,
                })
                continue

            try:
                turn = TurnStart.model_validate(payload)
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

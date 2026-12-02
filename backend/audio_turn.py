import json
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, ValidationError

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


class AudioTurnSession:
    """Own the recording state for a single connection."""

    def __init__(self) -> None:
        self._active_turn: TurnStart | None = None
        self._pcm = bytearray()

    def receive_pcm(self, chunk: bytes) -> dict[str, str | int] | None:
        if self._active_turn is None:
            return {"type": "error", "code": "no_active_turn"}
        if len(chunk) % 2:
            return {"type": "error", "code": "invalid_pcm_chunk"}

        self._pcm.extend(chunk)
        return None

    def receive_control(self, message: str) -> dict[str, str | int]:
        try:
            payload = json.loads(message)
        except (ValueError, RecursionError):
            return {"type": "error", "code": "invalid_turn_start"}

        if isinstance(payload, dict) and payload.get("type") == "turn_end":
            return self._finish(payload)
        return self._start(payload)

    def _start(self, payload: object) -> dict[str, str | int]:
        try:
            turn = TurnStart.model_validate(payload)
        except ValidationError:
            return {"type": "error", "code": "invalid_turn_start"}

        if self._active_turn is not None:
            return {
                "type": "error",
                "code": "turn_already_active",
                "turn_id": self._active_turn.turn_id,
            }

        self._active_turn = turn
        return {"type": "turn_started", "turn_id": turn.turn_id}

    def _finish(self, payload: object) -> dict[str, str | int]:
        try:
            end = TurnEnd.model_validate(payload)
        except ValidationError:
            return {"type": "error", "code": "invalid_turn_end"}

        if self._active_turn is None:
            return {"type": "error", "code": "no_active_turn"}
        if end.turn_id != self._active_turn.turn_id:
            return {"type": "error", "code": "turn_id_mismatch"}

        received_bytes = len(self._pcm)
        self._active_turn = None
        self._pcm.clear()
        if end.pcm_bytes != received_bytes:
            return {
                "type": "error",
                "code": "pcm_byte_count_mismatch",
                "turn_id": end.turn_id,
                "received_bytes": received_bytes,
            }

        return {
            "type": "turn_ended",
            "turn_id": end.turn_id,
            "received_bytes": received_bytes,
        }

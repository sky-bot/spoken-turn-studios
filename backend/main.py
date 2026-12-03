from fastapi import FastAPI, WebSocket, WebSocketDisconnect

from audio_turn import AudioTurnSession, CompletedTurn
from wav_encoder import encode_wav

app = FastAPI()


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.websocket("/ws")
async def audio_turn(websocket: WebSocket) -> None:
    await websocket.accept()
    session = AudioTurnSession()

    try:
        while True:
            message = await websocket.receive()
            if message["type"] == "websocket.disconnect":
                return

            chunk = message.get("bytes")
            if chunk is not None:
                response = session.receive_pcm(chunk)
            else:
                response = session.receive_control(message["text"])

            if isinstance(response, CompletedTurn):
                wav = encode_wav(response.pcm, response.sample_rate)
                await websocket.send_json({
                    "type": "turn_ended",
                    "turn_id": response.turn_id,
                    "received_bytes": len(response.pcm),
                })
                await websocket.send_bytes(wav)
            elif response is not None:
                await websocket.send_json(response)
    except WebSocketDisconnect:
        return

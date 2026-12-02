from fastapi import FastAPI, WebSocket, WebSocketDisconnect

from audio_turn import AudioTurnSession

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

            if response is not None:
                await websocket.send_json(response)
    except WebSocketDisconnect:
        return

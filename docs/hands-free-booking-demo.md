# Hands-free booking demo

The 33-second MP4 includes caller and agent audio, a spoken read-back, explicit confirmation, one reservation write and automatic microphone closeout.

The recording uses the application at d5bf5f3 on codex/preconnect-voice. PRs #60, #61 and #62 are excluded. The caller is prerecorded synthetic speech from the pause and confirmation fixtures. Transcription and speech synthesis use live Deepgram. Booking extraction uses GPT-5.4 mini. The database is local mock inventory.

The browser ran in Edge at 1440 by 900. Presentation-only CSS condenses the controls and hides pricing, timing and disconnect controls to keep booking details visible. A sidebar explains each step. Application source was unchanged. The video retains the response pauses without time compression. Audio from the browser was mixed at the recorded playback timestamps.

The automated capture checked one initial draft for four under Priya, one reservation_committed trace event, capacity reduced by four seats and one booking, and the Call ended state. The saved trace accompanies the recording. The MP4 was decoded successfully after encoding. Representative frames were checked for readable booking details and the final receipt.

The older dropped-booking video remains linked in the README for interruption and recovery coverage.

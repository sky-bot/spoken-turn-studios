# Hands-free booking demo

The 35-second MP4 includes caller and agent audio, a spoken read-back, explicit confirmation, one reservation write and automatic microphone closeout.

The recording uses the application at d5bf5f3 on codex/preconnect-voice. PRs #60, #61 and #62 are excluded. The caller is prerecorded synthetic speech from the pause and confirmation fixtures. Transcription and speech synthesis use live Deepgram. Booking extraction uses GPT-5.4 mini. The database is local mock inventory.

The browser ran in Edge at 1440 by 900. Presentation-only CSS condenses the controls and hides pricing, timing and disconnect controls to keep booking details visible. A sidebar explains each step. Application source was unchanged. The video retains the response pauses without time compression. Audio is captured from a browser AudioWorklet in continuous 4,096-sample blocks, including silence. A single clock anchor aligns it with the video. The encoder uses sample offsets without per-chunk wall-clock placement, resampling or loudness normalization.

The automated capture checked one initial draft for four under Priya, one reservation_committed trace event, capacity reduced by four seats and one booking, and the Call ended state. The saved trace accompanies the recording. The MP4 was decoded successfully after encoding. Representative frames were checked for readable booking details and the final receipt.

The older dropped-booking video remains linked in the README for interruption and recovery coverage.


## Audio verification

The earlier recording placed individual speech chunks using separate wall-clock timestamps. Its stored timeline contained 81 overlaps and 26 gaps over 5 ms. These measurements identified a recording defect, without establishing how much of the reported noise came from that defect.

The replacement captured 373 contiguous audio blocks with zero missing or overlapping sample ranges. The peak was 0.725 of full scale, without clipping. The encoded MP4 decoded successfully.

A separate live browser call ran without screenshot capture. Across 430 speech chunks there were zero scheduled overlaps and two within-response gaps over 5 ms, measuring approximately 19 ms and 109 ms. These gaps remain in the application and could cause brief stutters. The screen-recorded call had two gaps, with the largest approximately 80 ms. Provider and browser timing vary between calls.

This was a scheduling, continuity and clipping check. It does not establish the absence of audible hiss or other perceptual artifacts. Audio listening was unavailable in this session. Application playback code was unchanged.

## Reproduce the capture

Start an isolated demo server with live speech credentials and mock inventory. From the repository root, set NODE_PATH to the absolute front-end/node_modules directory, set DEMO_CAPTURE_DIR to an empty absolute output directory, and run node scripts/record_booking_demo.cjs followed by the server port. Set LIVE_AUDIO_CHECK=1 for a call without screenshots.

Encode with python scripts/encode_booking_demo.py followed by the capture directory, the output MP4 path and the absolute ffmpeg executable path. The encoder verifies sample continuity and decodes the resulting video. The capture checks the booking and writes audio.json, schedule.json and trace.json alongside the screenshots.

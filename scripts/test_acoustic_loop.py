import sounddevice as sd
import numpy as np
import time
import urllib.request
import json
from faster_whisper import WhisperModel

test_phrase = "AIVA, are you awake?"
print(f"1. Synthesizing phrase via Kokoro TTS: '{test_phrase}'...")

req_body = json.dumps({"text": test_phrase, "voice": "af_bella"}).encode('utf-8')
req = urllib.request.Request("http://127.0.0.1:5050/synthesize", data=req_body, headers={"Content-Type": "application/json"})
with urllib.request.urlopen(req) as resp:
    tts_data = resp.read()

# Kokoro returns raw PCM 24kHz float32 or wav
import io
import wave
wf = wave.open(io.BytesIO(tts_data), 'rb')
sr_tts = wf.getframerate()
n_frames = wf.getnframes()
audio_raw = wf.readframes(n_frames)
wf.close()

# convert to int16 or float32
audio_play = np.frombuffer(audio_raw, dtype=np.int16).astype(np.float32) / 32768.0

print(f"2. Audio ready ({len(audio_play)/sr_tts:.2f}s). Starting physical speaker playback & mic capture...")

sr_rec = 16000
duration = (len(audio_play) / sr_tts) + 1.0  # playback duration + 1s buffer

# Start recording
rec_data = sd.rec(int(duration * sr_rec), samplerate=sr_rec, channels=1, dtype='float32', device=1)

# Play audio through speakers
sd.play(audio_play, samplerate=sr_tts)
sd.wait()

rec_flat = rec_data.flatten()
rms = np.sqrt(np.mean(rec_flat**2))
peak = np.max(np.abs(rec_flat))
print(f"3. Mic capture complete: RMS={rms:.4f}, Peak={peak:.4f}")

print("4. Transcribing acoustic capture with faster-whisper...")
model = WhisperModel('base.en', device='cpu', compute_type='int8', cpu_threads=4)
segments, info = model.transcribe(rec_flat, beam_size=1)
transcription = ' '.join([s.text for s in segments]).strip()

print(f"5. ACOUSTIC CLOSED-LOOP RESULT: '{transcription}'")

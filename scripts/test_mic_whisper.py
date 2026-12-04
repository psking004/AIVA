import sounddevice as sd
import numpy as np
import time
from faster_whisper import WhisperModel

sr = 16000
duration = 3.0
print(f"Recording {duration}s from physical microphone (device 1)...")
audio = sd.rec(int(duration * sr), samplerate=sr, channels=1, dtype='float32')
sd.wait()
audio_flat = audio.flatten()
rms = np.sqrt(np.mean(audio_flat**2))
print(f"Captured: RMS={rms:.4f}, Peak={np.max(np.abs(audio_flat)):.4f}")

print("Loading faster-whisper base.en on CPU...")
t0 = time.time()
model = WhisperModel('base.en', device='cpu', compute_type='int8', cpu_threads=4)
print(f"Model loaded in {time.time()-t0:.2f}s")

segments, info = model.transcribe(audio_flat, beam_size=1)
text = ' '.join([s.text for s in segments]).strip()
print(f"Transcribed from physical microphone: '{text}'")

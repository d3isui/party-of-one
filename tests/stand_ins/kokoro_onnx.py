"""A stand-in for the kokoro-onnx package: a short beep instead of speech."""
import math


class Kokoro:
    def __init__(self, model, voices):
        self.args = (model, voices)

    def get_voices(self):
        return ["af_heart", "af_bella", "am_adam", "am_michael", "bf_emma", "bm_george", "bm_lewis"]

    def create(self, text, voice="af_heart", speed=1.0, lang="en-us"):
        n = 2400
        return [0.3 * math.sin(2 * math.pi * 440 * i / 24000) for i in range(n)], 24000

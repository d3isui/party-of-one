"""A stand-in for the qwen-tts package: the same calls, a short tone instead of speech.
What it was asked to do is appended to the file named by FAKE_QWEN_LOG. Like the real one, the
generating calls take one text or a list of them and give back one piece of sound for each."""
import json
import math
import os


def _log(**what):
    path = os.environ.get("FAKE_QWEN_LOG")
    if path:
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(what) + "\n")


def _tone(freq, seconds):
    return [0.3 * math.sin(2 * math.pi * freq * i / 24000) for i in range(int(24000 * seconds))]


def _each(x, n):
    return list(x) if isinstance(x, list) else [x] * n


class Qwen3TTSModel:
    def __init__(self, path, kwargs):
        self.path, self.kwargs = str(path), kwargs

    @classmethod
    def from_pretrained(cls, pretrained_model_name_or_path, **kwargs):
        _log(call="load", model=os.path.basename(str(pretrained_model_name_or_path)), device=str(kwargs.get("device_map")))
        return cls(pretrained_model_name_or_path, kwargs)

    def generate_voice_design(self, text, instruct, language=None, non_streaming_mode=True, **kwargs):
        texts = _each(text, 1)
        if os.environ.get("FAKE_QWEN_NO_BATCH") and len(texts) > 1:
            raise RuntimeError("batches are broken today")
        for t, ins in zip(texts, _each(instruct, len(texts))):
            _log(call="design", instruct=ins, language=_each(language, len(texts))[0], text=t, together=len(texts),
                 limit=kwargs.get("max_new_tokens"))
        return [_tone(220, 4.0) for _ in texts], 24000

    def create_voice_clone_prompt(self, ref_audio, ref_text=None, x_vector_only_mode=False):
        _log(call="prompt", ref=os.path.basename(str(ref_audio)), ref_text=ref_text, x_vector_only=x_vector_only_mode)
        return [{"ref": str(ref_audio)}]

    def generate_voice_clone(self, text, language=None, ref_audio=None, ref_text=None, x_vector_only_mode=False,
                             voice_clone_prompt=None, non_streaming_mode=False, **kwargs):
        texts = _each(text, 1)
        prompts = voice_clone_prompt if len(voice_clone_prompt) == len(texts) else voice_clone_prompt * len(texts)
        if os.environ.get("FAKE_QWEN_NO_BATCH") and len(texts) > 1:
            raise RuntimeError("batches are broken today")
        for t, p in zip(texts, prompts):
            _log(call="speak", text=t, voice=os.path.basename(p["ref"]), together=len(texts), limit=kwargs.get("max_new_tokens"))
        return [_tone(440, 0.25 + len(t) / 400) for t in texts], 24000

"""The scene painter: FLUX.2 [klein] 4B (Apache 2.0) in ComfyUI.

Unlike the place painter it accepts reference pictures, so a painting of the
moment can show the party and the people they are with as their portraits show
them. This builds the workflow that ComfyUI's own "Image Edit (FLUX.2 Klein 4B
Distilled)" template uses, node for node, for any number of references:

    each portrait -> scale -> VAE encode -> ReferenceLatent on the prompt
                                            (and on the zeroed-out negative)
    prompt -> CFGGuider(cfg 1) -> 4 steps, euler, Flux2Scheduler -> decode

With no references it is the plain text-to-image form of the same model.
"""
from __future__ import annotations

UNET = "flux-2-klein-4b-fp8.safetensors"
TEXT_ENCODER = "qwen_3_4b.safetensors"          # the same file the place painter uses
VAE = "flux2-vae.safetensors"
MAX_REFERENCES = 5
STEPS = 4


def scene_graph(prompt: str, references: list[tuple[str, float]], width: int, height: int, seed: int) -> dict:
    """API-format ComfyUI workflow. `references` are (name ComfyUI's LoadImage can open, megapixels to
    scale it to): the template uses 1.0; portraits are smaller than that and are left near their own size."""
    g: dict[str, dict] = {
        "1": {"class_type": "UNETLoader", "inputs": {"unet_name": UNET, "weight_dtype": "default"}},
        "2": {"class_type": "CLIPLoader", "inputs": {"clip_name": TEXT_ENCODER, "type": "flux2", "device": "default"}},
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": VAE}},
        "4": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["2", 0], "text": prompt}},
        "5": {"class_type": "ConditioningZeroOut", "inputs": {"conditioning": ["4", 0]}},
    }
    positive, negative = ["4", 0], ["5", 0]
    for i, (name, megapixels) in enumerate(references[:MAX_REFERENCES]):
        base = 100 + i * 10
        load, scale, enc, pos, neg = (str(base + k) for k in range(5))
        g[load] = {"class_type": "LoadImage", "inputs": {"image": name}}
        g[scale] = {"class_type": "ImageScaleToTotalPixels", "inputs": {
            "image": [load, 0], "upscale_method": "nearest-exact", "megapixels": float(megapixels), "resolution_steps": 1}}
        g[enc] = {"class_type": "VAEEncode", "inputs": {"pixels": [scale, 0], "vae": ["3", 0]}}
        g[pos] = {"class_type": "ReferenceLatent", "inputs": {"conditioning": positive, "latent": [enc, 0]}}
        g[neg] = {"class_type": "ReferenceLatent", "inputs": {"conditioning": negative, "latent": [enc, 0]}}
        positive, negative = [pos, 0], [neg, 0]
    g.update({
        "10": {"class_type": "CFGGuider", "inputs": {"model": ["1", 0], "positive": positive, "negative": negative, "cfg": 1.0}},
        "11": {"class_type": "RandomNoise", "inputs": {"noise_seed": seed}},
        "12": {"class_type": "KSamplerSelect", "inputs": {"sampler_name": "euler"}},
        "13": {"class_type": "Flux2Scheduler", "inputs": {"steps": STEPS, "width": width, "height": height}},
        "14": {"class_type": "EmptyFlux2LatentImage", "inputs": {"width": width, "height": height, "batch_size": 1}},
        "15": {"class_type": "SamplerCustomAdvanced", "inputs": {
            "noise": ["11", 0], "guider": ["10", 0], "sampler": ["12", 0], "sigmas": ["13", 0], "latent_image": ["14", 0]}},
        "16": {"class_type": "VAEDecode", "inputs": {"samples": ["15", 0], "vae": ["3", 0]}},
        "17": {"class_type": "SaveImage", "inputs": {"images": ["16", 0], "filename_prefix": "partyofone-scene"}},
    })
    return g

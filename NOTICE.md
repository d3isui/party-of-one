# Third-party content

The MIT licence in `LICENSE` covers the program code only. The game content and
fonts bundled with it are under their own licences, listed here.

## Game rules: System Reference Document 5.1

This work includes material taken from the System Reference Document 5.1
("SRD 5.1") by Wizards of the Coast LLC and available at
https://dnd.wizards.com/resources/systems-reference-document. The SRD 5.1 is
licensed under the Creative Commons Attribution 4.0 International License
available at https://creativecommons.org/licenses/by/4.0/legalcode.

The files in `partyofone/srd/data/` were converted from the structured SRD 5.1
data maintained by the Open5e project (https://open5e.com,
https://github.com/open5e/open5e-api, document `wizards-of-the-coast/srd-2014`)
with `tools/build_srd.py`. A handful of numeric tables that Open5e carries only
as prose (ability bonuses by ancestry, class skill lists, starting kits,
spell-slot progressions) are restated in `partyofone/srd/tables.py`.

Party of One is an independent project. It is not affiliated with, endorsed or
sponsored by Wizards of the Coast, and it does not use their trademarks or
any content outside the SRD.

## Fonts

Alegreya and Alegreya Sans, by Juan Pablo del Peral (Huerta Tipográfica), are
licensed under the SIL Open Font License 1.1. The licence texts are in
`partyofone/web/fonts/`.

## The built-in demo adventure

"The Drowned Bell" in `partyofone/llm/mock.py` is original to this project and
is covered by the project's MIT licence.

## Programs and models that Setup downloads

None of these are included in this repository. The Setup screen downloads them
to your machine at your request and runs them as separate programs. Each keeps
its own licence:

- **Ollama** (MIT) runs the language model. The model you choose has its own
  licence; `qwen3.8:27b` and `gemma4:26b` are Apache 2.0.
- **ComfyUI** (GPL-3.0), from github.com/Comfy-Org/ComfyUI, with **PyTorch**
  (BSD-style) and the Python packages its `requirements.txt` lists.
- **Z-Image Turbo** (Apache 2.0) by Tongyi-MAI, as repackaged for ComfyUI at
  huggingface.co/Comfy-Org/z_image_turbo.
- **FLUX.2 [klein] 4B** (Apache 2.0) by Black Forest Labs, the optional scene
  painter, in the fp8 form published for ComfyUI.
- **ACE Music v1 Flash** by ACE Studio (TimeDomain, Inc.), the optional music
  composer. Its weights are under the ACE Music v1 Flash Community License
  (not an open-source licence; read it before any use beyond playing at home);
  its code is Apache 2.0. Setup downloads it only when you ask.
- **Stable Audio Open 1.0** by Stability AI, the optional ambience recorder,
  under the Stability AI Community License (not an open-source licence), with
  the **T5-base** text encoder (Apache 2.0). Setup downloads them only when
  you ask.
- **Qwen3-TTS** (Apache 2.0) by the Alibaba Qwen team, the optional premium
  voice engine, through its **qwen-tts** package (Apache 2.0) and that
  package's requirements.
- **sherpa-onnx** (Apache 2.0) by the k2-fsa project, the optional
  speech-to-text engine behind "Speaking your turn", running **Whisper
  small.en** (MIT) by OpenAI in the form the sherpa-onnx project publishes.
  Setup downloads them only when you ask.
- **Kokoro-82M** (Apache 2.0) by hexgrad, through **kokoro-onnx** (MIT) by
  thewh1teagle. kokoro-onnx depends on **phonemizer** and **espeak-ng**, which
  are GPL-3.0; they are installed into the voice engine's own environment and
  run in its own process.

`partyofone/media/comfy_zimage_turbo.json` restates ComfyUI's published
Z-Image Turbo template in API form.

`partyofone/media/scene.py` builds the node graph of ComfyUI's published
"Image Edit (FLUX.2 Klein 4B Distilled)" template.

## Voice samples

A voice made from a recording copies that person's voice, whether the recording
comes from the microphone, from what was playing on the computer, or from a
file. Use your own voice, or one you have the right to use.

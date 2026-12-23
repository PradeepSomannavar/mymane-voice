# Third-Party Notices

This repository includes or downloads third-party open-source components under their respective licenses.

## Scicom Voice Isolator (`voice-isolator-cpu`)

- **Source**: https://huggingface.co/Scicom-intl/voice-isolator-cpu
- **Pinned Revision**: `e5799ee4a33539658cc349a6d1b063694e382e87`
- **License**: Apache License, Version 2.0
- **Usage**:
  - The streaming ONNX runtime logic in `apps/agent/isolator.py` is adapted from `voice_isolator/onnx_stream.py`.
  - The quantized ONNX weights (`step.onnx`, `enroll.onnx`, `config.json`) are downloaded at setup time into ignored `.local/voice-isolator/` by `scripts/voice_isolator_setup.py` with SHA-256 verification.

Licensed under the Apache License, Version 2.0 (the "License"); you may not use these files except in compliance with the License. You may obtain a copy of the License at:

http://www.apache.org/licenses/LICENSE-2.0

## Voicebot Decoy Sample (`voicebot_decoy.npy`)

- **Source**: LibriTTS-R (`train-clean-100`), redistributed with `Scicom-intl/voice-isolator-cpu` (`voice_isolator/resources/voicebot_decoy.npy`)
- **Citation**: Yuma Koizumi, Heiga Zen, Shigeki Karita, Yifan Ding, Kohei Yatabe, Nobuyuki Morioka, Michiel Bacchiani, Yu Zhang, Wei Han, Ankur Bapna, "LibriTTS-R: A Restored Multi-Speaker Text-to-Speech Corpus", Interspeech 2023. https://www.openslr.org/141/
- **License**: Creative Commons Attribution 4.0 International (CC BY 4.0) — https://creativecommons.org/licenses/by/4.0/
- **Changes (by upstream Scicom Voice Isolator)**: Cut to 4 seconds, resampled to 16 kHz, scaled to half full scale, and stored as 16-bit PCM (`int16`) NumPy array.
- **Usage**: Optional decoy speaker clip used only when `MYMANE_VOICE_ISOLATOR_MODE=voicebot` is enabled.

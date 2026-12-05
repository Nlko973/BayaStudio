# Baya Studio Web

[Русский README](README.ru.md)

![Version](https://img.shields.io/badge/version-3.0.0-9b72f2) ![Platform](https://img.shields.io/badge/platform-Windows-555) ![License](https://img.shields.io/badge/code-MIT-7e57c2)

**Local AI voice & video presentation studio.** Generate speech, narrated PowerPoint presentations, and MP4 videos on your computer. Baya is the default voice; custom Silero, Piper, and local VOICEVOX voice profiles are supported. No cloud TTS.

Baya Studio is a standalone application for Windows 10/11 x64. It does not depend on any previous video lecture project, scripts, cache, or virtual environment.

> **Language notice:** The application interface is in Russian. This README is in English. Speech synthesis supports multiple languages through compatible voice models.

## Quick Start

1. Download the [source ZIP](https://github.com/Nlko973/BayaStudio/archive/refs/heads/main.zip) and extract it to a permanent directory, such as `C:\BayaStudioWeb`.
2. Install [Python 3.11 or 3.12 x64](https://www.python.org/downloads/windows/) if it is not already installed.
3. Run `START.bat`. On the first launch, the application creates its own `.venv`, installs the CPU version of PyTorch and other dependencies, and downloads the official Silero model `v5_4_ru.pt`. An internet connection is required for this initial setup only. Run `SETUP.bat` to perform installation separately.
4. The local web interface opens in your browser. Keep the console open while the application is running. Press Ctrl+C in the console to stop it.
5. Install [LibreOffice](https://www.libreoffice.org/download/download-libreoffice/) for PPTX-to-MP4 conversion and visual slide previews. If you have PowerPoint but not LibreOffice, you can manually export your slides as PNG files and use the image-to-video mode. LibreOffice is not required for text-to-audio conversion, embedding narration into PPTX files, or creating videos from images.

If you already have a trusted copy of `v5_4_ru.pt`, you can copy it into the application's `models` directory to avoid downloading it again. This is optional: the application can download its own copy. Import `.pt` files only from trusted sources, as PyTorch models may contain executable code. You can disconnect from the internet after setup.

## Features and Export Modes

| Mode | Input | Output |
|---|---|---|
| Text-to-speech | Editor input, TXT, MD, DOCX | MP3 / WAV |
| Narrated PowerPoint | PPTX, speaker notes or a custom script | New PPTX with embedded MP3 audio on each slide |
| PowerPoint video presentation | PPTX and narration script | MP4, HD or Full HD |
| Video from images | JPG, JPEG, PNG and narration script | MP4, HD or Full HD |

### Narration Scripts

When importing a PPTX file, the editor uses speaker notes if available, or otherwise the text from slide shapes. You can edit the script for each slide manually or import it from TXT, MD, DOCX, or JSON. For TXT files, use numbered blocks:

```text
[Slide 1]
Hello! Today we will cover the basic concepts.

[Slide 2]
Let's look at a practical example.
```

Blocks can also be separated by a standalone `---` line. JSON arrays of strings or objects with a `text` field are supported as well. Numbers or array order correspond to the slides. The number of blocks must match the number of slides. An empty block means no narration; the duration of that frame is configured in the settings.

Images are initially sorted by filename (2.png before 10.png). Their order can be changed using the move-earlier and move-later buttons. The script is saved with the project and can be exported as TXT using the script download button.

### Voice and Performance Settings

Baya is the default voice. Other voices included in this Silero version are Xenia, Kseniya, and Aidar. Voice previews, speech speed, pauses, and 24/48 kHz sample rates are available.

The CPU thread setting controls Silero; Piper and VOICEVOX use their own settings. The Soft, Standard, and Fast presets change speed and pauses, but do not create a new voice model.

For a four-core CPU with eight logical threads, start with eight threads and compare performance with four. For faster video rendering, select 720p and the fast encoding preset. Performance depends on your computer and the length of the text. Silero runs on the CPU; a GPU is not required.

### Projects and Output Files

The Save button stores the project name, script, image order, and settings. Saved projects can be opened from the sidebar.

- Source files are copied to `workspace/<id>/assets`.
- Exported files are stored in `workspace/<id>/jobs/<id>/result.*` and can be downloaded directly from the browser.
- The `cache` directory contains generated audio fragments, which are reused when the text and settings match.

When a generation job is cancelled, the current fragment may finish before the job stops; already generated audio is preserved. Original files on disk are not overwritten.

To delete a project, stop the application and remove its corresponding `workspace/<id>` directory. This removes all output files and project copies. Do not delete the entire `workspace` directory if you want to keep your projects.

## Voice Manager and Built-in Guide

The My Voices section allows you to add local voice profiles that can be used in all four export modes. Baya remains the default. Use the language filter to find imported voices. Select a voice and use the preview button in the workspace; a sample is automatically selected for the model's language.

### Supported Engines

- **Silero:** Import a compatible `.pt` package (torch.package format, `tts_models/model`, with an `apply_tts` method), then specify its language, name, and speaker ID. Examples: `v3_en` / `en_0` or `v4_ua` / `mykyta`. Arbitrary `.pt` files, including unrelated TTS weights or training checkpoints, are not supported.
- **Piper:** After installing the main application, run `INSTALL_PIPER.bat` once. Import the `.onnx` model and matching `.onnx.json` configuration, specify the language, and enter a numeric speaker ID (0 for a single-speaker model; see `speaker_id_map` for multi-speaker models). Piper is installed separately from PyPI. Synthesis itself does not require internet access.
- **VOICEVOX:** Install the official CPU version of the editor or engine. Start its local server at `127.0.0.1:50021`, use the local voice discovery button in My Voices, select a style, and add it. Keep VOICEVOX running while using its voices.

The application does not train or clone voices from recordings. It imports compatible pretrained models or registers local voice styles. Imported models are copied to `models/custom`; voice profiles are stored in `models/voices.json`.

Deleting a profile does not delete the model files. To remove unused models, stop the application and make sure the relevant directory is not referenced in `voices.json` before deleting it. If a project references a removed profile, select another voice before generating audio.

### Voice Libraries

| Language | Libraries |
|---|---|
| Russian | [Silero](https://github.com/snakers4/silero-models#text-to-speech) · [Piper Russian](https://huggingface.co/rhasspy/piper-voices/tree/main/ru/ru_RU) |
| English | [Silero v3_en](https://models.silero.ai/models/tts/en/v3_en.pt) · [Piper English](https://huggingface.co/rhasspy/piper-voices/tree/main/en) |
| Ukrainian | [Silero v4_ua](https://models.silero.ai/models/tts/ua/v4_ua.pt) · [Piper Ukrainian](https://huggingface.co/rhasspy/piper-voices/tree/main/uk/uk_UA) |
| Japanese | [VOICEVOX](https://voicevox.hiroshiba.jp/) · [VOICEVOX Engine](https://github.com/VOICEVOX/voicevox_engine) |

Additional resources: [Piper engine](https://github.com/OHF-Voice/piper1-gpl) and [Piper voice samples](https://rhasspy.github.io/piper-samples/). Check the official VOICEVOX website for its engine and character-specific terms.

## Limitations

- PPTX-to-MP4 conversion renders slides as static images. Original animations, transitions, and embedded videos are not reproduced. Layouts may differ slightly from PowerPoint because of LibreOffice rendering, missing fonts, or other rendering differences. Hidden slides may cause a frame-count mismatch; unhide them or import images manually.
- PPTX narration adds audio and configures autoplay and automatic slide advancement without modifying the original file. Existing audio and animations are preserved, so check for overlapping narration. The embedded audio structure has been tested, but playback and timing in desktop Microsoft PowerPoint on Windows have not been verified.
- Long text is split into smaller fragments, which may introduce minor differences in intonation. Abbreviations and numbers can be written as they should be spoken. Baya Studio is a local TTS application, not an AI script generator.
- The source archive includes BAT launchers, not a standalone EXE. Neural model weights and Python packages are not bundled; they are installed during setup.

## Testing

API and export tests cover MP3 generation, PNG-to-MP4 conversion, PPTX-to-MP4 conversion, and the embedded PPTX audio structure using test audio. JavaScript syntax has also been checked. Windows setup, real neural speech synthesis, and desktop PowerPoint playback remain unverified in the original test environment.

See [TESTS.md](TESTS.md) for the full test report.

## Privacy and Security

The server listens only on `127.0.0.1`. The interface does not use CDNs, analytics, or cloud APIs. VOICEVOX connects only to `127.0.0.1:50021`. Links in the built-in guide open when clicked.

Initial setup downloads public dependencies and model weights only. The application does not upload text or presentations. For sensitive documents, work offline after setup, bearing in mind that office documents may contain external links.

Project files and cached audio remain on your disk and are not encrypted by the application. Do not expose the local server to the network.

## Upgrading from 2.0

This is a standalone version. Extract it into a new directory. If needed, copy the `workspace` and `models` directories from your previous Baya Studio installation. No video lecture files are required. Voices installed manually in other applications are not detected automatically.

## License and Credits

The original application source code is licensed under the [MIT License](LICENSE). Voice models, optional engines, and third-party packages retain their respective licenses. No model weights are bundled.

- [Silero Team](https://github.com/snakers4/silero-models): the `v5_4_ru` model is licensed under CC BY-NC (noncommercial use with attribution). Contact the rights holder for commercial use.
- [Piper](https://github.com/OHF-Voice/piper1-gpl): the engine is GPL-3.0; individual voice models have separate license terms.
- [VOICEVOX](https://voicevox.hiroshiba.jp/): consult the official engine and character-specific terms.
- [Microsoft Open XML documentation](https://learn.microsoft.com/en-us/office/open-xml/presentation/how-to-add-an-audio-to-a-slide-in-a-presentation): reference for embedding audio in PowerPoint slides.

See [CHANGELOG.md](CHANGELOG.md) for version history.

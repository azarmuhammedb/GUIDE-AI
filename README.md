# GuideAI

GuideAI is a Windows desktop helper. It looks at a screenshot of the active app
window and uses a local AI model to suggest a few steps. Screenshots and chat
stay on this PC; the AI engine listens only on `127.0.0.1`.

## Install and run the Windows app

1. Download and run `GuideAI-Setup-0.4.0.exe` from the project's
   [GitHub Releases](https://github.com/azarmuhammedb/GUIDE-AI/releases) page.
2. Follow the setup steps, then open GuideAI from the Start menu or desktop.
3. The first launch downloads about 2.75 GB of model files. Keep the PC online
   and leave several GB of free disk space. Later launches can work offline.

## System requirements

- Windows 10 or 11, 64-bit.
- At least 8 GB of RAM; 16 GB is recommended, especially when using the CPU.
- About 8 GB of free disk space for the app, downloaded model and working files.
- Internet access for the first model download.
- An NVIDIA GPU is optional. GuideAI uses it when a compatible CUDA runtime is
  included and available; otherwise it uses the CPU.

## Run from source (for developers)

1. Install Python 3.11 or newer.
2. Open PowerShell in this folder and run:

   ```powershell
   py -3.11 -m venv .venv
   .\.venv\Scripts\Activate.ps1
   python -m pip install -r requirements.txt
   ```

3. Put the official llama.cpp Windows x64 CPU runtime files in `runtime\cpu`.
   For an NVIDIA PC, you can also put the matching CUDA 12 runtime files in
   `runtime\cuda`. Keep each runtime's DLL files next to `llama-server.exe`.
4. Run `python main.py`.

If model setup fails, use **Retry** after fixing the reported problem. The log
file is `%LOCALAPPDATA%\GuideAI\logs\guideai.log`.

## Build the app and installer

These steps are for the developer who prepares a release. Users installing the
finished app do not need Python or PowerShell.

1. Stage the CPU runtime and, if needed, the CUDA runtime as described above.
2. Install the Python build requirements in the developer virtual environment:
   `python -m pip install pyinstaller`.
3. Run `build_windows.ps1`. The app folder is created at `dist\GuideAI`.
4. Install Inno Setup, then compile `GuideAI.iss` with `ISCC.exe`.
5. The installer is written to `installer\GuideAI-Setup-0.4.0.exe`.

The `v0.4.0` Git tag also triggers a GitHub Actions build that stages the
pinned llama.cpp CPU runtime and publishes the installer to the repository's
Releases page.

The installer contains the app and llama.cpp runtime. It downloads the Qwen model
the first time the user opens GuideAI. Test the installer on a clean Windows PC
before sharing it.

## Third-party notices

- The Qwen3-VL 4B GGUF model and vision projector are from
  [Qwen on Hugging Face](https://huggingface.co/Qwen/Qwen3-VL-4B-Instruct-GGUF).
  The upstream repository declares Apache-2.0. GuideAI downloads the pinned
  revision `bdc46888d3da9c4578c765ca9eb9f5a385a64e6c` on first launch.
- llama.cpp is from [ggml-org/llama.cpp](https://github.com/ggml-org/llama.cpp)
  and is distributed under the MIT License. The release's version and notices
  are listed in `THIRD_PARTY_NOTICES.md`.
- The licence for GuideAI's own source code has not been selected yet. It is
  separate from the Qwen model and llama.cpp licences.

## Privacy reminder

GuideAI captures the active app window when you send a question, press **I did
it**, or press **I'm stuck**. Avoid using it while passwords, banking pages, or
private messages are visible. The screenshot is sent only to the local
llama.cpp server on this computer; there is no cloud AI fallback.

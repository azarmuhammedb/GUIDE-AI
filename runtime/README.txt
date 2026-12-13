GuideAI Windows runtime staging
===============================

Use the official ggml-org/llama.cpp release b13171:
https://github.com/ggml-org/llama.cpp/releases/tag/b13171

Required CPU files:
  runtime/cpu/llama-server.exe
  plus every DLL from llama-b13171-bin-win-cpu-x64.zip

Optional NVIDIA files:
  runtime/cuda/llama-server.exe
  plus every DLL from llama-b13171-bin-win-cuda-12.4-x64.zip and
  cudart-llama-bin-win-cuda-12.4-x64.zip

The NVIDIA build is optional. Do not put a CUDA-only executable in runtime/cpu.
The app tries CUDA when NVIDIA tools are available, then falls back to CPU if
the CUDA engine cannot start. Keep each build's DLLs in that build's folder.

The app binds the engine to 127.0.0.1 on port 9931 only. Release and licence
information is in ../THIRD_PARTY_NOTICES.md.

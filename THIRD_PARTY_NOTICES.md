# GuideAI third-party notices

## Qwen3-VL model

GuideAI downloads these files from `Qwen/Qwen3-VL-4B-Instruct-GGUF` at revision
`bdc46888d3da9c4578c765ca9eb9f5a385a64e6c`:

- `Qwen3VL-4B-Instruct-Q4_K_M.gguf`
- `mmproj-Qwen3VL-4B-Instruct-Q8_0.gguf`

The upstream model repository declares the Apache License 2.0. See the
[upstream repository and licence information](https://huggingface.co/Qwen/Qwen3-VL-4B-Instruct-GGUF).
The weights are downloaded to the user's local application data folder and are
not included in the installer.

## llama.cpp

The bundled Windows runtime is downloaded from the official
[ggml-org/llama.cpp release b13171](https://github.com/ggml-org/llama.cpp/releases/tag/b13171).
It is distributed under the MIT License. Copyright (c) 2023-2026 the ggml
authors. The full license text is available in the upstream
[llama.cpp LICENSE file](https://github.com/ggml-org/llama.cpp/blob/master/LICENSE).

The CPU runtime is `llama-b13171-bin-win-cpu-x64.zip`. The optional NVIDIA
runtime is `llama-b13171-bin-win-cuda-12.4-x64.zip`, with
`cudart-llama-bin-win-cuda-12.4-x64.zip` alongside it for the CUDA runtime DLLs.
Keep all DLLs from each archive beside its `llama-server.exe`.

## GuideAI

The licence for GuideAI's own source code has not been selected. It is separate
from the third-party licences listed above.

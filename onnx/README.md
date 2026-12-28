# ONNX example

Example integration with ONNX for custom model embedding.

Setup the project using:
```
make venv
```

Place an ONNX embedding model in `models/embedding/` - `model.onnx` along with `tokenizer.json`,
`tokenizer_config.json`, `config.json` and optionally `special_tokens_map.json`. The embedding of the
first token is used, so choose a model with CLS pooling, for example
[bge-small-en-v1.5](https://huggingface.co/BAAI/bge-small-en-v1.5):
```
mkdir -p models/embedding && cd models/embedding
curl -fLO https://huggingface.co/BAAI/bge-small-en-v1.5/resolve/main/onnx/model.onnx
curl -fL --remote-name-all "https://huggingface.co/BAAI/bge-small-en-v1.5/resolve/main/{tokenizer,tokenizer_config,config,special_tokens_map}.json"
cd ../..
```

Run with an activated venv (`. ./.venv/bin/activate`):
```
python -m example
```

This example uses draive 0.118 on Python 3.14 - onnxruntime does not ship Python 3.15 wheels yet.

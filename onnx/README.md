# ONNX

Text embedding with a model running locally in onnxruntime. Shows how to provide a model of your own:
the rest of an application uses `TextEmbedding` and does not know where it comes from.

## What it shows

| Feature | Where |
| --- | --- |
| Providing `TextEmbedding` with own implementation, batched and off the event loop | `src/integrations/onnx.py` |
| Loading a model when a scope opens | `src/integrations/onnx.py` |
| Using it the same way as any other provider | `src/example/__main__.py` |
| Testing without the model | `tests/test_embedding.py` |

This example uses draive 0.118 on Python 3.14 - onnxruntime does not ship Python 3.15 wheels yet.

## Setup

Run `make venv` and activate the environment with `. ./.venv/bin/activate`.

Place an ONNX embedding model in `models/embedding/` - `model.onnx` along with `tokenizer.json`,
`tokenizer_config.json` and `config.json`. The embedding of the first token is used, so choose a model
with CLS pooling, for example [bge-small-en-v1.5](https://huggingface.co/BAAI/bge-small-en-v1.5):

```
mkdir -p models/embedding && cd models/embedding
curl -fLO https://huggingface.co/BAAI/bge-small-en-v1.5/resolve/main/onnx/model.onnx
curl -fL --remote-name-all "https://huggingface.co/BAAI/bge-small-en-v1.5/resolve/main/{tokenizer,tokenizer_config,config}.json"
cd ../..
```

## Running

```
make example
```

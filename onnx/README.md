# ONNX example

Example integration with ONNX for custom model embedding.

Setup the project using:
```
make venv
```

Place an ONNX embedding model (with its tokenizer) in `models/embedding/` - the example loads
`models/embedding/model.onnx` - and run with an activated venv:
```
python -m example
```

This example uses draive 0.118 on Python 3.14 - onnxruntime does not ship Python 3.15 wheels yet.

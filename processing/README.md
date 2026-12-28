# Processing

Analysis of a PDF document in steps: each page is transcribed by a multimodal model out of its text
and picture, then the model explores the transcription until it knows enough about the subject.
Shows how to build a pipeline when an agent deciding about everything is not what you need.

## What it shows

| Feature | Where |
| --- | --- |
| Joining steps into a pipeline | `src/example/__main__.py` |
| Own steps, passing results on as artifacts | `src/features/transcription.py`, `analysis.py` |
| Sending images to a model | `src/features/transcription.py` |
| A loop which the model ends with a tool, limited in case it does not | `src/features/analysis.py` |
| Tools using the state of a step, telling the model about its mistakes | `src/features/analysis.py` |
| A tool asking a model with a changed configuration | `src/features/analysis.py` |
| Retrying a step | `src/features/transcription.py`, `analysis.py` |
| Blocking libraries used without holding everything else | `src/integrations/pdf.py` |
| Testing a pipeline with a scripted model | `tests/test_processing.py` |

## Setup

Run `make venv` and activate the environment with `. ./.venv/bin/activate`. Fill `.env` with
`GEMINI_API_KEY`.

## Running

```
make example SUBJECT="Your analysis subject here" PDF_PATH="./example.pdf"
```

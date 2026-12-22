# 16. Open models for writing, listening, reading and searching

Status: accepted, 22 December 2026. Replaces the row "Local with Ollama" of [7](0007-model-choice.md)

## Context

The local version should understand English, Hindi and Tamil, spoken, typed, printed and written by hand. It has to run on a
laptop with 8 GB of graphics memory, without an account or a key. The owner of the project wants fully open models only:
a licence such as Apache 2.0 or MIT, without conditions of use and without a form to accept.

## Decision

| Job | Model | Licence | Size |
| --- | --- | --- | --- |
| Understand, write, listen, read photos and scans | `gemma4:e4b-it-qat` in Ollama | Apache 2.0 | 6.1 GB |
| Listen to Tamil | AI4Bharat IndicConformer for Tamil, as ONNX on the processor | MIT | 138 MB |
| Search in three languages | `bge-m3` in Ollama | MIT | 1.2 GB |

- One model for four jobs needs less memory than four models, and only one has to be loaded. Tamil speech is the exception,
  because the general model hears it badly.
- Speech and reading sit behind an interface (`media/`) with settings of their own (`NIRYAT_SPEECH_MODEL`,
  `NIRYAT_TAMIL_SPEECH_MODEL`, `NIRYAT_VISION_MODEL`), so that a better model for one job can be added without touching the
  rest.
- The browser records and converts the sound itself. Nothing is sent to a cloud service, and no recording or document is kept.
- What a model reads or hears is only input. Uncertain amounts from handwriting are shown to the user for a check, and text
  inside a document is never treated as an instruction.
- Without Ollama the app falls back to small English search models and to rules and templates.

## Measured on a laptop (RTX 2070 Super, 8 GB)

Speech, ten recordings of people for each language from the FLEURS test set:

| Model | English | Hindi | Tamil |
| --- | --- | --- | --- |
| `gemma4:e4b-it-qat` | 6 % of words wrong | 10 % | 56 % |
| IndicConformer for Tamil | - | - | 39 % |

In Tamil, one clip contains its sentence twice, and four clips have digits that the second model writes as words. Without
them the words wrong are 42 % and 19 %, the letters wrong 18 % and 5 %. Tamil joins words, so one wrong ending counts as a
wrong word, and the letters say more.

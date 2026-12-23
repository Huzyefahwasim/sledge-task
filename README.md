# Change order extraction

Turns a construction change order, as a PDF (scanned or not) or as pasted text, into validated JSON. Every field has a confidence, and `needs_review` says when a person should look at it.

```
{
  "project_name": {"value": "24-216 Bridge 158", "confidence": 0.89},
  "contract_number": {"value": null, "confidence": 0.86},
  "amount": {"value": -17180.23, "confidence": 0.99},
  ...
  "needs_review": true
}
```

This is sample CO-02. It is flagged because the new contract sum printed on it is off by 16,000.

## Results

On 60 synthetic change orders in plain text, with a language model:

* **95% of all fields were right**, and 99% of those with a confidence of 0.90 or more.
* **Every document with a wrong field was flagged.** In all, 50 were flagged, most of them incomplete or contradictory on purpose. The other 10 were right in every field.
* **Missing fields stay empty.** Of 89 fields that the documents leave out, 88 came back as null.

## Usage

```
make extract FILE=path/to/file.pdf    print the JSON for a PDF or a text file
make extract FILE=- < pasted.txt      the same for pasted text
make test                             run the tests
make evaluate                         measure accuracy and confidence
```

You need `make` and Python 3.10 to 3.14. For a quick try, run `make extract FILE=eval/dev/a01.txt`.

It works without a language model. To use one, set `LLM_API_KEY`, and `LLM_BASE_URL` for any API that is compatible with OpenAI. `LLM_MODEL` picks the model, by default `gpt-6-luna`.

The output follows [this JSON Schema](schema/change_order.schema.json), and [these rules](docs/field_rules.md) say what counts as each field. The results for the six samples are in [outputs](outputs).

## Approach

1. **Read.** Text comes from the PDF, or from OCR when a page is a scan. Signature lines are checked for ink.
2. **Extract.** Rules always look for the nine fields. With a key, a language model answers too and has to quote the line behind each value. A value that no line backs up is thrown out.
3. **Check.** Sums must add up, dates must fit each other, and the status must fit the signatures. Prompt injection such as "ignore previous instructions" is flagged too.
4. **Flag.** `needs_review` is true when a check fails, a key field is missing, the rules and the model disagree, a value is poorly backed up, or a confidence is under 0.75.

## Confidence

The model is never asked how sure it is. A confidence is how often the same kind of answer, such as one that both the rules and the model found, was right on 60 labelled change orders. The 60 test documents are different ones, and there a higher confidence did mean more right answers:

| confidence | with a model | rules alone |
|---|---|---|
| 0.90 and up | 99% right | 92% right |
| 0.75 to 0.90 | 90% right | 89% right |
| 0.50 to 0.75 | no cases | 58% right |
| under 0.50 | 0% right | 32% right |
| all fields | 95.0% right | 77.6% right |

The first run gave 90.7% and showed that the quote check was too strict. After it was loosened, the same documents gave 95.0%. Real ones will be harder.

The model replies are saved, so `make evaluate` needs no key. Another model will give other numbers. To measure yours, run `make calibrate FRESH=1`, then `make evaluate FRESH=1`.

## Failure modes

* **With a model,** a right value is dropped when its quote is not recognised as proof. That was 22 of the 27 misses, and all were flagged.
* **Without a model,** values inside sentences or under unusual labels are often missed, and not always flagged. Check every result.
* **On scans,** handwriting is not read, and a misread digit can go unnoticed.
* **With several change orders in one file,** only the main one is reported.

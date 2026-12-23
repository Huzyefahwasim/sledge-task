# Change order extraction

Turns a construction change order, as a PDF or as pasted text, into validated JSON. Every field has a confidence, and `needs_review` says when a person should look at it.

```
{
  "project_name": {"value": "24-216 Bridge 158", "confidence": 0.89},
  "contract_number": {"value": null, "confidence": 0.86},
  "amount": {"value": -17180.23, "confidence": 0.99},
  ...
  "needs_review": true
}
```

## Usage

```
make extract FILE=path/to/file.pdf    print the JSON for a PDF or a text file
make extract FILE=- < pasted.txt      the same for pasted text
make samples                          read the PDFs in samples/ and write outputs/
make test                             run the tests
make evaluate                         measure accuracy and confidence
```

You need `make` and Python 3.10 to 3.14. The first run installs the packages into `.venv`. For a quick try, run `make extract FILE=eval/dev/a01.txt`.

It works without a language model. To use one, set `LLM_API_KEY`, and `LLM_BASE_URL` for any API that is compatible with OpenAI. `LLM_MODEL` picks the model, by default `gpt-6-luna`.

## Approach

1. **Read.** Text comes from the PDF, or from text recognition when a page is a scan. Signature lines are checked for ink.
2. **Extract.** A set of rules always looks for the nine fields. With a key, a language model answers too and has to quote the line behind each value. A value that no line backs up is thrown out. What the document does not say stays null.
3. **Check.** Sums have to add up, dates and days have to fit each other, and the status has to fit the signatures.
4. **Flag.** `needs_review` is true when a check fails, a key field is missing, the rules and the model disagree, or a confidence is under 0.75.

The output follows [this JSON Schema](schema/change_order.schema.json). The results for the six samples are in [outputs](outputs).

## Confidence

A confidence is a measured share: how often answers of the same kind were right on 60 labelled change orders. A kind is, for example, a value printed next to its label, or one that both the rules and the model found. This is how it held up on 60 other change orders:

| confidence | rules alone | with a model |
|---|---|---|
| under 0.50 | 32% right | 0% right |
| 0.50 to 0.75 | 58% right | none |
| 0.75 to 0.90 | 89% right | 90% right |
| over 0.90 | 92% right | 99% right |
| all fields | 77.6% right | 95.0% right |

With a model, 50 of the 60 documents were flagged. All 22 with a wrong field were among them, and the 10 that passed were fully right. Many of the 60 lack a key fact or contradict themselves on purpose. Without a model, 3 of the 5 that passed had a mistake, so treat that result as a first draft.

These change orders are made up, so expect lower numbers on real ones. The model column comes from saved replies, and another model will give other numbers. The first run gave 90.7% with a model. It showed that correct values were being thrown out, so that rule was changed and the set was run again.

## Known limits

* Without a model, a value inside a sentence or under an unusual label is often missed. It is then null with a low confidence.
* Handwriting is not read. The program only sees that a line is signed.
* On a poor scan, a misread digit is only caught when the figures on the page have to add up.
* A change that is described in several places can come back with a part missing.
* Only the main change order in a file is reported.
* English only. 03/04/2025 is read as March 4 unless the document shows otherwise.

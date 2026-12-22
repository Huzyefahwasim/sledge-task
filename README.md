# Change order extraction

This reads a construction change order, as a PDF or as pasted text, and prints one JSON object. Every field has a value and a confidence, and `needs_review` says whether a person should look at the document before anyone relies on it.

```
$ make extract FILE=samples/CO-02.pdf
{
  "project_name": {
    "value": "24-216 Bridge 158",
    "confidence": 0.89
  },
  "contract_number": {
    "value": null,
    "confidence": 0.87
  },
  ...
  "amount": {
    "value": -17180.23,
    "confidence": 0.99
  },
  ...
  "needs_review": true
}
review: 676,835.23 changed by -17,180.23 is 659,655.00, but the new contract sum is printed as 643,655.00
```

The last line goes to standard error, so standard output only ever holds the JSON. The sample PDFs are not in the repo (more on that below), but `make extract FILE=eval/dev/a01.txt` works right after cloning.

## Running it

You need `make` and Python 3.10 to 3.14. The first run sets up `.venv`, which takes a minute and about 500 MB, most of it for reading scanned pages. After that nothing needs the network unless you switch the model on.

```
make extract FILE="path/to/change order.pdf"    print the JSON
make extract FILE=- < pasted.txt                the same for pasted text
make explain FILE=...                           also show the line every value came from
make samples                                    read samples/*.pdf again and write outputs/
make test                                       run the tests
make evaluate                                   measure accuracy and confidence
```

`make explain` puts a word in front of every confidence that says how the value was found: `confirmed` in more than one place, `label` next to its label, `wording` in a sentence, `worked out` from other figures, `contested` with a second value that fits nearly as well, `blank` an empty space on the form, `open` still to be decided, `unread` mentioned but not found, `absent` not mentioned at all.

It works without a language model. With a key it asks one as well:

| variable | what it does | default |
|---|---|---|
| `LLM_API_KEY` | switches the model on | not set |
| `LLM_BASE_URL` | any server that speaks the OpenAI chat API | `https://api.openai.com/v1` |
| `LLM_MODEL` | the model to ask | `gpt-6-luna` |

With a key set, the text of the document goes to that server, along with pictures of pages that are scanned or have signature lines. If the server cannot be reached or refuses the key, the run says so and carries on without it. The program reads the key from the environment and never prints or stores it.

## How it works

Change order PDFs hide things. Values are typed on top of a blank form as annotations, scans carry a text layer full of mistakes, and a signature is ink. So every page is flattened first, which makes typed values part of it. A scanned page is straightened and read again from its picture when its text layer cannot be trusted. Tick boxes are found as drawings, and signature lines are checked for ink. What comes out is rows of cells with positions, and that is how a value is matched with the label beside it or above it.

Then two readers go over it. The first is a set of rules. It looks for labels, for sentences such as "will be increased by" and for signature lines, and scores what it finds by where it stands. A total on the change order form counts for more than a total on a supplier's quote or in a log of older changes. The second reader is a language model, used when there is a key. It gets the same text and has to copy the words that prove each value. If the quote is not in the document, or does not say what the model claims, the value is thrown out, unless the rules found the same one on their own. Names are judged a little less strictly: the quote has to be real, but the name may stand somewhere else on the page.

For each field there are up to three possible answers: what the model says, what the rules say, and null. The one with the best record in that situation is reported, and that record is its confidence. When the two readers contradict each other, the document goes to a person as well, unless the rules were in doubt between two values and the model picked one of them.

A change order repeats itself, and the checks use that. The sum before plus the change must give the sum after. Items must add up to the total, and a quantity times its unit price must give the line. The completion date must move by the days that were added. Figures must match the amount in words, the date must fit the contract date and today, and "approved" or "pending" must fit the signatures. A second change order form in the same file is pointed out, and so are the usual ways of slipping the program an order ("ignore the previous instructions"). The document goes to a person when a check fails, when the project, number, date or amount is missing, or when a confidence is under 0.75. The reasons are printed on standard error in plain words.

[docs/field_rules.md](docs/field_rules.md) says what each field means, down to the awkward cases. The rules, the model and the labels all follow that page. The output is described by [schema/change_order.schema.json](schema/change_order.schema.json), and a value the schema does not allow is never reported.

## How I know the confidence means something

A confidence here comes from counting. There are several kinds of answer: found next to its label, read out of a sentence, printed in two places, both readers agree, the readers differ, and so on. On 60 labelled change orders, `eval/calibrate.py` counted how often each kind was right, field by field. The share that was right is the confidence, mixed with the share over all fields, which weighs as much as ten examples. That matters most where a kind is rare for a field. Nothing goes above 0.99.

That can be tested. The figures below come from 60 other change orders. They were set aside from the start and first run when the program was finished, and nothing in it was changed because of what they showed.

How many of the 60 came out right, field by field. For the last column every document was turned into crooked, grainy page pictures and read back from those.

| field | rules alone | with a model | rules alone, on scans |
|---|---|---|---|
| `project_name` | 46 of 60 | 60 of 60 | 44 of 60 |
| `contract_number` | 54 of 60 | 57 of 60 | 49 of 60 |
| `change_order_number` | 47 of 60 | 53 of 60 | 46 of 60 |
| `date` | 46 of 60 | 50 of 60 | 46 of 60 |
| `requested_by` | 43 of 60 | 53 of 60 | 43 of 60 |
| `description` | 45 of 60 | 54 of 60 | 39 of 60 |
| `amount` | 38 of 60 | 52 of 60 | 37 of 60 |
| `schedule_impact_days` | 53 of 60 | 58 of 60 | 53 of 60 |
| `approval_status` | 46 of 60 | 53 of 60 | 44 of 60 |
| all fields | 77.4% | 90.7% | 74.3% |

And how often a value was right at each level of confidence:

| confidence | rules alone | with a model | rules alone, on scans |
|---|---|---|---|
| under 0.50 | 32% right (103 fields) | 4% right (49 fields) | 31% right (105 fields) |
| 0.50 to 0.75 | 58% right (38 fields) | none | 63% right (38 fields) |
| 0.75 to 0.85 | 85% right (53 fields) | 100% right (3 fields) | 81% right (53 fields) |
| 0.85 to 0.90 | 91% right (64 fields) | 100% right (3 fields) | 87% right (62 fields) |
| 0.90 to 0.95 | 89% right (91 fields) | 75% right (4 fields) | 82% right (96 fields) |
| 0.95 to 1.00 | 94% right (191 fields) | 100% right (481 fields) | 90% right (186 fields) |

On average the confidence is off by 0.04 without a model, by 0.02 with one and by 0.06 on scans.

A document goes to a person when one of its confidences is under 0.75. Without a model, that line catches 86 of the 122 wrong fields and stops 55 of the 418 right ones. With a model it catches 47 of the 50 wrong fields and stops 2 of the 490 right ones.

Together with the checks, 55 of the 60 documents go to a person without a model, and of the 5 that pass only 2 are right in all nine fields. So treat the rules on their own as a first draft. With a model, 14 pass and 13 of those are right in all nine fields. That still sounds like a lot of paper for a person, but 24 of these 60 change orders lack a key fact and 12 contradict themselves, on purpose. Of those 12, 10 are caught by a check and not just by a low confidence.

What these figures do not show:

* The labelled change orders are made up, 240 of them in four sets: two for writing the rules, one for the counts and one for this test. Real paper is messier, so expect lower numbers on your own files. Some of the documents used for the counts were looked at while the checks were being written. The test set was not.
* The figures with a model rest on saved replies in `eval/replies`, and another model will give other numbers. `make calibrate FRESH=1` followed by `make evaluate FRESH=1` asks and counts again with the model behind your key, and that is the first thing to do before trusting these numbers with it.
* A name counts as right when at least 85% of its letters match, a description when at least 70% of its words or letters do. Numbers, dates and the status have to be exact.
* A confidence is about one field. Nine fields at 0.95 each still leave a fair chance that one of them is wrong.

## What goes wrong

* Most forms never say who asked for the change. The program then gives null, but it cannot always tell "not there" from "there and not found".
* Without a model, what the rules do not recognise stays null, and that is their usual way to be wrong. A price or a name behind its label is easy. One in the middle of a sentence, or behind a label nobody thought of, is often missed. In the test the amount was missed in 18 of 60 change orders and wrong in 4. The nulls have a confidence of about 0.3, so a person hears about them. The wrong ones are worse, because three of the four had a high confidence.
* The model's quotes are judged strictly. When it is right but copies a line that does not plainly say so, the value is dropped, and only the printed reason mentions it. That was 47 of the 50 fields that came out wrong with a model.
* When a change is described under several headings or in a table, a part of the description can be missing. What is there is true, but it is not complete.
* Handwriting is not read. The program sees that there is ink on a signature line, not whose name it is. A date or a sum written by hand is lost, and a stamp on a scan can pass for a signature.
* On a poor scan, a digit that is misread is only caught when the page prints figures that have to add up. A lone amount can be wrong without a warning, and a printed line right beside a figure can be read as a 1. Blanks get lost too, as in "embankmentas" in the description of CO-03.
* When a file holds several change orders, only the main one is reported. A second form is pointed out and the file goes to a person. A letter or an email about another change order is not.
* The checks compare the page with itself. If it says 5 days twice and the parties agreed on 15, nothing here will notice.
* It is written for change orders in English. 03/04/2025 is March 4 unless the document shows that it puts the day first.

## The six samples

| | amount | days | status | goes to a person because |
|---|---|---|---|---|
| CO-01 | 1,779.00 | 0 | pending | the contract is dated almost seven months after the change order |
| CO-02 | -17,180.23 | 0 | pending | the new contract sum is 16,000.00 lower than the figures above it give |
| CO-03 | 780,000.00 | 20 | approved | nothing, it passes |
| CO-04 | -18,542.00 | 90 | pending | the box for who asked for the change is empty |
| CO-05 | 1,097.27 | 0 | pending | two places describe the change, each in its own words |
| CO-06 | 77,583.00 | null | pending | the items add up to 78,043.00, which is 460.00 more than the total. Who asked and how many days could not be read, and an email says to go ahead while a signature is missing |

The outputs are in `outputs/`. Beside each JSON file there is a `.notes.txt` with the line every value was taken from. Two of the calls can be argued about: in CO-05 and CO-06 a company is named on the form, but nowhere as the one that asked for the change, so `requested_by` is null.

The PDFs themselves are not in the repo, because they carry names, phone numbers and email addresses. Put them into `samples/` as `CO-01.pdf` to `CO-06.pdf` to run `make samples`.

## Where things are

```
changeorder/          the program: pdf.py and layout.py read pages, readers/ holds one reader for each field,
                      llm.py and proof.py ask the model and check its quotes, checks.py compares, confidence.py picks the answer
schema/, docs/        the JSON Schema and what each field means
outputs/              the six samples: the JSON, and notes on where each value came from
eval/                 the labelled change orders, the saved replies and the scripts that measure
tests/                run them with make test
```

The rules in `readers/` are long. Most of that is word lists and odd layouts, collected so that the program is of use without a key. If you only care about the path with a model, start with `llm.py`, `proof.py` and `pipeline.py`.

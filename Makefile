# The first target that needs Python sets up a virtual environment in .venv. What that prints
# goes to standard error, so "make extract FILE=form.pdf > form.json" writes nothing but JSON.

ifeq ($(OS),Windows_NT)
PYTHON ?= python
PY := .venv/Scripts/python
else
PYTHON ?= python3
PY := .venv/bin/python
endif

# Take the name as it was typed, because file names like "CO 4 $12,650.pdf" do occur.
override FILE := $(value FILE)
export FILE

MAKEFLAGS += --no-print-directory

.PHONY: help named extract explain samples test evaluate evaluate-scans calibrate

help:
	@echo "make extract FILE=path/to/file.pdf   print the JSON for one change order (PDF or text)"
	@echo "make extract FILE=-                  the same for text that is pasted or piped in"
	@echo "make explain FILE=path/to/file.pdf   the same, and show where every value came from"
	@echo "make samples                         read the PDFs in samples/ and write outputs/ (put the PDFs there first)"
	@echo "make test                            run the tests"
	@echo "make evaluate                        measure accuracy and confidence on the test set"
	@echo "make evaluate-scans                  the same documents printed, scanned and read back (ten minutes)"
	@echo "make calibrate                       count the confidence table again"
	@echo
	@echo "evaluate and calibrate use saved model replies. Add FRESH=1 to ask the model behind LLM_API_KEY."

# Comes first, so that nobody waits for the setup only to learn that FILE is missing.
named:
	@test -n "$$FILE" || { echo "error: name the file to read, for example: make $(MAKECMDGOALS) FILE=path/to/file.pdf" >&2; exit 2; }

extract: named .venv/ready
	@$(PY) -m changeorder -- "$$FILE"

explain: named .venv/ready
	@$(PY) -m changeorder --explain -- "$$FILE"

samples: .venv/ready
	@$(PY) -m changeorder.batch samples outputs

test: .venv/ready
	@$(PY) -m pytest -q

evaluate: .venv/ready
	@$(PY) eval/evaluate.py test
	@echo
	@$(PY) eval/evaluate.py test --model $(if $(FRESH),--fresh)

evaluate-scans: .venv/ready
	@$(PY) eval/evaluate.py test --scans

calibrate: .venv/ready
	@$(PY) eval/calibrate.py $(if $(FRESH),--fresh)

.venv/ready: requirements.txt
	@$(PYTHON) -c "import sys; sys.exit(sys.version_info < (3, 10))" >&2 || { echo "error: Python 3.10 to 3.14 is needed. Add one to the command, for example PYTHON=python3.12" >&2; exit 2; }
	@echo "setting up .venv, this happens once and takes a minute" >&2
	@$(PYTHON) -m venv --clear .venv >&2
	@$(PY) -m pip install --quiet --disable-pip-version-check -r requirements.txt >&2 || { echo "error: a package could not be installed. If Python is newer than 3.14, add an older one to the command, for example PYTHON=python3.12" >&2; exit 2; }
	@touch $@

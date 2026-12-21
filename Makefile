VENV ?= .venv
PY := $(VENV)/bin/python

.PHONY: help install test gui clean

help: ## Show this help
	@grep -E '^[a-z]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-8s %s\n", $$1, $$2}'

$(PY):
	python3 -m venv $(VENV)

install: $(PY) ## Create .venv and install pdfsm (editable) into it
	$(PY) -m pip install -q -e .

test: install ## Run the test suite
	$(PY) -m unittest discover -s tests -v

gui: install ## Start the browser UI
	$(VENV)/bin/pdfsm gui

clean: ## Remove the venv and build artefacts
	rm -rf $(VENV) build dist src/*.egg-info

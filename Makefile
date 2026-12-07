.PHONY: install sut test-pw test-py perf chaos-rca dashboard lint

PYTHON ?= python

install:
	$(PYTHON) -m pip install -r requirements.txt
	npm install
	npx playwright install chromium firefox

sut:
	$(PYTHON) -m uvicorn sut.app:app --host 127.0.0.1 --port 8000 --reload

test-pw:
	npx playwright test

test-py:
	$(PYTHON) -m pytest ai_qe/tests -v

perf:
	$(PYTHON) perf/run_load_check.py

chaos-rca:
	$(PYTHON) -m ai_qe.run_chaos_demo

dashboard:
	$(PYTHON) -m ai_qe.export_dashboard

lint:
	npx tsc --noEmit
	$(PYTHON) -m ruff check sut ai_qe perf

.PHONY: test run panel export docker clean

PY ?= python3

test:            ## Run the backend test suite (114 tests)
	cd backend && $(PY) -m unittest discover -s tests -v

run:             ## Start the live API + front end on http://127.0.0.1:8787
	cd backend && $(PY) run.py --port 8787 --reset

export:          ## Regenerate frontend/demo-data.js from the seeded database
	$(PY) backend/tools/export_demo.py

panel: export    ## Rebuild the single-file offline app and standalone report
	$(PY) tools/build_panel.py

docker:          ## Build the container image
	docker build -t jayprophit/ai-supply-chain:latest .

clean:           ## Remove caches and generated artefacts
	find . -name "__pycache__" -type d -prune -exec rm -rf {} +
	rm -rf backend/data backend/tests/_out.txt

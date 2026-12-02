.PHONY: check test lint plan shorts clean

check: lint test

lint:
	python3 -m tools.lint_plan

test:
	python3 -m pytest tests/ -q

plan:
	python3 -m tools.batch --all --dry-run

# the first week of uploads
shorts:
	python3 -m tools.batch --all --limit 6 --workers 3 --skip-existing

clean:
	rm -rf out __pycache__ */__pycache__ .pytest_cache

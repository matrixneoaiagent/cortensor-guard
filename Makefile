.PHONY: install test demo serve doctor clean

install:
	python3 -m venv .venv
	. .venv/bin/activate && pip install -e ".[dev]"

test:
	. .venv/bin/activate && pytest -q

demo:
	. .venv/bin/activate && python -m cortensor_guard demo

demo-pretty:
	. .venv/bin/activate && python -m cortensor_guard demo --pretty

serve:
	. .venv/bin/activate && python -m cortensor_guard serve --port 8088

doctor:
	. .venv/bin/activate && python -m cortensor_guard doctor

clean:
	rm -rf runs/*.json runs/*.jsonl .pytest_cache

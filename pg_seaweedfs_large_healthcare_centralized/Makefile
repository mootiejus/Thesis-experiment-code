SHELL := /bin/bash

.PHONY: generate up down wait reset load run-one run-all

generate:
	bash scripts/generate_assets.sh

up:
	bash scripts/up.sh

wait:
	bash scripts/wait.sh

down:
	bash scripts/down.sh

reset:
	bash scripts/reset_db.sh all

load:
	bash scripts/load_fixture.sh $(TYPE) $(TARGET_BYTES)

run-one:
	python3 tools/run_scenario.py --record-type $(TYPE) --target-bytes $(TARGET_BYTES) --operation $(OPERATION) --repeat $(or $(REPEAT),1)

run-all:
	python3 tools/run_all.py --repeat $(or $(REPEAT),1)

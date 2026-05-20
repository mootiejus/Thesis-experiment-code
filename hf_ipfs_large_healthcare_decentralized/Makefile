SHELL := /bin/bash

.PHONY: generate up down clean full-clean install-deps tidy-chaincode create-channel deploy-chaincode ipfs-smoke run-one run-all validate

generate:
	python3 tools/generate_assets.py

up:
	bash scripts/up.sh

down:
	bash scripts/down.sh

clean:
	bash scripts/clean.sh

full-clean:
	bash scripts/full_clean.sh

install-deps:
	docker compose up -d caliper
	docker compose exec -T --user root caliper rm -rf node_modules
	docker compose exec -T --user "$$(id -u):$$(id -g)" caliper npm ci

tidy-chaincode:
	bash scripts/tidy_chaincode.sh

create-channel:
	bash scripts/create_channel.sh

deploy-chaincode:
	bash scripts/deploy_chaincode.sh

ipfs-smoke:
	bash scripts/smoke_ipfs.sh

run-one:
	python3 tools/run_scenario.py --record-type $(TYPE) --target-bytes $(TARGET_BYTES) --operation $(OPERATION) --repeat $(or $(REPEAT),1)

run-all:
	python3 tools/run_all.py --repeat $(or $(REPEAT),1)

validate:
	python3 -m py_compile tools/generate_assets.py tools/parse_caliper.py tools/run_scenario.py tools/run_all.py
	docker compose config >/dev/null
	docker compose up -d caliper
	docker compose exec -T caliper node --check caliper/workloads/upload.js
	docker compose exec -T caliper node --check caliper/workloads/read.js
	docker compose exec -T caliper node --check caliper/workloads/ipfs_client.js
	docker compose exec -T caliper node --check caliper/workloads/fixtures.js
	docker compose exec -T caliper node --check caliper/workloads/status.js

SIM ?= iPhone 17

.PHONY: check project ui beacon
check:
	mkdir -p .build
	swiftc tests/main.swift iphone/Demo.swift shared/Probe.swift -o .build/check
	.build/check

project:
	xcodegen generate

ui: project
	xcodebuild -quiet -scheme PocketBank -derivedDataPath .build/sim -destination 'platform=iOS Simulator,name=$(SIM)' -parallel-testing-enabled NO test

beacon: project
	xcodebuild -quiet -scheme PocketBeacon -derivedDataPath .build/mac -destination 'platform=macOS' build
	open .build/mac/Build/Products/Debug/PocketBeacon.app

PYTHON ?= python3
.PHONY: bank-test signin-test
bank-test:
	$(PYTHON) -m pytest -q tests/server

signin-test:
	mkdir -p .build
	swiftc iphone/ParentLogin.swift iphone/Family.swift tests/signin/main.swift -o .build/signin-client
	PYTHONPATH=. $(PYTHON) tests/signin/browser.py

STICK_PYTHON ?= .build/stick/tools/bin/python
export PLATFORMIO_CORE_DIR ?= $(CURDIR)/.build/stick/pio
.PHONY: stick simulator simulator-dist stick-test
stick:
	$(STICK_PYTHON) -m platformio run -d firmware

simulator:
	$(STICK_PYTHON) firmware/sim/build.py

simulator-dist: simulator
	cp .build/stick/Penny-Flurry.html docs/Penny-Flurry.html

stick-test: simulator
	node firmware/tests/simulator.mjs
	$(STICK_PYTHON) firmware/tests/host.py
	PYTHONPATH=. $(PYTHON) firmware/tests/protocol.py

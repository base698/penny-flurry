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

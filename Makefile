CC ?= cc
CFLAGS ?= -O2 -g
WARN = -std=c17 -Wall -Wextra -Wpedantic
VERSION = $(shell cat VERSION)
DEFINES = -DJARVIS_VERSION='"$(VERSION)"'
# Strict POSIX/XSI feature sets hide O_NOFOLLOW and SIGWINCH in Apple's SDK.
ifeq ($(shell uname -s),Darwin)
DEFINES += -D_DARWIN_C_SOURCE
endif
COMMON = src/main.c src/alternates.c src/dashboard.c src/departure.c src/doctor.c src/https.c src/names.c src/projects.c \
         src/overview.c src/receipt.c src/report.c src/rules.c src/screen.c \
         src/shell.c src/ssh.c src/snapshot.c src/local_check.c src/changes.c src/missing.c \
         src/modules.c src/store.c src/sweep.c src/terminal.c src/workspace.c
HEADERS = $(wildcard src/*.h)
SRC = src/git.c $(COMMON)

j: $(SRC) $(HEADERS) VERSION
	$(CC) $(CPPFLAGS) $(DEFINES) $(CFLAGS) $(WARN) $(SRC) $(LDFLAGS) -o $@

.PHONY: test clean unit demo demo-receipt
demo-receipt: j
	python3 -B scripts/demo_receipt.py

demo: j
	python3 -B scripts/demo.py --live

j-mock: tests/mock_git.c $(COMMON) $(HEADERS) VERSION
	$(CC) $(CPPFLAGS) $(DEFINES) $(CFLAGS) $(WARN) tests/mock_git.c $(COMMON) $(LDFLAGS) -o $@

j-state-faults: tests/state_faults.h $(SRC) $(HEADERS) VERSION
	$(CC) $(CPPFLAGS) $(DEFINES) $(CFLAGS) $(WARN) -include tests/state_faults.h $(SRC) $(LDFLAGS) -o $@

j-link-owners: tests/link_owners.h $(SRC) $(HEADERS) VERSION
	$(CC) $(CPPFLAGS) $(DEFINES) $(CFLAGS) $(WARN) -include tests/link_owners.h $(SRC) $(LDFLAGS) -o $@

unit: j-mock
	python3 -B tests/mock.py ./j-mock

test: j j-state-faults j-link-owners unit demo-receipt
	python3 -B tests/receipt.py ./j
	python3 -B tests/advertisement_validation.py ./j
	python3 -B tests/reply_faults.py ./j
	python3 -B tests/target_drift.py ./j
	python3 -B tests/receipt_worktree_drift.py ./j
	python3 -B tests/workspace.py ./j
	python3 -B tests/json_unicode.py ./j
	python3 -B tests/named_sessions.py ./j
	python3 -B tests/forget_project.py ./j
	python3 -B tests/git_settings.py ./j
	python3 -B tests/changes.py ./j
	python3 -B tests/resume_drift.py ./j
	python3 -B tests/resume_inspection.py ./j
	python3 -B tests/linked_git.py ./j
	python3 -B tests/dashboard.py ./j
	python3 -B tests/dashboard_changes.py ./j
	python3 -B tests/terminal.py ./j
	python3 -B tests/overview.py ./j
	python3 -B tests/departure.py ./j
	python3 -B tests/departure_unknown.py ./j
	python3 -B tests/named_departure.py ./j
	python3 -B tests/nested_damage.py ./j
	python3 -B tests/departure_transition.py ./j
	python3 -B tests/departure_drift.py ./j
	python3 -B tests/ignored_directory.py ./j
	python3 -B tests/shallow.py ./j
	python3 -B tests/local_upstream.py ./j
	python3 -B tests/conflicts.py ./j
	python3 -B tests/alternates.py ./j
	python3 -B tests/rules.py ./j
	python3 -B tests/local_check.py ./j
	python3 -B tests/missing.py ./j
	python3 -B tests/safety.py ./j
	python3 -B tests/ignore_case.py ./j
	python3 -B tests/process.py ./j
	python3 -B tests/signals.py ./j
	python3 -B tests/ssh_command.py ./j
	python3 -B tests/https_certificate.py ./j
	python3 -B tests/broken_pipe.py ./j
	python3 -B tests/projects.py ./j
	python3 -B tests/stored_formats.py ./j
	python3 -B tests/state_temp_recovery.py ./j
	python3 -B tests/state_file_limit.py ./j
	python3 -B tests/state_faults.py ./j-state-faults
	python3 -B tests/state_umask.py ./j
	python3 -B tests/state_links.py ./j ./j-link-owners
	python3 -B tests/doctor.py ./j
	python3 -B tests/shell.py ./j
	python3 -B tests/sweep.py ./j
	python3 -B tests/sweep_drift.py ./j
	python3 -B tests/sweep_guards.py ./j
	python3 -B tests/sweep_failure.py ./j
	python3 -B tests/push_destination.py ./j
	python3 -B tests/saved_env.py ./j

clean:
	rm -f j j-mock j-state-faults j-link-owners j-fuzz

PREFIX ?= $(HOME)/.local
DESTDIR ?=
export PREFIX DESTDIR

.PHONY: install uninstall dist check-format
install: j
	sh scripts/local-install.sh install

uninstall:
	sh scripts/local-install.sh uninstall

dist:
	python3 -B scripts/dist.py

check-format:
	python3 -B scripts/check-format.py

# Seeded mutation of the parsers. The same build and values repeat the same inputs.
FUZZ_SEED ?= 1
FUZZ_COUNT ?= 3000
FUZZ_SANITIZE ?= -fsanitize=address,undefined -fno-sanitize-recover=all -fno-omit-frame-pointer

j-fuzz: tests/fuzz.c $(filter-out src/main.c,$(COMMON)) $(HEADERS) VERSION
	$(CC) $(CPPFLAGS) $(DEFINES) $(CFLAGS) $(FUZZ_SANITIZE) $(WARN) tests/fuzz.c $(filter-out src/main.c,$(COMMON)) $(LDFLAGS) -o $@

.PHONY: fuzz fuzz-long
fuzz: j-fuzz
	./j-fuzz $(FUZZ_SEED) $(FUZZ_COUNT)

fuzz-long: FUZZ_COUNT = 200000
fuzz-long: fuzz

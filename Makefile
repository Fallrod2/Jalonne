CC ?= cc
CFLAGS ?= -O2 -g
WARN = -std=c17 -Wall -Wextra -Wpedantic
VERSION = $(shell cat VERSION)
DEFINES = -DJARVIS_VERSION='"$(VERSION)"'
# Strict POSIX/XSI feature sets hide O_NOFOLLOW and SIGWINCH in Apple's SDK.
ifeq ($(shell uname -s),Darwin)
DEFINES += -D_DARWIN_C_SOURCE
endif
COMMON = src/main.c src/alternates.c src/dashboard.c src/departure.c src/doctor.c src/https.c src/lfs.c src/names.c src/projects.c \
         src/overview.c src/receipt.c src/report.c src/rules.c src/screen.c \
         src/shelf.c src/shell.c src/ssh.c src/snapshot.c src/local_check.c src/changes.c src/missing.c \
         src/letters.c src/links.c src/modules.c src/rewrites.c src/store.c src/sweep.c src/terminal.c src/workspace.c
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

# One script per line, in the order a serial `make test` runs them. Each runs as
# the target test-NAME, possibly at the same time as the others under `make -j`:
# it must write only to its own temporary directory. Leave out
# tests/distribution.py, which fails if anything changes the checkout meanwhile.
TEST_SCRIPTS = \
	tests/check_reference.py \
	tests/cut_replies.py \
	tests/receipt.py \
	tests/receipt_branch_remote.py \
	tests/receipt_next_step.py \
	tests/receipt_operation.py \
	tests/lfs_pointer.py \
	tests/script_line_end.py \
	tests/checkout.py \
	tests/outside_links.py \
	tests/idle_filters.py \
	tests/advertisement_validation.py \
	tests/reply_faults.py \
	tests/target_drift.py \
	tests/receipt_worktree_drift.py \
	tests/workspace.py \
	tests/json_unicode.py \
	tests/error_codes.py \
	tests/json_errors.py \
	tests/git_required.py \
	tests/git_unfinished.py \
	tests/unfinished_queries.py \
	tests/named_sessions.py \
	tests/forget_project.py \
	tests/git_settings.py \
	tests/changes.py \
	tests/resume_drift.py \
	tests/pause_drift.py \
	tests/resume_inspection.py \
	tests/unfinished.py \
	tests/linked_git.py \
	tests/submodule_folder.py \
	tests/submodule_push.py \
	tests/submodule_settings.py \
	tests/submodule_branches.py \
	tests/dashboard.py \
	tests/dashboard_changes.py \
	tests/dashboard_stale.py \
	tests/compact_view.py \
	tests/terminal.py \
	tests/terminal_scroll.py \
	tests/overview.py \
	tests/sweep_view.py \
	tests/departure.py \
	tests/departure_unknown.py \
	tests/commit_dates.py \
	tests/frozen_refs.py \
	tests/terminal_escape.py \
	tests/ownership.py \
	tests/deleted_folder.py \
	tests/named_departure.py \
	tests/nested_damage.py \
	tests/departure_transition.py \
	tests/departure_advice.py \
	tests/departure_drift.py \
	tests/departure_processes.py \
	tests/departure_shelf.py \
	tests/ignored_directory.py \
	tests/shallow.py \
	tests/local_upstream.py \
	tests/same_remote.py \
	tests/same_remote_tags.py \
	tests/conflicts.py \
	tests/scan_advice.py \
	tests/alternates.py \
	tests/rules.py \
	tests/local_check.py \
	tests/missing.py \
	tests/missing_index.py \
	tests/safety.py \
	tests/ignore_case.py \
	tests/branch_case.py \
	tests/process.py \
	tests/program_path.py \
	tests/bare_repository.py \
	tests/remote_settings.py \
	tests/signals.py \
	tests/ssh_command.py \
	tests/ssh_questions.py \
	tests/connection_hint.py \
	tests/https_certificate.py \
	tests/https_replies.py \
	tests/broken_pipe.py \
	tests/projects.py \
	tests/stored_formats.py \
	tests/state_temp_recovery.py \
	tests/state_file_limit.py \
	tests/state_faults.py \
	tests/state_umask.py \
	tests/state_links.py \
	tests/doctor.py \
	tests/shell.py \
	tests/saved_commit.py \
	tests/saved_path.py \
	tests/sweep.py \
	tests/sweep_drift.py \
	tests/rewritten_refs.py \
	tests/sweep_processes.py \
	tests/sweep_reason.py \
	tests/sweep_guards.py \
	tests/sweep_failure.py \
	tests/push_destination.py \
	tests/saved_env.py \

# Tests create UTF-8 paths and arguments even when the runner uses a legacy locale.
export PYTHONUTF8 = 1
TEST_TARGETS = $(TEST_SCRIPTS:tests/%.py=test-%)
TEST_BINARIES = ./j
test-state_faults: TEST_BINARIES = ./j-state-faults
test-state_links: TEST_BINARIES = ./j ./j-link-owners

.PHONY: $(TEST_TARGETS)
test: j j-state-faults j-link-owners unit demo-receipt $(TEST_TARGETS)

$(TEST_TARGETS): test-%: tests/%.py j j-state-faults j-link-owners
	python3 -B $< $(TEST_BINARIES)

clean:
	rm -f j j-mock j-state-faults j-link-owners j-fuzz

PREFIX ?= $(HOME)/.local
DESTDIR ?=
export PREFIX DESTDIR

.PHONY: install uninstall dist check-format
install: j
	sh scripts/local-install.sh install '$(VERSION)'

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

CC ?= cc
CFLAGS ?= -O2 -g
WARN = -std=c17 -Wall -Wextra -Wpedantic
COMMON = src/main.c src/departure.c src/rules.c src/dashboard.c src/terminal.c src/report.c src/receipt.c src/snapshot.c src/store.c src/workspace.c
HEADERS = $(wildcard src/*.h)
SRC = src/git.c $(COMMON)

j: $(SRC) $(HEADERS)
	$(CC) $(CPPFLAGS) $(CFLAGS) $(WARN) $(SRC) $(LDFLAGS) -o $@

.PHONY: test clean unit
j-mock: tests/mock_git.c $(COMMON) $(HEADERS)
	$(CC) $(CPPFLAGS) $(CFLAGS) $(WARN) tests/mock_git.c $(COMMON) $(LDFLAGS) -o $@

unit: j-mock
	python3 -B tests/mock.py ./j-mock

test: j unit
	python3 -B tests/receipt.py ./j
	python3 -B tests/workspace.py ./j
	python3 -B tests/dashboard.py ./j
	python3 -B tests/terminal.py ./j
	python3 -B tests/departure.py ./j
	python3 -B tests/rules.py ./j
	python3 -B tests/safety.py ./j
	python3 -B tests/process.py ./j

clean:
	rm -f j j-mock

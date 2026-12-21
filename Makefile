CC ?= cc
CFLAGS ?= -O2 -g
WARN = -std=c17 -Wall -Wextra -Wpedantic
SRC = src/git.c src/report.c src/receipt.c

j: $(SRC) src/git.h src/report.h
	$(CC) $(CPPFLAGS) $(CFLAGS) $(WARN) $(SRC) $(LDFLAGS) -o $@

.PHONY: test clean unit
j-mock: tests/mock_git.c src/report.c src/receipt.c src/git.h src/report.h
	$(CC) $(CPPFLAGS) $(CFLAGS) $(WARN) tests/mock_git.c src/report.c src/receipt.c $(LDFLAGS) -o $@

unit: j-mock
	python3 -B tests/mock.py ./j-mock

test: j unit
	python3 -B tests/receipt.py ./j

clean:
	rm -f j j-mock

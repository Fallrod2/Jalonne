"""Compare the check IDs, statuses and JSON codes in the sources with the English guides.

Nothing here names a check, its statuses or its source file, so a new check needs its table
row only. The checks of a command are the calls of check() and check_at() in the functions
that it can reach, directly or in a helper that receives the ID. A status held in a variable
is followed to its assignments, a call to its return values, so let each check have a
variable of its own. Whatever cannot be read this way is reported, never skipped.
"""
from functools import lru_cache
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
# The guide whose table lists the checks of a command in src/main.c.
GUIDES = {"departure": "docs/departure.md", "receipt": "docs/specifications/receipt.md",
          "doctor": "docs/doctor.md", "spec": "docs/specifications/local-check.md"}
ADVICE = "docs/doctor.md"  # Its first table repeats the IDs in plain text.
SWEEP = "docs/sweep.md"
CODES = "docs/specifications/codes.md"
STATE = r"\b(?:PASS|FAIL|WARNING|SKIPPED|UNKNOWN)\b"
LITERAL = r'"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])+\''
CHECK = r"\bcheck(?:_at)?\("
REPORT = "src/report.c"  # Defines check() and check_at().
ROW = r"^\| `([a-z_]+)` \| ([A-Z]+(?:, [A-Z]+)*) \|"


class Unreadable(Exception):
    """The source no longer has the form that this test understands."""


class Function:
    def __init__(self, file, result, name, parameters, body):
        self.file, self.name, self.result, self.body = file, name, result, body
        self.parameters = arguments(parameters)
        self.checks = len(re.findall(CHECK, body))
        self.calls = [(call[1], arguments(body, call.end() - 1))
                      for call in re.finditer(r"\b(\w+)\(", body)]
        # A name after a dot or an arrow is a member. Any other can be a callback.
        self.words = set(re.findall(r"(?<![\w.>])[a-z_]\w*", re.sub(LITERAL, "", body)))


def arguments(text, at=0):
    """Split the parenthesis that opens at an offset."""
    depth, start, parts = 0, at + 1, []
    for token in re.compile(LITERAL + r"|[][(){},]").finditer(text, at):
        depth += (token[0] in "([{") - (token[0] in ")]}")
        if not depth or (token[0] == "," and depth == 1):
            parts.append(" ".join(text[start:token.start()].split()))
            start = token.end()
        if not depth:
            return parts
    raise Unreadable("a parenthesis is never closed")


@lru_cache(maxsize=None)
def functions(file, text):
    """All functions of a file. Each starts, opens and closes in the first column."""
    text = re.sub(LITERAL + r"|/\*.*?\*/", lambda m: " " if m[0][0] == "/" else m[0], text,
                  flags=re.S)
    found = [Function(file, *parts) for parts in re.findall(
        r"^(\w[\w *]*?)(\w+)(\([^;{}]*\))\n\{\n(.*?)^\}", text, re.S | re.M)]
    if file != REPORT and len(re.findall(CHECK, text)) != sum(f.checks for f in found):
        raise Unreadable(f"{file}: a check is outside every recognized function")
    return found


class Source:
    def __init__(self, files):
        self.files, self.named = files, {}
        for file, text in files.items():
            for function in functions(file, text) if file.endswith(".c") else ():
                self.named.setdefault(function.name, []).append(function)

    def find(self, name, file):
        """What a function name means in one file, or None."""
        found = self.named.get(name, [])
        return next((f for f in found if f.file == file),
                    next((f for f in found if "static" not in f.result), None))

    def reachable(self, command):
        entry = re.search(rf'\{{"{command}", (\w+), "', self.files["src/main.c"])
        waiting, seen = [self.find(entry[1], "src/main.c") if entry else None], set()
        if not waiting[0]:
            raise Unreadable(f"src/main.c: the function of j {command} was not found")
        while waiting:
            function = waiting.pop()
            if function not in seen:
                seen.add(function)
                waiting += filter(None, (self.find(w, function.file) for w in function.words))
        return sorted(seen, key=lambda f: (f.file, f.name))

    def states(self, text, function, caller=None, seen=frozenset()):
        """Every status that an expression can have in a function.

        For a helper, caller is the calling function and the arguments it passes."""
        text = re.sub(r"[\w.>-]+(?:\[[^]]*\])? [=!]= " + STATE, "", text)  # A comparison.
        found = set(re.findall(STATE, text))
        for access, name, call in re.findall(r"(->|\.|\b)\b([a-z_]\w*)(\(?)", text):
            if (function, name) in seen:
                continue
            values = []  # (expression, function, caller)
            declared = f"enum state {name}"
            if call:
                other = self.find(name, function.file)
                if other and other.result.endswith("enum state "):
                    values += [(v, other, None)
                               for v in re.findall(r"\breturn ([^;]*);", other.body)]
            elif access:
                if declared + ";" in self.files[function.file]:
                    values += [(v, function, caller) for v in re.findall(
                        rf"(?:->|\.){name} = ([^;]*);", self.files[function.file])]
            elif declared in function.parameters:
                if caller:
                    values.append((caller[1][function.parameters.index(declared)], caller[0], None))
            elif re.search(rf"\benum state [^;]*\b{name}\b", function.body):
                values += [(arguments(f"({v})")[0], function, caller) for v in re.findall(
                    rf"(?<![\w.>]){name}(?:\[[^]]*\])* = ([^;]*);", function.body)]
                for called, passed in function.calls:  # Set through a pointer.
                    other = self.find(called, function.file)
                    if other and f"&{name}" in passed:
                        target = other.parameters[passed.index(f"&{name}")].split("*")[-1]
                        values += [(v, other, None)
                                   for v in re.findall(rf"\*{target} = ([^;]*);", other.body)]
            for value in values:
                found |= self.states(*value, seen | {(function, name)})
        return found

    def ids(self, text, function):
        """The IDs in an expression: literals, or an element of a constant list."""
        names = re.fullmatch(r"(\w+)\[.*\]", text)
        if names:
            names = re.search(rf"\b{names[1]}\[\] = \{{([^}}]*)\}}", self.files[function.file])
            text = names[1] if names else ""
        found = re.findall(r'"([a-z_]+)"', text)
        if not found:
            raise Unreadable(f"{function.file}: {function.name}() has a check with no readable ID")
        return found

    def checks(self, command, reached):
        """{ID: {status: file}} for one command."""
        found = {}
        for function in reached:
            for name, passed in function.calls:
                if name not in ("check", "check_at") or function.file == REPORT:
                    continue
                callers, key = [None], f"const char *{passed[1]}"
                if key in function.parameters:  # A helper. Its callers have the IDs.
                    at = function.parameters.index(key)
                    callers = [(f, values) for f in reached for called, values in f.calls
                               if called == function.name and self.find(called, f.file) is function]
                for caller in callers:
                    scope, text = (caller[0], caller[1][at]) if caller else (function, passed[1])
                    states = self.states(passed[2], function, caller)
                    for check in self.ids(text, scope):
                        if not states:
                            raise Unreadable(f"{scope.file}: {check} has no readable status")
                        found.setdefault(check, {}).update(dict.fromkeys(states, scope.file))
        if not found:
            raise Unreadable(f"src: no check recognized for j {command}")
        return found


def differences(guide, documented, emitted, what):
    """Sentences for the values that only one side has. emitted is {value: source file}."""
    twice = {value for value in documented if documented.count(value) > 1}
    return ([f"{guide}: {what}{v} is missing, {emitted[v]} has it"
             for v in sorted(set(emitted) - set(documented))] +
            [f"{guide}: {what}{v} is listed, no source has it"
             for v in sorted(set(documented) - set(emitted))] +
            [f"{guide}: {what}{v} is listed twice" for v in sorted(twice)])


def compare(files):
    """Every difference between the sources and the guides, as sentences."""
    source, problems = Source(files), []
    known, seen = {}, set()
    for command, guide in GUIDES.items():
        reached = source.reachable(command)
        seen.update(reached)
        checks = source.checks(command, reached)
        files_of = {key: next(iter(states.values())) for key, states in checks.items()}
        rows = re.findall(ROW, files[guide], re.M)
        problems += differences(guide, [key for key, _ in rows], files_of, "check ")
        for key, states in rows:
            if key in checks:
                problems += differences(guide, states.split(", "), checks[key], f"{key} status ")
        if guide == ADVICE:
            plain = re.findall(r"^\| ([a-z_]+) \|", files[guide], re.M)
            problems += differences(guide, plain, files_of, "advice for ")
        for key, states in checks.items():
            known.setdefault(key, set()).update(states)
    for named in source.named.values():
        problems += [f"{f.file}: {f.name}() has a check that no command in GUIDES reaches"
                     for f in named if f.checks and f not in seen and f.file != REPORT]

    label = source.find("sweep_status", "src/sweep.c")
    labels = re.findall(r'"([A-Z]+)"', label.body if label else "")
    if not labels:
        raise Unreadable("src/sweep.c: sweep_status() has no readable status")
    problems += differences(SWEEP, re.findall(r"^\| ([A-Z]+) \|", files[SWEEP], re.M),
                            dict.fromkeys(labels, "src/sweep.c"), "status ")

    header = files["src/codes.h"]
    codes = dict(re.findall(r'^#define (CODE_\w+) "([a-z_]+)"$', header, re.M))
    if not codes or len(codes) != header.count("#define CODE_"):
        raise Unreadable("src/codes.h: a code is not a plain string")
    problems += differences(CODES, re.findall(r"^\| `([a-z_]+)` \|", files[CODES], re.M),
                            dict.fromkeys(codes.values(), "src/codes.h"), "code ")
    program = "\n".join(text for file, text in files.items() if file.endswith(".c"))
    used = set(re.findall(r"\bCODE_\w+", program))
    problems += [f"src/codes.h: {value} is never used" for name, value in codes.items()
                 if name not in used]
    problems += [f"src: {value} is written out, define it in src/codes.h" for value in
                 re.findall(r'(?:error_code|reason)\\":\\"([a-z_]+)', program)]

    for file, text in files.items():  # The JSON examples.
        if file.endswith(".md"):
            problems += [f"{file}: the example has {key} {state}, no source has it"
                         for key, state in re.findall(r'"id": ?"(\w+)", ?"status": ?"(\w+)"', text)
                         if state not in known.get(key, ())]
            problems += [f"{file}: the example has code {value}, src/codes.h does not" for value in
                         re.findall(r'"(?:error_code|reason|changes_reason)": ?"(\w+)"', text)
                         if value not in codes.values()]
    return problems


def report(files):
    try:
        return compare(files)
    except Unreadable as problem:
        return [str(problem)]


def edited(changes):
    """Report on copies of files with one replacement each. {file: (old, new)}"""
    copy = dict(files)
    for file, (old, new) in changes.items():
        assert old in copy[file], (file, old)
        copy[file] = copy[file].replace(old, new)
    return report(copy)


def expect(problems, *words):
    assert any(all(word in problem for word in words) for problem in problems), (words, problems)


if not __debug__:
    raise RuntimeError("Run with Python assertions enabled")
files = {str(path.relative_to(ROOT)): path.read_text(encoding="utf-8")
         for pattern in ("src/*.[ch]", "docs/*.md", "docs/specifications/*.md")
         for path in sorted(ROOT.glob(pattern))}
problems = report(files)
assert not problems, "\n" + "\n".join(problems)
print("ok the guides list every check, status and code of the sources")

# Edited copies must fail. Take the rows from the guides, whatever they are today.
for command, guide in GUIDES.items():
    rows = re.findall(ROW, files[guide], re.M)
    key, states = next(row for row in rows if ", " in row[1])
    line = f"| `{key}` | {states} |"
    expect(edited({guide: (line, "| removed |")}), guide, f"check {key} is missing")
    expect(edited({guide: (line, line.replace(key, "old_name"))}), guide, "old_name is listed")
    less, last = states.rsplit(", ", 1)
    expect(edited({guide: (line, line.replace(states, less))}), guide,
           f"{key} status {last} is missing")
    other = next(s for s in ("PASS", "FAIL", "WARNING", "SKIPPED") if s not in states) \
        if states.count(",") < 3 else "OTHER"
    expect(edited({guide: (line, line.replace(states, f"{states}, {other}"))}), guide,
           f"{key} status {other} is listed")
    sources = {f: (f'"{key}"', '"new_name"') for f, text in files.items()
               if f.endswith(".c") and f'"{key}"' in text}
    renamed = edited(sources)
    expect(renamed, guide, "check new_name is missing")
    expect(renamed, guide, f"check {key} is listed")
for file in ("src/departure.c", "src/doctor.c"):
    guide = next(guide for guide in GUIDES.values() if Path(guide).stem == Path(file).stem)
    first = re.search(r'\n +check\(r, "', files[file])[0]
    added = files[file].replace(first, f'\n    check(r, "new_name", FAIL, "");{first}', 1)
    expect(report({**files, file: added}), guide, "new_name is missing", file)
code = re.search(r'#define CODE_\w+ "(\w+)"\n', files["src/codes.h"])
expect(edited({"src/codes.h": (code[0], "")}), CODES, f"code {code[1]} is listed")
expect(edited({"src/codes.h": (code[0], code[0] + '#define CODE_NEW "new_name"\n')}),
       CODES, "code new_name is missing")
expect(edited({CODES: (f"| `{code[1]}` |", "| removed |")}), CODES, f"code {code[1]} is missing")

# A source in another form is a failure too, never an empty list.
sources = [file for file in files if file.endswith(".c")]
for old, new in (("check(", "emit("), ("\n{\n", " {\n"), ("enum state", "int")):
    assert edited({file: (old, new) for file in sources if old in files[file]}), old
expect(edited({"src/codes.h": ("#define CODE_", "#define  CODE_")}), "src/codes.h")
expect(edited({"src/sweep.c": ("sweep_status(int", "sweep_label(int")}), "sweep_status")
print("ok an added, removed or renamed value and an unknown source form are reported")

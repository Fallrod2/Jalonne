"""Report HTTPS receipts whose server certificate Git does not check.

A stand-in answers every advertisement for the settings cases. A loopback server
with a certificate generated for this run then confirms what Git really does.
"""
import functools
import http.server
import json
import os
from pathlib import Path
import shutil
import ssl
import subprocess as sp
import sys
import tempfile
import threading

binary = Path(sys.argv[1]).resolve()
if not __debug__:
    raise RuntimeError("Run with assertions enabled")

OFF = ("WARNING", "certificate checks off; server identity not verified")
UNCLEAR = ("UNKNOWN", "certificate check settings unclear")
KEY = "http.sslVerify"
# Record every argument, and answer the advertisement from a local repository.
STAND_IN = """#!/bin/sh
printf '%s\\n' "$@" >> "$HOME/arguments"
for arg in "$@"; do
    case "$arg" in
        ls-remote) exec "$REAL_GIT" ls-remote "$HOME/origin.git" refs/heads/main ;;
        *sslverify*) [ -z "$BROKEN" ] || exit 128 ;;
    esac
done
exec "$REAL_GIT" "$@"
"""


def git(*args, code=0):
    result = sp.run([real, *map(str, args)], env=env, cwd=project, capture_output=True,
                    text=True, timeout=10)
    assert result.returncode == code, result.stderr
    return result.stdout


def receipt(*args, environment={}, path=None, plain=False):
    command = [binary, "receipt", *args] + ([] if plain else ["--json"])
    result = sp.run(command, cwd=project, capture_output=True, timeout=30,
                    env=dict(env, **environment, **({"PATH": path} if path else {})))
    assert not result.stderr and b"private-marker" not in result.stdout, result
    assert b"localhost" not in result.stdout, result
    if plain:
        return result.stdout, result.returncode
    report = json.loads(result.stdout)
    assert report["schema"] == 1 and report["exit_code"] == result.returncode
    checks = [(c["id"], (c["status"], c["detail"])) for c in report["checks"]]
    names = [name for name, _ in checks]
    assert names.count("https_identity") <= 1
    if "https_identity" in names:
        assert names[names.index("https_identity") + 1] == "remote_commit"
    checks = dict(checks)
    return checks.get("https_identity"), checks["remote_commit"][0], result.returncode


def stand_in(expected, *args, environment={}, commit="PASS"):
    log = tmp / "arguments"
    log.write_text("")
    got = receipt(*args, environment=environment, path=stand_in_path)
    code = 2 if commit != "PASS" or expected == UNCLEAR else int(expected == OFF)
    assert got == (expected, commit, code), (expected, got)
    # Other users can read arguments, so no address may ever appear there.
    words = log.read_text()
    assert "private-marker" not in words and "://" not in words
    assert ("ls-remote" in words.split()) == (commit == "PASS")


def settings(*entries):
    """Replace the global configuration. A None address is the general setting."""
    lines = []
    for address, value in entries:
        section = "http" if address is None else f'http "{address}"'
        lines.append(f"[{section}]\n\tsslVerify{'' if value is None else ' = ' + value}\n")
    (tmp / ".gitconfig").write_text("".join(lines))


def case(url, expected, *entries, oracle=True):
    git("config", "remote.origin.url", url)
    settings(*entries)
    stand_in(expected)
    if oracle:
        # Only synthetic addresses, so Git may receive them as an argument here.
        result = sp.run([real, "config", "--type=bool", "--get-urlmatch", KEY, url],
                        env=env, cwd=project, capture_output=True, text=True, timeout=10)
        assert result.returncode in (0, 1), result.stderr
        assert (result.stdout == "false\n") == (expected == OFF), (url, entries)


with tempfile.TemporaryDirectory(prefix="jarvis-https-") as directory:
    tmp = Path(directory).resolve()
    project = tmp / "local"
    project.mkdir()
    real = shutil.which("git")
    env = dict(PATH=os.environ["PATH"], HOME=str(tmp), GIT_CONFIG_NOSYSTEM="1", LC_ALL="C",
               REAL_GIT=real)
    git("init", "-b", "main")
    git("-c", "user.name=Fixture", "-c", "user.email=a@example.invalid",
        "commit", "--allow-empty", "-m", "fixture")
    git("clone", "--bare", project, tmp / "origin.git")
    (tmp / "bin").mkdir()
    (tmp / "bin/git").write_text(STAND_IN)
    (tmp / "bin/git").chmod(0o700)
    stand_in_path = str(tmp / "bin") + os.pathsep + env["PATH"]

    url = "https://git.school.invalid/private-marker/lab.git"
    host = "https://git.school.invalid"
    git("remote", "add", "origin", url)
    case(url, None)
    for value in ("false", "0", "off", "no", ""):
        case(url, OFF, (None, value))
    for value in ("true", "1", "on", None):
        case(url, None, (None, value))
    # The last general value counts, in every scope.
    case(url, None, (None, "false"), (None, "true"))
    case(url, OFF, (None, "true"), (None, "false"))

    # A setting for the address wins over a general one, whatever their order.
    case(url, OFF, (host, "false"), (None, "true"))
    case(url, None, (host, "true"), (None, "false"))
    for address in (host + "/", host + "/private-marker", url, url + "/", host + ":443",
                    host + ":0443/", "HTTPS://GIT.School.invalid/", "https://*.school.invalid",
                    "https://git.*.invalid/private-marker/"):
        case(url, None, (None, "false"), (address, "true"))
    for address in ("git.school.invalid", "http://git.school.invalid", "https://school.invalid",
                    "https://*.invalid", "https://git.school.invalid.other", host + ":8443",
                    host + "/private", host + "/private-marker/lab", host + "/Private-marker",
                    "https://me@git.school.invalid", "https://g*.school.invalid", "https://", ""):
        case(url, OFF, (None, "false"), (address, "true"))
    # A longer host, then a longer path, then a user is more specific.
    case(url, None, (host, "true"), ("https://*.school.invalid/private-marker", "false"))
    case(url, OFF, (host + "/private-marker", "false"), (host, "true"))
    mine = "https://me:private-marker@git.school.invalid:8443/x"
    case(mine, OFF, ("https://me@git.school.invalid:8443", "false"), (host + ":8443", "true"))
    case(mine, None, ("https://you@git.school.invalid:8443", "false"))
    case(mine, None, ("https://me@git.school.invalid:8443", "false"), (host + ":8443/x", "true"))
    case("https://[::1]:8443/x", OFF, ("https://[::1]:8443", "false"))

    # Escapes only matter when a setting depends on that part of the address.
    encoded = "https://a.b%40private-marker@git.school.invalid/my%20lab"
    case(encoded, OFF, (host, "false"))
    case(encoded, None, (None, "false"), (host, "true"))
    case(encoded, UNCLEAR, (host + "/my%20lab", "false"), oracle=False)
    case(encoded, UNCLEAR, ("https://a.b%40private-marker@git.school.invalid", "false"),
         oracle=False)
    case(url, UNCLEAR, (None, "false"), (host + "/%70rivate-marker", "true"), oracle=False)
    # When every candidate agrees, the result is known all the same.
    case(encoded, OFF, (None, "false"), (host + "/my%20lab", "false"))
    case(encoded, None, (None, "true"), (host + "/my%20lab", "true"))
    case(encoded, None, ("https://other.invalid/my%20lab", "false"))

    # A value that Git rejects and a failed listing prove nothing.
    case(url, UNCLEAR, ("https://other.invalid", "maybe"), oracle=False)
    settings()
    stand_in(UNCLEAR, environment={"BROKEN": "1"})

    # Git only looks at whether this variable exists.
    for value in ("1", "0", ""):
        stand_in(OFF, environment={"GIT_SSL_NO_VERIFY": value})

    # Every scope counts, including files that another file includes.
    git("config", KEY, "false")
    stand_in(OFF)
    git("config", "extensions.worktreeConfig", "true")
    git("config", "--worktree", KEY, "true")
    stand_in(None)
    git("config", KEY, "true")
    git("config", "--worktree", KEY, "false")
    stand_in(OFF)
    command = {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": KEY, "GIT_CONFIG_VALUE_0": "true"}
    stand_in(None, environment=command)
    git("config", "--worktree", "--unset", KEY)
    git("config", "--unset", KEY)
    included = tmp / "included"
    included.write_text("[http]\n\tsslVerify = false\n")
    system = {"GIT_CONFIG_NOSYSTEM": "0", "GIT_CONFIG_SYSTEM": str(included)}
    stand_in(OFF, environment=system)
    for key in ("include.path", "includeIf.onbranch:main.path",
                "includeIf.hasconfig:remote.*.url:https://*.school.invalid/**.path"):
        settings()
        git("config", "--global", key, included)
        stand_in(OFF)
    settings()

    # The effective address decides, in both directions.
    git("config", "remote.origin.url", "school:lab.git")
    git("config", f"url.{host}/private-marker/.insteadOf", "school:")
    git("config", f"http.{host}.sslVerify", "false")
    stand_in(OFF)
    git("config", "remote.origin.url", "https::" + url)
    stand_in(OFF)
    git("config", "remote.origin.url", url)
    git("config", "url.ssh://private-marker.invalid/.insteadOf", host)
    stand_in(None)
    git("config", "--unset", "url.ssh://private-marker.invalid/.insteadOf")

    # Offline receipts and other transports add nothing.
    unchecked = {"GIT_SSL_NO_VERIFY": "1"}
    stand_in(OFF, environment=unchecked)
    stand_in(None, "--offline", environment=unchecked, commit="UNKNOWN")
    for other in (tmp / "origin.git", f"file://{tmp}/origin.git", "ssh://school.invalid/x",
                  "git@school.invalid:x"):
        git("config", "remote.origin.url", other)
        stand_in(None, environment=unchecked)
    for other in ("git://school.invalid/x", "http://school.invalid/x"):  # Never queried.
        git("config", "remote.origin.url", other)
        stand_in(None, environment=unchecked, commit="UNKNOWN")
    git("config", "--remove-section", f"http.{host}")
    print("ok certificate settings reported as Git applies them, without the address")

    # From here Git itself talks to a loopback server.
    openssl = shutil.which("openssl")
    helper = Path(git("--exec-path").strip()) / "git-remote-https"
    if not openssl or not helper.exists():
        print("skip loopback HTTPS server (openssl or git-remote-https not installed)")
        sys.exit(0)
    secret, certificate = tmp / "key.pem", tmp / "certificate.pem"
    made = sp.run([openssl, "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2",
                   "-subj", "/CN=localhost", "-addext", "subjectAltName=DNS:localhost",
                   "-addext", "extendedKeyUsage=serverAuth", "-keyout", secret,
                   "-out", certificate], env=env, cwd=tmp, capture_output=True, timeout=60)
    if made.returncode:
        print("skip loopback HTTPS server (openssl cannot create the test certificate)")
        sys.exit(0)
    git("-C", tmp / "origin.git", "update-server-info")

    class Handler(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass

    class Server(http.server.ThreadingHTTPServer):
        def handle_error(self, *args):
            pass  # A client that refuses the certificate closes the connection.

    server = Server(
        ("127.0.0.1", 0), functools.partial(Handler, directory=str(tmp / "origin.git")))
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(certificate, secret)
    server.socket = context.wrap_socket(server.socket, server_side=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        address = f"https://localhost:{server.server_port}"
        git("config", "remote.origin.url", address + "/")
        assert receipt() == (None, "UNKNOWN", 2), "an untrusted certificate was accepted"
        for value in ("1", "0", ""):
            assert receipt(environment={"GIT_SSL_NO_VERIFY": value}) == (OFF, "PASS", 1)
        for entries in ([(None, "false")], [(address, "false"), (None, "true")]):
            settings(*entries)
            assert receipt() == (OFF, "PASS", 1), entries
        text, code = receipt(plain=True)
        assert code == 1 and b"https_identity" in text and OFF[1].encode() in text
        settings((None, "false"), (address, "true"))
        assert receipt() == (None, "UNKNOWN", 2)
        # Trusting the certificate is the fix that the documentation gives.
        settings()
        git("config", "--global", f"http.{address}.sslCAInfo", certificate)
        assert receipt() == (None, "PASS", 0)
    finally:
        server.shutdown()
        server.server_close()
    print("ok loopback HTTPS receipts with an untrusted, unchecked and trusted certificate")

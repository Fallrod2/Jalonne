"""Remote settings of a live receipt. Servers listen on the loopback address only."""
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

REFUSED = ("UNKNOWN", "repository cookie settings; remote not queried")
NOTES = "my notes\n"


class Handler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        requests.append(self.path)


with tempfile.TemporaryDirectory(prefix="jalonne-remote-") as directory:
    tmp = Path(directory).resolve()
    work, remote, marker, notes = tmp / "work", tmp / "origin.git", tmp / "marker", tmp / "notes"
    requests = []
    user = tmp / "user.gitconfig"
    user.touch()
    env = dict(PATH=str(tmp / "bin") + os.pathsep + os.environ["PATH"], HOME=str(tmp), LC_ALL="C",
               GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=str(user), no_proxy="*")

    def git(*args, cwd=work):
        sp.run(["git", "-c", "maintenance.auto=false", *map(str, args)], env=env, cwd=cwd,
               check=True, capture_output=True, timeout=15)

    def receipt(code, *args, cwd=work, **extra):
        result = sp.run([binary, "receipt", "--json", *args], env=dict(env, **extra), cwd=cwd,
                        capture_output=True, timeout=30)
        assert result.returncode == code and not result.stderr, result
        assert b"notes" not in result.stdout and b"127.0.0.1" not in result.stdout
        checks = {c["id"]: (c["status"], c["detail"]) for c in json.loads(result.stdout)["checks"]}
        return checks["remote_commit"]

    git("init", "-b", "main", work, cwd=tmp)
    git("-c", "user.name=Fixture", "-c", "user.email=a@example.invalid", "commit",
        "--allow-empty", "-m", "fixture")
    git("clone", "--bare", work, remote, cwd=tmp)
    git("remote", "add", "origin", remote)
    git("config", "extensions.worktreeConfig", "true")

    # Local transports always use the standard program.
    program = f"echo ran >>'{marker}'; git-upload-pack"
    (tmp / "included").write_text(f'[remote "origin"]\n\tuploadpack = "{program}"\n')
    for key, value, *scope in (("remote.origin.uploadpack", program),
                               ("remote.origin.uploadpack", program, "--worktree"),
                               ("include.path", tmp / "included")):
        git("config", *scope, key, value)
        git("ls-remote", "origin")
        assert marker.exists()  # Control: plain Git follows the setting.
        marker.unlink()
        for url in (remote, "../origin.git", remote.as_uri()):
            git("remote", "set-url", "origin", url)
            assert receipt(0)[0] == "PASS" and not marker.exists(), (key, scope, url)
        git("config", *scope, "--unset", key)

    # On an SSH server it is the server's program.
    (tmp / "bin").mkdir()
    stand_in = tmp / "bin/ssh"
    stand_in.write_text('#!/bin/sh\nfor last; do :; done\nprintf "%s\\n" "$last" >"$HOME/asked"\n'
                        f'exec git upload-pack "{remote}"\n')
    stand_in.chmod(0o700)
    git("config", "remote.origin.uploadpack", "/opt/git/upload-pack")
    for url in ("ssh://fixture.invalid/x.git", "fixture.invalid:/x.git"):
        git("remote", "set-url", "origin", url)
        assert receipt(0)[0] == "PASS"
        assert (tmp / "asked").read_text() == "/opt/git/upload-pack '/x.git'\n"
    git("config", "--unset", "remote.origin.uploadpack")
    print("ok upload-pack setting applies to SSH servers only")

    if not shutil.which("openssl"):
        print("skipped cookie settings: openssl is unavailable")
        sys.exit()
    git("update-server-info", cwd=remote)
    key, certificate = tmp / "key.pem", tmp / "certificate.pem"
    sp.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", key,
            "-out", certificate, "-days", "2", "-subj", "/CN=localhost",
            "-addext", "subjectAltName=IP:127.0.0.1", "-addext", "extendedKeyUsage=serverAuth"],
           env=env, check=True, capture_output=True, timeout=60)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(certificate, key)
    server = http.server.ThreadingHTTPServer(
        ("127.0.0.1", 0), functools.partial(Handler, directory=str(tmp)))
    server.socket = context.wrap_socket(server.socket, server_side=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    host = f"https://127.0.0.1:{server.server_port}"
    git("remote", "set-url", "origin", f"{host}/origin.git")
    # The fixture's own certificate is not in the system store.
    git("config", "--global", "http.sslCAInfo", certificate)

    def saved(result):
        changed = notes.read_text() != NOTES
        notes.write_text(NOTES)
        return result, changed

    notes.write_text(NOTES)
    assert saved(receipt(0)[0]) == ("PASS", False)
    (tmp / "cookies").write_text("[http]\n\tcookieFile = ../notes\n\tsaveCookies\n")
    both = lambda prefix, *scope: ((*scope, prefix + ".cookieFile", "../notes"),
                                   (*scope, prefix + ".saveCookies", "true"))
    cases = {
        "general": both("http"),
        "server": both(f"http.{host}/"),
        "mixed": (("http.cookieFile", "../notes"), (f"http.{host}/.saveCookies", "yes")),
        "worktree": both("http", "--worktree"),
        "included": (("include.path", "../../cookies"),),
        "user saves": (("--global", "http.saveCookies", "true"), ("http.cookieFile", "../notes")),
        "user file": (("--global", "http.cookieFile", notes), ("http.saveCookies", "1")),
    }
    for name, settings in cases.items():
        for setting in settings:
            git("config", *setting)
        git("ls-remote", "origin")
        assert saved(None)[1], name  # Control: plain Git replaces the file.
        requests.clear()
        assert saved(receipt(2)) == (REFUSED, False), name
        assert not requests, name
        for *scope, item, _ in settings:
            git("config", *scope, "--unset", item)
    # An address can also name the transport explicitly.
    git("remote", "set-url", "origin", f"https::{host}/origin.git")
    for setting in both("http"):
        git("config", *setting)
    git("ls-remote", "origin")
    assert saved(None)[1]  # Control.
    assert saved(receipt(2)) == (REFUSED, False)
    for item, _ in both("http"):
        git("config", "--unset", item)
    git("remote", "set-url", "origin", f"{host}/origin.git")
    # A global file named by a relative path can belong to the repository.
    (work / "local.gitconfig").write_text(f"[http]\n\tsslCAInfo = {certificate}\n" +
                                  (tmp / "cookies").read_text())
    with (work / ".git/info/exclude").open("a") as exclude:
        exclude.write("local.gitconfig\n")
    assert saved(receipt(2, GIT_CONFIG_GLOBAL="local.gitconfig")) == (REFUSED, False)
    print("ok repository settings save no HTTP cookies")

    # Settings that save nothing, and the user's own, keep working.
    for settings in ((("http.cookieFile", "../notes"),), (("http.saveCookies", "true"),),
                     (("http.cookieFile", "../notes"), ("http.saveCookies", "false")),
                     (("http.cookieFile", "../notes"), (f"http.{host}/.saveCookies", "Off"))):
        for setting in settings:
            git("config", *setting)
        assert saved(receipt(0)[0]) == ("PASS", False), settings
        for item, _ in settings:
            git("config", "--unset", item)
    for setting in both("http", "--global"):
        git("config", *setting)
    assert saved(receipt(0)[0]) == ("PASS", True)
    for item in ("cookieFile", "saveCookies"):
        git("config", "--global", "--unset", "http." + item)
    # Other transports have no cookies, and an offline receipt asks nothing.
    for setting in both("http"):
        git("config", *setting)
    assert receipt(2, "--offline") == ("UNKNOWN", "offline by request")
    for url in (remote, remote.as_uri(), "ssh://fixture.invalid/x.git"):
        git("remote", "set-url", "origin", url)
        assert saved(receipt(0)[0]) == ("PASS", False), url
    server.shutdown()
    print("ok the user's cookie settings and other transports are unchanged")

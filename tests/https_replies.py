"""Judge what a loopback HTTPS server answers to a live receipt.

The same server gives web pages that are not Git and runs git http-backend for
real repositories. It listens on a free port, with a certificate made for this run.
"""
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

binary = str(Path(sys.argv[1]).resolve())
if not __debug__:
    raise RuntimeError("Run with assertions enabled")

MARKER = "private-marker"
NOT_GIT = "no proof that a Git server answered"
MISSING = "ref not advertised"
PAGE = b"<html><body>Sign in</body></html>"
PAGES = {"empty": b"", "page": PAGE, "lines": PAGE + b"\n", "long": PAGE * 3000}


def git(*args, cwd=None):
    result = sp.run(["git", "-c", "maintenance.auto=false", *map(str, args)], env=env,
                    cwd=cwd or work, stdin=sp.DEVNULL, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, (args, result.stderr)
    return result.stdout.strip()


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, status, headers, body):
        self.send_response(status)
        for name, value in headers:
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path, _, query = self.path.partition("?")
        kind, name = path.split("/")[2:4]
        if path.endswith("/info/refs"):
            queries.append(kind)
        if kind in PAGES:
            self.reply(200, [("Content-Type", "text/html")], PAGES[kind])
            return
        length = int(self.headers.get("Content-Length") or 0)
        result = sp.run(
            ["git", "http-backend"], input=self.rfile.read(length), capture_output=True,
            timeout=20, env=dict(
                env, GIT_PROJECT_ROOT=str(tmp / "served"), GIT_HTTP_EXPORT_ALL="1",
                PATH_INFO=path.split(f"/{kind}", 1)[1], QUERY_STRING=query,
                REQUEST_METHOD=self.command, CONTENT_TYPE=self.headers.get("Content-Type", ""),
                CONTENT_LENGTH=str(length), GIT_PROTOCOL=self.headers.get("Git-Protocol", "")))
        head, _, body = result.stdout.partition(b"\r\n\r\n")
        headers = [tuple(line.split(": ", 1)) for line in head.decode().split("\r\n")]
        status = next((value for key, value in headers if key == "Status"), "200")
        self.reply(int(status.split()[0]), [h for h in headers if h[0] != "Status"], body)

    do_POST = do_GET


class Server(http.server.ThreadingHTTPServer):
    def handle_error(self, *args):
        pass  # Git can close a connection early.


def receipt(kind, name, *args, environment={}, version=2):
    git("config", "remote.origin.url", f"{address}/{MARKER}/{kind}/{name}")
    git("config", "protocol.version", version)
    queries.clear()
    result = sp.run([binary, "receipt", "--json", "--require", "a.c", *args], cwd=work,
                    env=dict(env, **environment), capture_output=True, timeout=40)
    assert not result.stderr and queries == [kind], (result, queries)
    for private in (MARKER, "localhost", "packet", "Sign in"):
        assert private.encode() not in result.stdout, result.stdout
    report = json.loads(result.stdout)
    assert report["exit_code"] == result.returncode, report
    checks = {c["id"]: c for c in report["checks"]}
    found = checks["remote_commit"]
    return (found["status"], found["detail"], checks["required_file"]["status"],
            result.returncode), found.get("hint")


with tempfile.TemporaryDirectory(prefix="jarvis-replies-") as directory:
    tmp = Path(directory).resolve()
    work = tmp / "work"
    work.mkdir()
    env = dict(PATH=os.environ["PATH"], HOME=str(tmp), LC_ALL="C", GIT_CONFIG_NOSYSTEM="1",
               GIT_CONFIG_GLOBAL=str(tmp / "config"), NO_PROXY="*",
               GIT_AUTHOR_NAME="Fixture", GIT_AUTHOR_EMAIL="test@example.invalid",
               GIT_COMMITTER_NAME="Fixture", GIT_COMMITTER_EMAIL="test@example.invalid")
    (tmp / "config").touch()
    certificate, secret = tmp / "certificate.pem", tmp / "key.pem"
    openssl = shutil.which("openssl")
    made = openssl and sp.run(
        [openssl, "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-subj",
         "/CN=localhost", "-addext", "subjectAltName=DNS:localhost", "-keyout", secret,
         "-out", certificate], env=env, cwd=tmp, capture_output=True, timeout=60)
    if not made or made.returncode:
        print("skip HTTPS replies (openssl cannot create the test certificate)")
        sys.exit(0)

    git("init", "-q", "-b", "main")
    (work / "a.c").write_text("one\n")
    git("add", ".")
    git("commit", "-qm", "one")
    git("remote", "add", "origin", "https://localhost/")
    head = git("rev-parse", "HEAD")
    served = tmp / "served"
    git("init", "-q", "--bare", "-b", "main", served / "vacant.git")
    git("clone", "-q", "--bare", work, served / "full.git")

    queries = []
    server = Server(("127.0.0.1", 0), Handler)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(certificate, secret)
    server.socket = context.wrap_socket(server.socket, server_side=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    address = f"https://localhost:{server.server_port}"
    git("config", "--global", "http.sslCAInfo", certificate)
    try:
        for kind in PAGES:
            for version in (0, 1, 2):
                got, hint = receipt(kind, "lab.git", version=version)
                assert got[0] == got[2] == "UNKNOWN" and got[3] == 2, (kind, got)
                if kind != "lines":  # Git itself refuses a page with lines.
                    assert got[1] == NOT_GIT and "git remote -v" in hint, (kind, got, hint)
        print("ok web pages and empty replies are unknown")

        backend = Path(git("--exec-path")) / "git-http-backend"
        if not os.access(backend, os.X_OK):
            print("skip real HTTPS repositories (git http-backend is not installed)")
            sys.exit(0)
        missing = ("FAIL", MISSING, "SKIPPED", 1)
        for version in (0, 1, 2):
            assert receipt("git", "full.git", version=version)[0] == ("PASS", head, "PASS", 0)
            assert receipt("git", "vacant.git", version=version)[0] == missing, version
            for option in ("--branch", "--tag"):
                got, hint = receipt("git", "full.git", option, "absent", version=version)
                assert got == missing and "push that" in hint, (version, got, hint)
        print("ok empty repositories and missing refs fail with protocol 0, 1 and 2")

        # A trace that leads nowhere is replaced. One that the user can read is kept,
        # which leaves no proof for a missing ref.
        trace = tmp / "trace"
        for value in ("", "0", "1", "2", "true"):
            traced = {"GIT_TRACE_PACKET": value}
            assert receipt("git", "vacant.git", environment=traced)[0] == missing, value
        traced = {"GIT_TRACE_PACKET": str(trace)}
        assert receipt("git", "full.git", environment=traced)[0][0] == "PASS"
        assert "refs/heads/main" in trace.read_text()
        assert receipt("git", "vacant.git", environment=traced)[0] == (
            "UNKNOWN", NOT_GIT, "UNKNOWN", 2)
        print("ok an inherited packet trace still works")

        # The trace is far larger than a pipe, so it must be read while Git runs.
        with (served / "full.git/packed-refs").open("w") as refs:
            refs.write("# pack-refs with: peeled fully-peeled sorted \n")
            refs.writelines(f"{head} refs/heads/b{n:05}\n" for n in range(6000))
            refs.write(f"{head} refs/heads/main\n")
        for version in (0, 2):
            got = receipt("git", "full.git", "--branch", "absent", version=version)[0]
            assert got == missing, (version, got)
        print("ok many refs do not block the query")
    finally:
        server.shutdown()
        server.server_close()

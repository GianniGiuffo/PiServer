"""Test Caddy and Jellyfin on an isolated loopback network with fresh data."""
import concurrent.futures
import contextlib
import http.client
import json
from pathlib import Path
import secrets
import socket
import ssl
import subprocess
import sys
import tempfile
import time

HOST = "jellyfin.tommasofrancescon.it"
LOGIN = "/Users/AuthenticateByName"
CLIENT = 'MediaBrowser Client="Limit test", Device="Test", DeviceId="limit-test", Version="1"'
ROOT = Path(__file__).resolve().parent


def docker(*args):
    return subprocess.check_output(["docker", *args], text=True).strip()


@contextlib.contextmanager
def container(*args):
    cid = docker("run", "--rm", "-d", *args)
    try:
        yield cid
    finally:
        subprocess.run(["docker", "stop", "-t", "5", cid], stdout=subprocess.DEVNULL)


def run_isolated():
    image = next(line.split()[1] for line in (ROOT / "compose.acme.yaml").read_text().splitlines()
                 if line.strip().startswith("image:"))
    config = (ROOT / "caddy/jellyfin.caddy").read_text()
    config = config.replace("import /etc/caddy/tls-cloudflare.caddy", "tls internal")
    config = config.replace("jellyfin:8096", "127.0.0.1:8096")
    # Only the image is reused. No server volumes, published ports or external network.
    backend = docker("inspect", "-f", "{{.Image}}", "raspberry-server-jellyfin-1")
    with tempfile.TemporaryDirectory() as path, container(
        "--network", "none", "--tmpfs", "/config", "--tmpfs", "/cache", "--memory", "1g", backend
    ) as jf:
        folder = Path(path)
        (folder / "Caddyfile").write_text(config)
        network = "container:" + jf
        with container("--network", network, "-v", f"{folder}/Caddyfile:/etc/caddy/Caddyfile:ro",
                       "-e", "JELLYFIN_PUBLIC=true", image) as proxy:
            ca = "/data/caddy/pki/authorities/local/root.crt"
            for _ in range(50):
                if subprocess.run(["docker", "exec", proxy, "test", "-s", ca]).returncode == 0:
                    break
                time.sleep(0.2)
            docker("cp", f"{proxy}:{ca}", str(folder / "ca.crt"))
            subprocess.run(["docker", "run", "--rm", "--network", network,
                            "-v", f"{folder}/ca.crt:/ca.crt:ro", "-v", f"{Path(__file__).resolve()}:/test.py:ro",
                            "python:3.13.13-alpine3.22", "python", "-u", "/test.py", "loopback"], check=True)


def exercise():
    ctx = ssl.create_default_context(cafile="/ca.crt")

    def request(path, data=None, source="127.0.0.1", token=None):
        def connect(*args, **kwargs):
            return socket.create_connection(("127.0.0.1", 443), timeout=12, source_address=(source, 0))

        headers = {"Content-Type": "application/json", "Authorization": CLIENT}
        if token:
            headers["Authorization"] += f', Token="{token}"'
        conn = http.client.HTTPSConnection(HOST, context=ctx, timeout=12)
        conn._create_connection = connect
        try:
            if data is None:
                conn.request("GET", path, headers=headers)
            else:
                conn.request("POST", path, json.dumps(data), headers)
            r = conn.getresponse()
            body = r.read()
            if r.status == 429:
                assert 0 < int(r.getheader("Retry-After")) <= 60
                assert r.getheader("Cache-Control") == "no-store"
            return r.status, body
        finally:
            conn.close()

    for _ in range(90):
        try:
            if request("/Startup/User")[0] == 200:
                break
        except OSError:
            pass
        time.sleep(1)
    else:
        raise RuntimeError("Isolated Jellyfin setup unavailable")

    user = {"Username": "test", "Pw": secrets.token_urlsafe(24)}
    assert request("/Startup/User", {"Name": user["Username"], "Password": user["Pw"]})[0] in (200, 204)
    assert request("/Startup/Complete", {})[0] in (200, 204)
    code, body = request(LOGIN, user)
    assert code == 200, code
    result = json.loads(body)
    token = result["AccessToken"]
    uid = result["User"]["Id"]
    print("Disposable Jellyfin login OK")
    # An unknown test identity avoids triggering Jellyfin's separate account lockout.
    wrong = {"Username": "nonexistent-test", "Pw": "invalid"}
    with concurrent.futures.ThreadPoolExecutor(8) as pool:
        codes = sorted(pool.map(lambda _: request(LOGIN, wrong)[0], range(8)))
    print("Concurrent attempts", codes)
    assert codes.count(429) == 3 and all(c in (401, 403) for c in codes[:5])
    for path in (LOGIN, "/users/authenticatebyname/", "/Users/AuthenticateWithQuickConnect",
                 f"/Users/{uid}/Authenticate"):
        assert request(path, user)[0] == 429, path
    assert request("/Users/Me", token=token)[0] == 200
    assert request("/health")[0] == 200
    assert request(LOGIN, user, source="127.0.0.2")[0] == 200
    print("Existing token, health check and second IP OK")
    time.sleep(61)
    assert request(LOGIN, user)[0] == 200
    print("Valid login after automatic unlock OK")


if __name__ == "__main__":
    if sys.argv[1:] == ["loopback"]:
        exercise()
    else:
        run_isolated()

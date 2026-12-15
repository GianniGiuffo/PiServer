"""Exercise the local Caddy image on loopback with disposable credentials."""
import base64
import concurrent.futures
import http.client
from pathlib import Path
import secrets
import socket
import ssl
import subprocess
import tempfile
import time

ROOT = Path(__file__).resolve().parent
HOST = "pairdrop.tommasofrancescon.it"


def docker(*args, data=None):
    return subprocess.check_output(["docker", *args], input=data, text=True).strip()


def exercise(container, password):
    port = int(docker("port", container, "443/tcp").rsplit(":", 1)[1])
    for _ in range(50):
        if subprocess.run(["docker", "exec", container, "test", "-s",
                           "/data/caddy/pki/authorities/local/root.crt"]).returncode == 0:
            break
        time.sleep(0.2)
    root = docker("exec", container, "cat", "/data/caddy/pki/authorities/local/root.crt")
    ctx = ssl.create_default_context(cadata=root)

    def request(pw=None):
        conn = http.client.HTTPSConnection(HOST, context=ctx, timeout=15)
        conn._create_connection = lambda *a, **kw: socket.create_connection(("127.0.0.1", port), timeout=15)
        headers = {}
        if pw is not None:
            token = base64.b64encode(f"test:{pw}".encode()).decode()
            headers["Authorization"] = "Basic " + token
        try:
            conn.request("GET", "/", headers=headers)
            response = conn.getresponse()
            assert response.getheader("Strict-Transport-Security") == "max-age=31536000"
            if response.status == 401:
                assert 'realm="PairDrop"' in response.getheader("WWW-Authenticate", "")
            if response.status == 429:
                assert 0 < int(response.getheader("Retry-After")) <= 60
                assert response.getheader("Cache-Control") == "no-store"
            return response.status
        finally:
            conn.close()

    assert [request() for _ in range(6)] == [401] * 6
    with concurrent.futures.ThreadPoolExecutor(8) as pool:
        assert list(pool.map(request, [password] * 12)) == [200] * 12
        results = list(pool.map(request, ["invalid"] * 8))
        assert sorted(results) == [401] * 5 + [429] * 3, results
    assert request(password) == 429
    assert request() == 401
    print("HSTS, anonymous challenge, concurrent successes and lockout OK", flush=True)
    time.sleep(61)
    assert request(password) == 200
    print("Automatic unlock OK")


def main():
    image = next(line.split()[1] for line in (ROOT / "compose.acme.yaml").read_text().splitlines()
                 if line.strip().startswith("image:"))
    password = secrets.token_urlsafe(24)
    digest = docker("run", "--rm", "-i", "--network", "none", image, "caddy",
                    "hash-password", "--algorithm", "bcrypt", data=password + "\n")
    with tempfile.TemporaryDirectory() as path:
        folder = Path(path)
        (folder / "users").write_text(f"test {digest}\n")
        config = (ROOT / "Caddyfile.lan").read_text().replace("pairdrop:3000", "127.0.0.1:3000")
        # The dummy backend must not receive the Basic credentials.
        config += """
http://:3000 {
    @leaked header Authorization *
    respond @leaked 403
    respond 200
}
"""
        (folder / "Caddyfile").write_text(config)
        cid = docker("run", "--rm", "-d", "-p", "127.0.0.1::443",
                     "-v", f"{folder}/Caddyfile:/etc/caddy/Caddyfile:ro",
                     "-v", f"{folder}/users:/run/secrets/pairdrop-users:ro",
                     "-e", "PAIRDROP_LAN_ONLY=false", "-e", "PAIRDROP_AUTH=pairdrop_limited", image)
        try:
            exercise(cid, password)
        finally:
            subprocess.run(["docker", "stop", cid], stdout=subprocess.DEVNULL)


if __name__ == "__main__":
    main()

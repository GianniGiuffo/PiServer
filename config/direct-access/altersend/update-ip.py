#!/usr/bin/env python3
"""Reconcile the Personal relay's public IPv4 and its private pairing code."""

import fcntl
import ipaddress
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import syslog
import tempfile
import time


ROOT = Path(__file__).resolve().parent
RUNTIME = ROOT / ".runtime"
CODE_DIR = RUNTIME / "code"
ENV_FILE = ROOT / ".env"
RELAY_HOST_LINE = re.compile(r"(?m)^[ \t]*(?:export[ \t]+)?RELAY_HOST[ \t]*=.*$")


def command(*args, timeout=15):
    env = os.environ.copy()
    env.pop("RELAY_HOST", None)
    return subprocess.run(
        args, cwd=ROOT, env=env, check=True, capture_output=True, text=True, timeout=timeout
    ).stdout.strip()


def compose(*args, timeout=15):
    return command(
        "docker", "compose", "--env-file", str(ENV_FILE), *args, timeout=timeout
    )


def public_ipv4(value):
    address = ipaddress.IPv4Address(value)
    if not address.is_global or address.is_multicast:
        raise ValueError("atteso un indirizzo IPv4 pubblico")
    return str(address)


def lookup_ipv4(url):
    return command("curl", "-4fsS", "--noproxy", "*", "--max-time", "8", url)


def running_relay():
    container = compose("ps", "--status", "running", "-q", "relay")
    if not container:
        raise RuntimeError("relay AlterSend non in esecuzione")
    values = json.loads(command("docker", "inspect", "--format", "{{json .Config.Env}}", container))
    running_ip = next((value.split("=", 1)[1] for value in values if value.startswith("RELAY_HOST=")), "")
    return container, public_ipv4(running_ip)


def relay_key(container):
    key = command("docker", "exec", container, "node", "/app/key.js")
    if not re.fullmatch(r"[a-f0-9]{64}", key):
        raise RuntimeError("chiave pubblica del relay non valida")
    return key


def private_write(path, text):
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def apply_relay_configuration():
    compose("up", "-d", "--no-deps", "--pull", "never", "relay", timeout=45)


def verify_startup(container, code):
    for _ in range(12):
        if code in command("docker", "logs", "--tail", "100", container).split():
            return
        time.sleep(1)
    raise RuntimeError("il relay non ha generato il codice previsto")


def update():
    container, running_ip = running_relay()
    key = relay_key(container)
    address = public_ipv4(lookup_ipv4("https://api.ipify.org"))
    original = ENV_FILE.read_text(encoding="utf-8")
    updated, count = RELAY_HOST_LINE.subn("RELAY_HOST=" + address, original)
    if count != 1:
        raise RuntimeError("attesa una sola impostazione RELAY_HOST in .env")

    code = f"relay:{key}@{address}"
    if running_ip != address:
        trace = lookup_ipv4("https://1.1.1.1/cdn-cgi/trace")
        observed = next((line[3:] for line in trace.splitlines() if line.startswith("ip=")), "")
        if public_ipv4(observed) != address:
            raise RuntimeError("i due rilevatori IPv4 non concordano")

    if updated != original:
        private_write(ENV_FILE, updated)
    if running_ip != address:
        try:
            apply_relay_configuration()
            new_container, new_address = running_relay()
            if new_address != address:
                raise RuntimeError("il relay non usa il nuovo IPv4")
            verify_startup(new_container, code)
        except Exception:
            private_write(ENV_FILE, RELAY_HOST_LINE.sub("RELAY_HOST=" + running_ip, original))
            apply_relay_configuration()
            raise
        syslog.syslog(syslog.LOG_NOTICE, "IPv4 aggiornato e codice AlterSend verificato")

    path = CODE_DIR / "relay-code"
    if not path.exists() or path.read_text(encoding="utf-8") != code + "\n":
        private_write(path, code + "\n")


def main():
    syslog.openlog("altersend-ip")
    try:
        RUNTIME.mkdir(mode=0o700, exist_ok=True)
        CODE_DIR.mkdir(mode=0o700, exist_ok=True)
        with (RUNTIME / "update.lock").open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return 0
            update()
        return 0
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        # A failed command can contain connection details. Keep its output private.
        if isinstance(error, subprocess.SubprocessError):
            message = f"comando fallito ({Path(error.cmd[0]).name})"
        elif isinstance(error, ValueError):
            message = "dato non valido durante il controllo IPv4"
        else:
            message = str(error)
        syslog.syslog(syslog.LOG_ERR, message)
        print(message, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())

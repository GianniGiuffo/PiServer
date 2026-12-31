"""Same-origin Requests extension. HTTP threads never use the worker's DB/session."""
from contextlib import closing
import json
import os
from pathlib import Path
import queue
import re
import sqlite3

import requests

from seerr_decisions import same_request, snapshot
from seerr_tracking import pairs


def access(routing, uid, row, state, ctx):
    if (not row or row["owner"] == routing["disabled"] or row["status"] not in (1, 2, 5)
            or not same_request(row, ctx)):
        return None
    manager = uid in (routing["admin"], routing["tommaso"])
    owner = uid == row["owner"]
    if not manager and not owner:
        return None
    actions = []
    if row["status"] != 5:
        if ((state in ("choice", "review") and owner) or
                (state == "review" and row["owner"] == routing["admin"] and manager)):
            if ctx.get("options"):
                actions.append("select")
            actions.extend(["alternative", "retry", "stop"])
        elif manager and state in ("monitoring", "needs_attention", "stopped"):
            actions.append("retry")
            if ctx.get("reason") != "account" and (ctx.get("consent") or
                    row["owner"] == routing["admin"]):
                actions.append("alternative")
            if state != "stopped":
                actions.append("stop")
    return manager, actions


def describe(row, state, ctx, rights):
    manager, actions = rights
    result = {"state": state, "actions": actions, "seasons": row["seasons"],
              "progress": ctx.get("progress", []), "percent": ctx.get("arr_pct"),
              "nonce": ctx.get("nonce"), "parts": []}
    if "select" in actions:
        result["options"] = [{"name": o["name"], "year": str(o.get("release_date") or "")[:4],
                              "cover": o.get("cover"), "plot": o.get("plot"), "genres": o.get("genres"),
                              "duration": o.get("duration"), "available": o.get("available")}
                             for o in ctx["options"]]
    if manager:
        result["details"] = {"account": ctx.get("account_name"), "reason": ctx.get("reason"),
                             "arr": ctx.get("arr_status"), "match": (ctx.get("candidate") or {}).get("name")}
    for s, expected in ctx.get("expected", {}).items():
        result["parts"].append([s, len(ctx.get("present", {}).get(s, [])), len(expected)])
    if state == "monitoring":
        if ctx.get("indexed") or ctx.get("arr_status") == "imported":
            result["state"] = "indexing"
        elif ctx.get("arr_status") == "queued":
            result["state"] = "queued"
        elif ctx.get("expected") and not pairs(ctx["aired"]) - pairs(ctx.get("present", {})):
            result["state"] = "future"
        elif ctx.get("arr_status") == "unreachable" or ctx.get("search_result") == "deferred":
            result["state"] = "deferred"
    if state == "choice" and not actions:
        result["state"] = "waiting"
    return result


def decide(db, rid, state, ctx, rights, uid, body):
    action = body.get("action")
    index = body.get("index")
    if (action not in rights[1] or body.get("nonce") != ctx.get("nonce") or
            (action == "select" and (type(index) is not int or
                                     not 0 <= index < len(ctx["options"])))):
        return False
    task = dict(by=uid, action=action, index=index if action == "select" else None)
    with db:
        return db.execute("""INSERT OR IGNORE INTO decisions(seerr_id,state,task)
            SELECT seerr_id,state,? FROM work WHERE seerr_id=? AND state=? AND context=?""",
            (json.dumps(task), rid, state, json.dumps(ctx))).rowcount == 1


def reply(handler, code, payload, mime="application/json"):
    if not isinstance(payload, bytes):
        payload = json.dumps(payload).encode()
    handler.send_response(code)
    handler.send_header("Content-Type", mime)
    handler.send_header("Content-Length", str(len(payload)))
    handler.send_header("Cache-Control", "private, no-store")
    handler.send_header("X-Content-Type-Options", "nosniff")
    handler.end_headers()
    handler.wfile.write(payload)
    return True


def document(handler, base):
    # Only HTML navigations are routed here by Caddy. Never relay API credentials.
    headers = {k: handler.headers[k] for k in ("Host", "Cookie", "User-Agent", "Accept",
        "Accept-Language", "X-Forwarded-Proto", "X-Forwarded-For", "X-Forwarded-Host")
               if handler.headers.get(k)}
    resp = requests.get(base + handler.path, headers=headers, allow_redirects=False, timeout=20)
    body = resp.content
    if resp.status_code == 200 and resp.headers.get("Content-Type", "").startswith("text/html"):
        body = body.replace(b"</body>", b'<script defer src="/seerr-bridge/requests.js"></script></body>', 1)
    handler.send_response(resp.status_code)
    for k in ("Content-Type", "Content-Language", "Location", "Set-Cookie",
              "Content-Security-Policy", "X-Frame-Options", "Referrer-Policy"):
        for v in resp.raw.headers.getlist(k):
            handler.send_header(k, v)
    handler.send_header("Content-Length", str(len(body)))
    handler.send_header("Cache-Control", "private, no-store")
    handler.end_headers()
    handler.wfile.write(body)
    return True


def extension(h, bridge, wakeups):
    try:
        if h.command == "GET" and h.headers.get("X-Seerr-Document") == "1" and h.path.startswith("/"):
            return document(h, bridge.seerr_url)
        if not h.path.startswith("/seerr-bridge/"):
            return False
        if h.command == "GET" and h.path == "/seerr-bridge/requests.js":
            return reply(h, 200, Path(__file__).with_name("requests.js").read_bytes(),
                         "text/javascript; charset=utf-8")
        query = re.fullmatch(r"/seerr-bridge/requests\?ids=(\d{1,9}(?:,\d{1,9}){0,99})", h.path)
        mutation = re.fullmatch(r"/seerr-bridge/requests/(\d{1,9})", h.path)
        if h.command == "POST" and mutation:
            if (h.headers.get("X-Seerr-Choice") != "1" or h.headers.get_content_type() != "application/json"
                    or h.headers.get("Sec-Fetch-Site", "same-origin") != "same-origin"
                    or not 0 < int(h.headers.get("Content-Length", 0)) <= 512):
                return reply(h, 403, {})
            body = json.loads(h.rfile.read(int(h.headers["Content-Length"])))
            if not isinstance(body, dict):
                return reply(h, 400, {})
            ids = [int(mutation[1])]
        elif h.command == "GET" and query:
            ids = list(map(int, query[1].split(",")))
        else:
            return reply(h, 404, {})
        cookie = h.headers.get("Cookie")
        if not cookie:
            return reply(h, 401, {})
        me = requests.get(bridge.seerr_url + "/api/v1/auth/me", headers={"Cookie": cookie},
                          timeout=5, allow_redirects=False)
        if me.status_code != 200:
            return reply(h, 401, {})
        uid = int(me.json()["id"])
        result = {}
        with closing(sqlite3.connect(os.environ["BRIDGE_DB"])) as db, closing(
                sqlite3.connect("file:" + os.environ["SEERR_DB"] + "?mode=ro", uri=True)) as sd:
            for rid in ids:
                data = db.execute("SELECT state,context FROM work WHERE seerr_id=?", (rid,)).fetchone()
                if not data:
                    continue
                state, ctx = data[0], json.loads(data[1])
                row = snapshot(sd, rid)
                if not ctx.get("kind"):
                    continue
                rights = access(bridge.routing, uid, row, state, ctx)
                if rights is None:
                    continue
                if mutation:
                    if not decide(db, rid, state, ctx, rights, uid, body):
                        return reply(h, 409, {})
                    try:
                        wakeups.put_nowait(True)
                    except queue.Full:
                        pass
                    return reply(h, 202, {})
                result[rid] = describe(row, state, ctx, rights)
        return reply(h, 404 if mutation else 200, result)
    except (ValueError, KeyError, TypeError):
        return reply(h, 400, {})
    except (requests.RequestException, OSError, sqlite3.Error):
        return reply(h, 503, {})

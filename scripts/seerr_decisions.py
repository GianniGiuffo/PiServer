"""Policy, ownership and durable choices for the Requests extension."""
import logging
import os
import re
import secrets
import time

import requests

from seerr_tracking import nightly_slot

LOG = logging.getLogger("seerr-bridge")


def snapshot(db, rid):
    row = db.execute("""SELECT r.requestedById,r.status,r.type,r.is4k,m.tmdbId
        FROM media_request r JOIN media m ON m.id=r.mediaId WHERE r.id=?""",
        (rid,)).fetchone()
    if not row:
        return None
    seasons = sorted(n for (n,) in db.execute(
        "SELECT seasonNumber FROM season_request WHERE requestId=?", (rid,)))
    return dict(owner=row[0], status=row[1], kind=row[2], four=row[3],
                tmdb=row[4], seasons=seasons)


def same_request(row, ctx):
    return bool(row and row["owner"] == ctx["requester"] and not row["four"]
                and row["tmdb"] == ctx["tmdb_id"] and row["kind"] == ctx["kind"]
                and row["seasons"] == ctx["seasons"])


def notify(rid, state):
    token = os.getenv("BRIDGE_TELEGRAM_BOT_TOKEN")
    chat = os.getenv("BRIDGE_TELEGRAM_CHAT_ID")
    if not token or not chat or os.getenv("BRIDGE_TELEGRAM_ENABLED") != "1":
        return
    labels = {"done": "disponibile", "needs_attention": "intervento necessario",
              "stopped": "interrotta", "review": "associazione da verificare"}
    if state not in labels:
        return
    try:
        requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                      json={"chat_id": chat, "text": f"Seerr · Richiesta #{rid} · {labels[state]}"},
                      timeout=5, allow_redirects=False).raise_for_status()
    except requests.RequestException:
        LOG.warning("Telegram delivery failed for request %s", rid)


class AccountError(Exception):
    pass


class Decisions:
    def auto_approves(self, uid):
        return uid == self.routing["admin"]

    def bind_account(self, ctx):
        row = self.seerr_db.execute(
            "SELECT jellyfinUserId FROM user WHERE id=?", (ctx["requester"],)).fetchone()
        uid = str(row[0] if row else "").replace("-", "").lower()
        if not re.fullmatch("[0-9a-f]{32}", uid) or uid != ctx.get("jf", uid):
            raise AccountError()
        try:
            account = self.sc_api("POST", "/api/seerr/account", json={"jellyfin_id": uid})
        except requests.HTTPError as error:
            if error.response.status_code in (403, 404, 409, 422):
                raise AccountError() from error
            raise
        if account["id"] != ctx.get("account", account["id"]):
            raise AccountError()
        ctx.update(jf=uid, account=account["id"], account_name=account["name"])

    def import_accounts(self):
        if time.monotonic() < self.next_import:
            return
        self.next_import = time.monotonic() + 300
        rows = self.seerr_db.execute("""SELECT id,jellyfinUserId FROM user
            WHERE jellyfinUserId IS NOT NULL AND id!=? AND (permissions & 34)!=0""",
            (self.routing["disabled"],))
        for uid, jf in rows:
            if self.imported.get(uid) == jf:
                continue
            try:
                self.bind_account({"requester": uid})
                self.imported[uid] = jf
            except (AccountError, requests.RequestException, KeyError):
                LOG.warning("Account sync deferred for Seerr ID %s", uid)

    def discover(self, request):
        rid, owner = request["id"], request["requestedBy"]["id"]
        kind = request["type"]
        ctx = dict(rid=rid, requester=owner, tmdb_id=request["media"]["tmdbId"], kind=kind,
                   seasons=sorted(s["seasonNumber"] for s in request.get("seasons") or []),
                   slot=nightly_slot(), check_after=int(time.time()) + 300)
        row = snapshot(self.seerr_db, rid)
        if (not same_request(row, ctx) or row["status"] not in (1, 2)
                or owner == self.routing["disabled"] or kind not in ("tv", "movie")):
            return
        self.save(rid, "matching", kind, [], ctx)

    def offer(self, rid, kind, ctx, options):
        ctx.update(options=options, nonce=secrets.token_urlsafe(16))
        self.save(rid, "review" if self.auto_approves(ctx["requester"]) else "choice", kind, [], ctx)

    def decision(self, rid, kind, ids, ctx):
        row = snapshot(self.seerr_db, rid)
        if not same_request(row, ctx) or row["status"] not in (1, 2):
            self.save(rid, "stopped", kind, ids, ctx)
            return
        task = ctx["decision"]
        action = task["action"]
        requires_choice = not self.auto_approves(ctx["requester"])
        if action == "stop":
            if row["status"] == 1:
                self.seerr_api("POST", f"/request/{rid}/decline")
            self.save(rid, "stopped", kind, ids, ctx)
            return
        if action == "retry":
            ctx.pop("options", None)
            ctx.pop("nonce", None)
            for key in ("reason", "retry_after", "source_attempts", "nightly",
                        "arr_status", "progress", "error", "force_arr"):
                ctx.pop(key, None)
            ctx.pop("decision")
            self.save(rid, "matching", kind, [], ctx)
            return
        if requires_choice and task["by"] != ctx["requester"] and not ctx.get("consent"):
            self.save(rid, "stopped", kind, ids, ctx)
            return
        self.bind_account(ctx)
        if row["status"] == 1:
            self.seerr_api("POST", f"/request/{rid}/approve")
        if not self.hold_seerr(rid, ctx["requester"]):
            return
        ctx["consent"] = ctx["requester"]
        if action == "select":
            ctx["selected"] = {k: v for k, v in ctx["options"][task["index"]].items() if k != "cover"}
        else:
            ctx["force_arr"] = True
        for key in ("options", "nonce", "decision", "retry_after", "source_attempts", "reason"):
            ctx.pop(key, None)
        self.save(rid, "matching", kind, [], ctx)

    def match_request(self, request, context):
        rid, kind = request["id"], request["type"]
        owner = context["requester"]
        row = snapshot(self.seerr_db, rid)
        if (not same_request(row, context) or row["status"] not in (1, 2)
                or owner == self.routing["disabled"]):
            self.save(rid, "stopped", kind, [], context)
            return
        self.bind_account(context)
        details = self.seerr_api("GET", f"/{kind}/{context['tmdb_id']}")
        title, wanted_year, _ = self.title_info(details, kind)
        if not title:
            raise RuntimeError("Missing title metadata")
        context.update(title=title, year=wanted_year, tvdb_id=request["media"].get("tvdbId"))
        if kind == "tv":
            if sorted(s["seasonNumber"] for s in request["seasons"]) != context["seasons"]:
                self.save(rid, "stopped", kind, [], context)
                return
            self.update_plan(request, details, context)
        present = self.library(kind, context)
        self.save(rid, "matching", kind, [], context)
        needs_choice = not self.auto_approves(owner) and context.get("consent") != owner
        if not needs_choice and not self.permitted(rid, context):
            self.save(rid, "stopped", kind, [], context)
            return
        if not needs_choice and present:
            self.save(rid, "monitoring", kind, [], context)
            return
        if kind == "tv" and context.get("ongoing") and not needs_choice:
            context["follow_seasons"] = context["seasons"]
            context.setdefault("follow_after", int(time.time()) + 4 * 3600)
        if context.pop("force_arr", False):
            if self.busy(rid, kind, context):
                return
            self.prepare_fallback(rid, kind, [], context)
            return
        try:
            if context.get("selected"):
                best, certain = context["selected"], True
            else:
                options, best, certain = self.options(kind, details, context)
                if needs_choice or (best and not certain):
                    for option in options:
                        self.add_preview(option, context, details)
                    self.offer(rid, kind, context, options)
                    return
            if not self.permitted(rid, context):
                self.save(rid, "stopped", kind, [], context)
                return
            if not best:
                if self.busy(rid, kind, context):
                    return
                self.prepare_fallback(rid, kind, [], context)
                return
            context.update(candidate=best, certain=certain)
            if kind == "tv":
                self.follow(best, context)
            if self.busy(rid, kind, context):
                return
            self.save(rid, "matching", kind, [], context)
            ids = self.create_sc(best, kind, context)
        except (requests.RequestException, OSError) as exc:
            if needs_choice:
                context["source_attempts"] = context.get("source_attempts", 0) + 1
                if context["source_attempts"] >= 3:
                    context["reason"] = "source"
                    self.offer(rid, kind, context, [])
                else:
                    context["retry_after"] = int(time.time()) + 30
                    self.save(rid, "matching", kind, [], context)
                return
            self.source_failure(rid, kind, [], context, exc)
            return
        if not ids:
            self.prepare_fallback(rid, kind, [], context)
            return
        self.save(rid, "running", kind, ids, context)
        self.monitor_sc(rid, kind, ids, context)

    def busy(self, rid, kind, ctx):
        try:
            skip = self.arr_progress(kind, ctx)
        except (requests.RequestException, KeyError, ValueError):
            ctx["arr_status"] = "unreachable"
            skip = True
        if skip:
            self.save(rid, "monitoring", kind, [], ctx)
        return skip

    def progress(self, ctx, rows):
        jobs = {}
        if any(r.get("job_id") and r["status"] == "downloading" for r in rows):
            try:
                jobs = {j["job_id"]: j for j in self.sc_api("GET", "/api/jobs")}
            except requests.RequestException:
                pass
        result = []
        for row in rows:
            item = {"state": row["status"], "season": row.get("season"),
                    "episode": row.get("episode_number")}
            job = jobs.get(row.get("job_id"), {})
            if job.get("status") in ("queued", "scheduled", "paused"):
                item["state"] = job["status"]
            p = job.get("progress") or {}
            if p.get("total") and isinstance(p.get("pct"), (float, int)):
                item["pct"] = round(max(0, min(p["pct"], 100)), 1)
            result.append(item)
        ctx["progress"] = result

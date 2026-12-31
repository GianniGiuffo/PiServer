"""Library confirmation, release dates and durable nightly retries for Seerr."""

from datetime import datetime, timedelta
import time
import json
import logging
from zoneinfo import ZoneInfo

import requests


ROME = ZoneInfo("Europe/Rome")
LOG = logging.getLogger("seerr-bridge")


def nightly_slot(now=None):
    """Use a calendar boundary, including the 23/25-hour days in Italy."""
    local = (now or datetime.now(ROME)).astimezone(ROME)
    return (local.date() - timedelta(days=int(local.hour < 3))).isoformat()


def pairs(mapping):
    return {(int(s), int(e)) for s, episodes in mapping.items() for e in episodes}


def grouped(episodes):
    result = {}
    for season, episode in sorted(episodes):
        result.setdefault(str(season), []).append(episode)
    return result


def episode_pairs(items):
    result = set()
    for item in items:
        if item.get("IsMissing") or item.get("LocationType") == "Virtual":
            continue
        first = item.get("IndexNumber")
        season = item.get("ParentIndexNumber")
        if first is not None and season is not None:
            last = item.get("IndexNumberEnd") or first
            result.update((season, ep) for ep in range(first, last + 1))
    return result


class Tracking:
    def update_plan(self, request, details, ctx):
        seasons = {int(s["seasonNumber"]) for s in request.get("seasons", [])}
        if not seasons:
            raise ValueError("No requested seasons")
        today = datetime.now(ROME).date().isoformat()
        counts = {s["seasonNumber"]: s.get("episodeCount", 0) for s in details.get("seasons", [])}
        expected, aired = {}, {}
        next_ep = details.get("nextEpisodeToAir") or {}
        for season in sorted(seasons):
            data = self.seerr_api("GET", f"/tv/{ctx['tmdb_id']}/season/{season}")
            dates = {int(e["episodeNumber"]): (e.get("airDate") or "")[:10]
                     for e in data["episodes"] if int(e.get("episodeNumber") or 0) > 0}
            if next_ep.get("seasonNumber") == season and next_ep.get("episodeNumber"):
                dates.setdefault(int(next_ep["episodeNumber"]), next_ep.get("airDate") or "")
            # Never close on an empty or truncated metadata response.
            if not dates or len(dates) < (counts.get(season) or 0):
                raise RuntimeError("Incomplete season metadata")
            expected[str(season)] = sorted(dates)
            aired[str(season)] = sorted(n for n, date in dates.items() if date and date <= today)
        ctx.update(expected=expected, aired=aired,
                   ongoing=bool(details.get("inProduction") or
                                details.get("status") in ("Returning Series", "In Production")
                                or pairs(expected) - pairs(aired)))

    def jellyfin(self, path, **params):
        key = json.loads(self.settings_path.read_text(encoding="utf-8"))["jellyfin"]["apiKey"]
        response = requests.get("http://jellyfin:8096" + path,
            headers={"Authorization": 'MediaBrowser Client="Seerr", Device="Bridge", '
                     f'DeviceId="seerr-bridge", Version="1", Token="{key}"'},
            params=dict(EnableImages=False, EnableUserData=False, **params),
            timeout=15, allow_redirects=False)
        response.raise_for_status()
        return response.json()["Items"]

    def library(self, kind, ctx):
        """Check provider IDs and episode numbers, not paths or a series-wide flag."""
        items = self.jellyfin("/Items", Recursive=True, Fields="ProviderIds",
                              IncludeItemTypes="Movie" if kind == "movie" else "Series")
        have = set()
        for item in items:
            ids = item.get("ProviderIds") or {}
            if item.get("LocationType") == "Virtual" or item.get("IsMissing"):
                continue
            if ids.get("Tmdb"):
                if str(ids["Tmdb"]) != str(ctx["tmdb_id"]):
                    continue
            elif not (kind == "tv" and ctx.get("tvdb_id") and
                      str(ids.get("Tvdb")) == str(ctx["tvdb_id"])):
                continue
            if kind == "movie":
                return True
            have.update(episode_pairs(self.jellyfin(f"/Shows/{item['Id']}/Episodes",
                                                    IsMissing=False)))
        if kind == "movie":
            return False
        expected = pairs(ctx["expected"])
        ctx["present"] = grouped(have & expected)
        return bool(expected) and expected <= have

    def sync_request(self, rid, kind, ctx, complete):
        """Let Seerr finish first. Repair stale rows only with both sources in agreement."""
        with self.seerr_db:
            row = self.seerr_db.execute("""
                SELECT r.status,m.status,m.id FROM media_request r JOIN media m ON m.id=r.mediaId
                WHERE r.id=? AND r.requestedById=? AND m.tmdbId=? AND r.is4k=0
                AND r.status IN (2,5)""", (rid, ctx["requester"], ctx["tmdb_id"])).fetchone()
            if not row:
                return False
            status, media, mid = row
            if kind == "tv":
                seasons = self.seerr_db.execute("""
                    SELECT sr.seasonNumber, sr.status, s.status FROM season_request sr
                    LEFT JOIN season s ON s.mediaId=? AND s.seasonNumber=sr.seasonNumber
                    WHERE sr.requestId=?""", (mid, rid)).fetchall()
                if {str(s) for s, _, _ in seasons} != set(ctx["expected"]):
                    return False
                ready = True
                for season, old, available in seasons:
                    wanted = set(ctx["expected"][str(season)])
                    present = set(ctx["present"].get(str(season), []))
                    confirmed = bool(wanted) and wanted <= present and available == 5
                    ready &= confirmed
                    # Seerr can close an airing season on the currently indexed
                    # subset. Reopen only on positive evidence of future episodes.
                    future = wanted - set(ctx["aired"].get(str(season), [])) - present
                    extension = wanted - present if ctx.get("new_episodes") else set()
                    if (future or extension) and media != 7 and available != 7:
                        if old == 5:
                            self.seerr_db.execute("""UPDATE season_request SET status=2,
                                updatedAt=CURRENT_TIMESTAMP WHERE requestId=? AND seasonNumber=?
                                AND status=5""", (rid, season))
                        if status == 5:
                            self.seerr_db.execute("""UPDATE media_request SET status=2,
                                updatedAt=CURRENT_TIMESTAMP WHERE id=? AND status=5
                                AND requestedById=? AND mediaId=?""", (rid, ctx["requester"], mid))
                    if confirmed and old == 2:
                        self.seerr_db.execute("""UPDATE season_request SET status=5,
                            updatedAt=CURRENT_TIMESTAMP WHERE requestId=? AND seasonNumber=?
                            AND status=2""", (rid, season))
            else:
                ready = media == 5
            if complete and ready and status == 2:
                self.seerr_db.execute("""UPDATE media_request SET status=5,
                    updatedAt=CURRENT_TIMESTAMP WHERE id=? AND status=2 AND requestedById=?
                    AND mediaId=?""", (rid, ctx["requester"], mid))
            return complete and ready

    def follow(self, candidate, ctx):
        # The downloader's native auto-approval covers ALL future seasons.
        # Keep a per-request subscription here instead, never broaden the scope.
        if ctx.get("ongoing") and ctx.get("certain"):
            ctx["follow_seasons"] = sorted(map(int, ctx["expected"]))
            ctx.setdefault("follow_after", int(time.time()) + 4 * 3600)

    def arr_progress(self, kind, ctx):
        """Protect files in import and queued downloads from nightly duplication."""
        if kind == "movie":
            records = self.arr.call(kind, "GET", "/movie", params={"tmdbId": ctx["tmdb_id"]})
            item = next((r for r in records if r.get("tmdbId") == ctx["tmdb_id"]), None)
        elif ctx.get("tvdb_id"):
            records = self.arr.call(kind, "GET", "/series", params={"tvdbId": ctx["tvdb_id"]})
            item = next((r for r in records if r.get("tvdbId") == ctx["tvdb_id"]), None)
        elif ctx.get("arr_id"):
            try:
                item = self.arr.call(kind, "GET", f"/series/{ctx['arr_id']}")
            except requests.HTTPError as error:
                if error.response.status_code != 404:
                    raise
                item = None
        else:
            item = None
        ctx["arr_busy"] = {}
        ctx.pop("arr_pct", None)
        if not item:
            ctx["arr_status"] = "absent"
            return False
        field = "movieId" if kind == "movie" else "seriesId"
        queue = self.arr.call(kind, "GET", "/queue", params={field: item["id"], "pageSize": 1000})
        jobs = [r for r in queue["records"] if r.get(field) == item["id"]
                and r.get("status") not in ("failed", "error")]
        if kind == "movie":
            self.queue_progress(ctx, jobs)
        ctx["arr_status"] = "queued" if jobs else "monitoring"
        if kind == "movie":
            if item.get("hasFile"):
                ctx["arr_status"] = "imported"
            return bool(jobs or item.get("hasFile"))
        episodes = self.arr.call(kind, "GET", "/episode", params={"seriesId": item["id"]})
        wanted = {e["id"] for e in episodes
                  if (e.get("seasonNumber"), e.get("episodeNumber")) in pairs(ctx["expected"])}
        self.queue_progress(ctx, [r for r in jobs if r.get("episodeId") in wanted])
        queued = {r.get("episodeId") for r in jobs}
        busy = {(e["seasonNumber"], e["episodeNumber"]) for e in episodes
                if e.get("hasFile") or e["id"] in queued}
        ctx["arr_busy"] = grouped(busy & pairs(ctx["expected"]))
        return None in queued

    @staticmethod
    def queue_progress(ctx, jobs):
        if jobs and all(j.get("size") and j.get("sizeleft") is not None for j in jobs):
            pct = 100 * (1 - sum(j["sizeleft"] for j in jobs) / sum(j["size"] for j in jobs))
            ctx["arr_pct"] = round(max(0, min(pct, 100)), 1)

    def permitted(self, rid, ctx):
        if ctx.get("kind"):
            from seerr_decisions import snapshot, same_request
            row = snapshot(self.seerr_db, rid)
            if (not same_request(row, ctx) or row["status"] != 2 or not ctx.get("jf") or
                    (not self.auto_approves(ctx["requester"]) and not ctx.get("restored")
                     and ctx.get("consent") != ctx["requester"])):
                return False
            linked = self.seerr_db.execute("SELECT jellyfinUserId FROM user WHERE id=?",
                                           (ctx["requester"],)).fetchone()
            if not linked or str(linked[0]).lower().replace("-", "") != ctx["jf"]:
                return False
        if not ctx.get("restored"):
            return self.hold_seerr(rid, ctx["requester"])
        # Explicit one-time enrollment of a transferred, formerly approved request.
        # This must never change the normal user cutoff for other historical rows.
        return self.seerr_db.execute("""
            SELECT 1 FROM media_request r JOIN media m ON m.id=r.mediaId
            WHERE r.id=? AND r.status=2 AND r.is4k=0 AND r.requestedById=?
            AND r.modifiedById=? AND m.tmdbId=?""",
            (rid, self.routing["tommaso"], self.routing["admin"], ctx["tmdb_id"])
        ).fetchone() is not None

    def retry_source(self, rid, kind, ids, ctx, details):
        """One targeted SC pass per night. Never repeat an Arr search command."""
        candidate, certain = self.find_candidate(kind, details, ctx)
        if not candidate or not certain:
            ctx["search_result"] = "ambiguous" if candidate else "not_found"
            return
        if not self.permitted(rid, ctx):
            return
        ctx.update(candidate=candidate, certain=True, search_result="found")
        if kind == "tv":
            self.follow(candidate, ctx)
        if ctx.get("skip_source"):
            return
        seasons = list(map(int, ctx.get("expected", {}))) if kind == "tv" else None
        rows = self.sc_rows_for(candidate, seasons, ctx)
        if any(r["status"] in ("denied", "cancelled") for r in rows):
            ctx["reason"] = "cancelled"
            self.save(rid, "stopped", kind, ids, ctx)
            return
        if kind == "movie":
            if not any(r["status"] in ("pending", "approved", "downloading",
                       "needs_attention", "denied", "cancelled") or self.source_success(r)
                       for r in rows):
                self.submit_one(candidate, ctx)
        else:
            missing = pairs(ctx["aired"]) - pairs(ctx["present"]) - pairs(ctx["arr_busy"])
            self.submit_episodes(candidate, missing, rows, ctx)
        rows = self.sc_rows_for(candidate, seasons, ctx)
        active = [r["id"] for r in rows if r["status"] in
                  ("pending", "approved", "downloading", "needs_attention")]
        if active:
            ctx["nightly"] = True
            self.save(rid, "running", kind, active, ctx)

    def track(self, rid, kind, ids, ctx, state):
        """Return True when the current tick should skip other work."""
        now = int(time.time())
        slot = nightly_slot()
        due = ctx.get("slot") != slot
        follow_due = bool(ctx.get("follow_seasons") and now >= ctx.get("follow_after", 0))
        due = due or follow_due
        status = self.seerr_db.execute(
            "SELECT status,requestedById FROM media_request WHERE id=?", (rid,)).fetchone()
        if not status or status[1] != ctx["requester"] or status[0] not in (2, 5):
            self.save(rid, "stopped", kind, ids, ctx)
            return True
        if (ctx["requester"] == self.routing["disabled"] or
                (status[0] == 2 and not self.permitted(rid, ctx))):
            self.save(rid, "stopped", kind, ids, ctx)
            return True
        if state == "done" and not follow_due:
            return True
        if now < ctx.get("check_after", 0) and (not due or ctx.get("attempt") == slot):
            return state == "monitoring" or status[0] == 5
        ctx["attempt"] = slot
        ctx["check_after"] = now + 300
        self.save(rid, state, kind, ids, ctx)
        details = None
        if due and kind == "tv":
            request = self.seerr_api("GET", f"/request/{rid}")
            details = self.seerr_api("GET", f"/tv/{ctx['tmdb_id']}")
            if sorted(s["seasonNumber"] for s in request["seasons"]) != sorted(map(int, ctx["expected"])):
                self.save(rid, "stopped", kind, ids, ctx)
                return True
            before = pairs(ctx["expected"])
            self.update_plan(request, details, ctx)
            if state == "done":
                if pairs(ctx["expected"]) - before:
                    ctx["new_episodes"] = True
                else:
                    if not ctx.get("ongoing"):
                        ctx.pop("follow_seasons", None)
                    ctx["follow_after"] = now + 4 * 3600
                    self.save(rid, "done", kind, ids, ctx)
                    return True
            if ctx.get("follow_seasons"):
                ctx["follow_after"] = now + 4 * 3600
        complete = self.library(kind, ctx)
        ctx["indexed"] = complete
        if self.sync_request(rid, kind, ctx, complete):
            self.save(rid, "done", kind, ids, ctx)
            return True
        if state == "done":
            state = "monitoring"
            status = self.seerr_db.execute("SELECT status FROM media_request WHERE id=?", (rid,)).fetchone()
        # A native completion can arrive before the library check. Never initiate
        # another download on an already completed or removed Seerr request.
        if complete or status[0] == 5:
            ctx["slot"] = slot
            self.save(rid, "monitoring", kind, ids, ctx)
            return True
        if state != "monitoring":
            ctx["slot"] = slot
            self.save(rid, state, kind, ids, ctx)
            return False
        try:
            ctx["skip_source"] = self.arr_progress(kind, ctx)
        except (requests.RequestException, KeyError, ValueError):
            ctx.update(arr_status="unreachable", skip_source=True)
        self.save(rid, state, kind, ids, ctx)
        if due:
            if ctx.get("kind"):
                self.bind_account(ctx)
            details = details or self.seerr_api("GET", f"/{kind}/{ctx['tmdb_id']}")
            # Record the slot before making an external write. A restart is
            # reconciled from the source queue rather than resubmitting a batch.
            ctx["slot"] = slot
            self.save(rid, state, kind, ids, ctx)
            try:
                self.retry_source(rid, kind, ids, ctx, details)
            except (requests.RequestException, RuntimeError, LookupError, ValueError) as error:
                ctx["search_result"] = "deferred"
                LOG.warning("Nightly check %s deferred: %s", rid, type(error).__name__)
            if self.work(rid)[0] == "monitoring":
                self.save(rid, state, kind, ids, ctx)
            LOG.info("Nightly check %s for request %s: %s", slot, rid, ctx.get("search_result"))
        return True

"""Targeted routing checks; these never contact services or start downloads."""

from __future__ import annotations

import importlib.util
import sqlite3
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
spec = importlib.util.spec_from_file_location(
    "seerr_priority_bridge", ROOT / "scripts/seerr-streamingcommunity-bridge.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class RequestPolicyTests(unittest.TestCase):
    def setUp(self):
        self.bridge = module.Bridge.__new__(module.Bridge)
        self.bridge.routing = dict(admin=1, admin_start=4, disabled=2, tommaso=3, start=18)
        self.db = self.bridge.seerr_db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.executescript("""
            CREATE TABLE user(id INTEGER PRIMARY KEY, username, jellyfinUsername, jellyfinUserId);
            INSERT INTO user VALUES (1,NULL,'admin','a'), (2,'NormalUser',NULL,NULL),
                                    (3,NULL,'Tommaso','b'), (4,'Other',NULL,NULL);
            CREATE TABLE media_request(id INTEGER PRIMARY KEY, requestedById INTEGER,
                                       status INTEGER, modifiedById INTEGER, updatedAt);
        """)
        self.bridge.db = sqlite3.connect(":memory:")
        self.addCleanup(self.bridge.db.close)
        self.bridge.db.execute("""CREATE TABLE work(seerr_id INTEGER PRIMARY KEY, state,
            media_type, sc_ids, missing, updated_at, context)""")
        self.bridge.library = Mock(return_value=False)
        self.bridge.assert_arr_disconnected = Mock()
        self.bridge.seerr_api = Mock()
        self.bridge.sc_api = Mock()
        self.bridge.dispatch_fallback = Mock()
        self.bridge.check_routing()

    def request(self, rid, user, status=1, approver=None):
        self.db.execute("INSERT INTO media_request VALUES(?,?,?,?,NULL)",
                        (rid, user, status, approver))
        return {"id": rid, "requestedBy": {"id": user}, "media": {"tmdbId": 123},
                "type": "movie"}

    def test_bad_configuration_fails_closed(self):
        for key, value in [("tommaso", 4), ("disabled", 3), ("start", 0)]:
            with self.subTest(key=key):
                original = self.bridge.routing[key]
                self.bridge.routing[key] = value
                with self.assertRaises(RuntimeError):
                    self.bridge.check_routing()
                self.bridge.routing[key] = original

    def test_cutoffs_and_statuses(self):
        self.request(1, 3, 2, 1)  # transferred history
        self.request(3, 1, 2, 1)
        self.request(4, 1, 2, 1)
        self.request(17, 4, 2, 3)
        self.request(18, 3, 2, 3)
        self.request(19, 3, 2, 3)
        self.request(20, 3, 3, 1)
        self.request(21, 4, 2, 1)
        self.request(22, 4, 2, 3)
        self.request(23, 4, 2, 4)
        self.request(24, 4, 2)
        self.request(25, 4, 3, 3)
        self.request(26, 4, 5, 3)
        self.assertEqual(self.bridge.new_ids(), [4, 18, 19, 21, 22])
        self.assertFalse(self.bridge.hold_seerr(1, 3))
        self.assertFalse(self.bridge.hold_seerr(23, 4))
        self.assertFalse(self.bridge.hold_seerr(25, 4))

    def test_disabled_user_never_claimed_even_after_approval(self):
        for rid, status in [(18, 1), (19, 2)]:
            request = self.request(rid, 2, status, 3)
            self.bridge.start_request(request)
            self.assertFalse(self.bridge.hold_seerr(rid, 2))
            self.assertIsNone(self.bridge.work(rid))
        self.assertEqual(self.bridge.new_ids(), [])

    def test_guest_waits_then_starts_once_when_tommaso_approves(self):
        request = self.request(18, 4)
        self.bridge.tick()
        self.bridge.seerr_api.assert_not_called()
        self.assertFalse(self.bridge.hold_seerr(18, 4))
        self.db.execute("UPDATE media_request SET status=2, modifiedById=3 WHERE id=18")
        self.bridge.seerr_api.side_effect = [request, {"title": "Example"}]
        self.bridge.sc_candidates = Mock(return_value=[{"id": 8, "tmdb_id": 123}])
        self.bridge.create_sc = Mock(return_value=[71])
        self.bridge.sc_api.return_value = {"id": 71, "status": "available"}
        self.bridge.tick()
        self.bridge.tick()
        self.bridge.create_sc.assert_called_once()
        self.assertEqual(self.bridge.work(18)[0], "monitoring")
        self.assertEqual(self.db.execute(
            "SELECT status,requestedById,modifiedById FROM media_request").fetchone(),
            (2, 4, 3))

    def test_tommaso_starts_without_manual_approval(self):
        request = self.request(18, 3, 2, 3)
        self.bridge.seerr_api.side_effect = [request, {"title": "Example"}]
        self.bridge.sc_candidates = Mock(return_value=[])
        self.bridge.tick()
        self.bridge.sc_candidates.assert_called_once()
        self.assertEqual(self.bridge.new_ids(), [])

    def test_declined_between_poll_and_claim(self):
        request = self.request(18, 4, 2, 3)
        self.assertEqual(self.bridge.new_ids(), [18])
        self.db.execute("UPDATE media_request SET status=3 WHERE id=18")
        self.bridge.start_request(request)
        self.assertIsNone(self.bridge.work(18))
        self.assertFalse(self.bridge.hold_seerr(18, 4))

    def test_disabled_user_cannot_resume_download_or_fallback(self):
        for rid, state in [(18, "running"), (19, "fallback_prepare")]:
            self.request(rid, 2, 5, 3)
            self.bridge.save(rid, state, "movie", [77], {"requester": 2})
        self.bridge.tick()
        self.bridge.sc_api.assert_not_called()
        self.bridge.dispatch_fallback.assert_not_called()


class PriorityRoutingTests(unittest.TestCase):
    def bridge(self):
        bridge = module.Bridge.__new__(module.Bridge)
        bridge.hold_seerr = Mock(return_value=True)
        bridge.sc_api = Mock()
        bridge.save = Mock()
        bridge.prepare_fallback = Mock()
        bridge.assert_arr_disconnected = Mock()
        bridge.seerr_api = Mock(return_value={"title": "Example"})
        return bridge

    def test_admin_movie_completed_by_source_never_reaches_arr(self):
        bridge = self.bridge()
        bridge.sc_api.return_value = {"id": 71, "status": "available"}
        bridge.arr = SimpleNamespace(movie=Mock(), series=Mock())
        bridge.monitor_sc(10, "movie", [71], {"requester": 1, "certain": True})
        bridge.prepare_fallback.assert_not_called()
        bridge.arr.movie.assert_not_called()
        self.assertEqual(bridge.save.call_args.args[1], "monitoring")

    def test_localized_subtitle_is_manual_match_instead_of_arr_fallback(self):
        source = {"id": 842,
                  "name": "Toy Story 2 - Woody & Buzz alla riscossa",
                  "release_date": None, "tmdb_id": None}
        other_sequel = {"id": 871, "name": "Toy Story 4",
                        "release_date": None, "tmdb_id": None}
        chosen, certain = module.choose([source, other_sequel],
                                        ["Toy Story 2"], "1999", 863)
        self.assertEqual(chosen, source)
        self.assertFalse(certain)

    def test_source_metadata_uses_current_site_version(self):
        for media_type in ("movie", "tv"):
            with self.subTest(media_type=media_type):
                bridge = self.bridge()
                bridge.sc_api.side_effect = [
                    [{"id": 71, "name": "Example", "slug": "example"}],
                    [],
                    [],
                    {"valid": True, "version": "site-build"},
                    {"tmdb_id": 123},
                ]
                rows = bridge.sc_candidates(["Example"], media_type)
                self.assertEqual(rows[0]["tmdb_id"], 123)
                bridge.sc_api.assert_any_call("GET", "/api/domain")
                bridge.sc_api.assert_called_with(
                    "GET", f"/api/metadata/{media_type}/71",
                    params={"slug": "example", "version": "site-build"})

    def test_only_failed_tv_episode_is_handed_to_fallback(self):
        bridge = self.bridge()
        rows = [
            {"id": 71, "status": "available", "season": 2, "episode_number": 1},
            {"id": 72, "status": "failed", "season": 2, "episode_number": 2},
        ]
        bridge.sc_api.side_effect = rows + rows
        context = {"requester": 1, "certain": True, "aired": {"2": [1, 2]}}
        bridge.monitor_sc(11, "tv", [71, 72], context)
        self.assertEqual(bridge.prepare_fallback.call_args.args[4], {2: {2}})

    def test_movie_failure_goes_to_radarr_once(self):
        bridge = self.bridge()
        bridge.arr = SimpleNamespace(movie=Mock(return_value=(21, False)),
                                     search_movie=Mock())
        context = {"tmdb_id": 123}
        bridge.dispatch_fallback(12, "movie", [71], context)
        bridge.arr.movie.assert_called_once()
        bridge.arr.search_movie.assert_not_called()
        self.assertEqual(bridge.save.call_args.args[1], "monitoring")

    def test_new_radarr_movie_defers_search_until_intent_is_saved(self):
        from seerr_arr_fallback import ArrFallback

        arr = ArrFallback.__new__(ArrFallback)
        arr.movie_profile = 7
        arr.movie_root = "/data/Films"
        arr.minimum_availability = "released"

        def api(_kind, method, path, **kwargs):
            if method == "GET" and path == "/movie/lookup":
                return [{"tmdbId": 863, "title": "Toy Story 2", "year": 1999}]
            if method == "POST" and path == "/movie":
                self.assertEqual(kwargs["json"]["addOptions"],
                                 {"searchForMovie": False})
                return {"id": 201}
            self.fail(f"Unexpected API call {method} {path}")

        arr.call = Mock(side_effect=api)
        self.assertEqual(arr.movie(863, {"title": "Toy Story 2",
                                         "releaseDate": "1999-11-24"}),
                         (201, True))

    def test_movie_command_is_recorded_before_search(self):
        bridge = self.bridge()
        bridge.arr = SimpleNamespace(movie=Mock(return_value=(201, True)),
                                     search_movie=Mock())
        context = {"tmdb_id": 863}
        bridge.dispatch_fallback(13, "movie", [], context)
        self.assertEqual([call.args[1] for call in bridge.save.call_args_list],
                         ["fallback_command_intent", "monitoring"])
        bridge.arr.search_movie.assert_called_once_with(201)

    def test_series_without_tvdb_id_uses_real_sonarr_lookup(self):
        from seerr_arr_fallback import ArrFallback

        arr = ArrFallback.__new__(ArrFallback)
        arr.call = Mock(return_value=[
            {"id": 22, "title": "Example", "year": 2024, "tvdbId": 54321},
            {"title": "Unrelated", "year": 2024, "tvdbId": 99},
        ])
        result = arr.lookup_series("Example", "2024", None)
        self.assertEqual(result["tvdbId"], 54321)
        self.assertEqual(arr.call.call_args.kwargs["params"], {"term": "Example"})

    def test_sonarr_searches_only_missing_episode_without_tvdb_id(self):
        from seerr_arr_fallback import ArrFallback

        arr = ArrFallback.__new__(ArrFallback)
        arr.lookup_series = Mock(return_value={
            "id": 30, "tvdbId": 54321, "title": "Example", "year": 2024})

        def api(_kind, method, path, **_kwargs):
            if method == "GET" and path == "/series":
                return [{"id": 30, "tvdbId": 54321, "monitored": True}]
            if method == "GET" and path == "/episode":
                return [{"id": 101, "seasonNumber": 2, "episodeNumber": 1,
                         "hasFile": True},
                        {"id": 102, "seasonNumber": 2, "episodeNumber": 2,
                         "hasFile": False}]
            if method == "PUT" and path == "/episode/monitor":
                return {}
            self.fail(f"Unexpected API call {method} {path}")

        arr.call = Mock(side_effect=api)
        arr.series_profile = 7
        arr.series_root = "/data/Series"
        series_id, episodes = arr.series("Example", "2024", None, {2: {2}})
        self.assertEqual((series_id, episodes), (30, [102]))
        arr.call.assert_any_call("tv", "PUT", "/episode/monitor",
                                 json={"episodeIds": [102], "monitored": True})

    def test_new_sonarr_series_does_not_search_whole_season(self):
        from seerr_arr_fallback import ArrFallback

        arr = ArrFallback.__new__(ArrFallback)
        arr.series_profile = 7
        arr.series_root = "/data/Series"
        arr.lookup_series = Mock(return_value={
            "title": "Example", "tvdbId": 54321,
            "seasons": [{"seasonNumber": 1}, {"seasonNumber": 2}]})

        def api(_kind, method, path, **kwargs):
            if method == "GET" and path == "/series":
                return []
            if method == "POST" and path == "/series":
                self.assertFalse(kwargs["json"]["addOptions"]
                                 ["searchForMissingEpisodes"])
                self.assertTrue(all(not season["monitored"] for season in
                                    kwargs["json"]["seasons"]))
                return {"id": 30, "monitored": True}
            if method == "GET" and path == "/episode":
                return [{"id": 102, "seasonNumber": 2,
                         "episodeNumber": 2, "hasFile": False}]
            if method == "PUT" and path == "/episode/monitor":
                return {}
            self.fail(f"Unexpected API call {method} {path}")

        arr.call = Mock(side_effect=api)
        self.assertEqual(arr.series("Example", "2024", None, {2: {2}}),
                         (30, [102]))


if __name__ == "__main__":
    unittest.main()

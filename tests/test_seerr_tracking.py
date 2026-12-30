"""State transitions with local SQLite and simulated services only."""

import sqlite3
import unittest
from datetime import datetime
from unittest.mock import Mock, patch

from test_seerr_priority import module
from seerr_tracking import nightly_slot, ROME


class MonitoringTests(unittest.TestCase):
    def setUp(self):
        self.b = module.Bridge.__new__(module.Bridge)
        self.b.routing = dict(admin=1, admin_start=4, disabled=2, tommaso=3, start=18)
        self.b.db = sqlite3.connect(":memory:")
        self.addCleanup(self.b.db.close)
        self.b.db.execute("""CREATE TABLE work(seerr_id INTEGER PRIMARY KEY, state,
            media_type, sc_ids, missing, updated_at, context)""")
        self.b.db.execute("CREATE TABLE decisions(seerr_id INTEGER PRIMARY KEY,state,task)")
        db = self.b.seerr_db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.executescript("""
            CREATE TABLE media_request(id INTEGER PRIMARY KEY, requestedById,
                status,modifiedById,mediaId,is4k,updatedAt);
            INSERT INTO media_request VALUES(18,3,2,3,11,0,NULL);
            CREATE TABLE media(id INTEGER PRIMARY KEY,tmdbId,status);
            INSERT INTO media VALUES(11,123,3);
            CREATE TABLE season_request(requestId,seasonNumber,status,updatedAt);
            INSERT INTO season_request VALUES(18,2,2,NULL);
            CREATE TABLE season(mediaId,seasonNumber,status);
            INSERT INTO season VALUES(11,2,5);
        """)
        self.ctx = dict(requester=3, tmdb_id=123, tvdb_id=987, slot="2020-01-01",
                        expected={"2": [1, 2]}, aired={"2": [1]}, present={}, jf="b"*32, account=3)
        self.b.sc_api = Mock(return_value={"id":66,"owner":3})
        self.b.seerr_api = Mock(return_value={"title": "Title"})
        self.b.arr = Mock()
        self.b.jellyfin = Mock(return_value=[])
        self.b.assert_arr_disconnected = Mock()
        self.candidate = dict(id=45, name="Title", slug="title", tmdb_id=123)

    def test_calendar_boundary_and_dst(self):
        for day in ("2026-03-29", "2026-10-25"):
            at = datetime.fromisoformat(day + "T03:00").replace(tzinfo=ROME)
            self.assertEqual(nightly_slot(at), day)
            self.assertNotEqual(nightly_slot(at.replace(hour=1)), day)
            self.assertEqual(nightly_slot(at.replace(hour=23)), day)
        self.assertEqual(nightly_slot(datetime(2026, 1, 1, 2, 59, tzinfo=ROME)), "2025-12-31")

    def test_retries_once_per_slot_even_after_restart_and_no_results(self):
        self.b.find_candidate = Mock(return_value=(None, False))
        self.b.arr.call.return_value = []
        self.b.save(18, "monitoring", "movie", [], self.ctx)
        with patch("seerr_tracking.nightly_slot", return_value="2026-12-26"):
            self.b.tick()
            self.b.tick()
        self.b.find_candidate.assert_called_once()
        with patch("seerr_tracking.nightly_slot", return_value="2026-12-27"):
            self.b.tick()
        self.assertEqual(self.b.find_candidate.call_count, 2)
        self.assertEqual(self.b.work(18)[0], "monitoring")
        self.b.arr.search_movie.assert_not_called()

    def test_retry_queues_only_after_discovery(self):
        self.b.find_candidate = Mock(return_value=(self.candidate, True))
        self.b.sc_rows_for = Mock(side_effect=[[], [{"id": 66, "status": "pending"}]])
        self.b.arr.call.return_value = []
        self.b.save(18, "monitoring", "movie", [], self.ctx)
        self.b.tick()
        self.assertEqual(self.b.work(18)[:3], ("running", "movie", [66]))
        self.assertEqual(self.b.sc_api.call_args.args, ("POST", "/api/seerr/order"))
        self.b.arr.search_movie.assert_not_called()

    def test_queue_or_file_prevents_duplicate(self):
        self.b.find_candidate = Mock(return_value=(self.candidate, True))
        for has_file in (True, False):
            self.b.arr.call.side_effect = [
                [{"id": 8, "tmdbId": 123, "hasFile": has_file}],
                {"records": [] if has_file else [{"movieId": 8, "status": "downloading"}]},
            ]
            self.b.save(18, "monitoring", "movie", [], self.ctx)
            self.b.tick()
            self.b.sc_api.assert_not_called()
            self.assertEqual(self.b.work(18)[0], "monitoring")

    def test_partial_series_whole_requested_season(self):
        self.b.seerr_db.execute("UPDATE media SET status=4")
        self.b.jellyfin.side_effect = [
            [{"Id": "a", "ProviderIds": {"Tvdb": "987"}}],
            [{"ParentIndexNumber": 2, "IndexNumber": 1, "IndexNumberEnd": 2}]]
        self.ctx["slot"] = nightly_slot()
        self.b.save(18, "monitoring", "tv", [], self.ctx)
        self.b.tick()
        self.assertEqual(self.b.work(18)[0], "done")
        for table in ("media_request", "season_request"):
            self.assertEqual(self.b.seerr_db.execute(f"SELECT status FROM {table}").fetchone()[0], 5)
        self.assertEqual(self.b.seerr_db.execute("SELECT status FROM media").fetchone()[0], 4)

    def test_no_completion_on_virtual_or_wrong_episode(self):
        self.b.jellyfin.side_effect = [
            [{"Id": "a", "ProviderIds": {"Tmdb": "123"}}],
            [{"ParentIndexNumber": 2, "IndexNumber": 1},
             {"ParentIndexNumber": 2, "IndexNumber": 2, "LocationType": "Virtual"},
             {"ParentIndexNumber": 3, "IndexNumber": 2}]]
        self.assertFalse(self.b.library("tv", self.ctx))
        self.assertFalse(self.b.sync_request(18, "tv", self.ctx, False))
        self.assertEqual(self.ctx["present"], {"2": [1]})

    def test_airing_season_does_not_close_after_only_released_episodes(self):
        self.b.seerr_db.execute("UPDATE media_request SET status=5")
        self.b.seerr_db.execute("UPDATE season_request SET status=5")
        self.ctx["present"] = {"2": [1]}
        self.assertFalse(self.b.sync_request(18, "tv", self.ctx, False))
        for table in ("media_request", "season_request"):
            self.assertEqual(self.b.seerr_db.execute(f"SELECT status FROM {table}").fetchone()[0], 2)

    def test_wait_for_seerr_scan_without_redownloading(self):
        self.b.jellyfin.return_value = [{"ProviderIds": {"Tmdb": "123"}}]
        self.b.save(18, "monitoring", "movie", [], self.ctx)
        self.b.tick()
        self.assertEqual(self.b.work(18)[0], "monitoring")
        self.b.sc_api.assert_not_called()
        self.b.seerr_db.execute("UPDATE media SET status=5")
        self.b.save(18, "monitoring", "movie", [], self.ctx)
        self.b.tick()
        self.assertEqual(self.b.work(18)[0], "done")

    def test_future_and_undated_episodes_do_not_go_to_sonarr(self):
        self.b.seerr_api.return_value = {"episodes": [
            {"episodeNumber": 1, "airDate": "2020-10-10"},
            {"episodeNumber": 2, "airDate": "2099-12-20"},
            {"episodeNumber": 3, "airDate": None}]}
        self.b.update_plan({"seasons": [{"seasonNumber": 2}]}, {}, self.ctx)
        self.assertTrue(self.ctx["ongoing"])
        self.assertEqual(self.ctx["expected"], {"2": [1, 2, 3]})
        self.ctx["present"] = {"2": [1]}
        self.b.prepare_fallback(18, "tv", [], self.ctx)
        self.b.arr.series.assert_not_called()
        self.assertEqual(self.b.work(18)[0], "monitoring")

    def test_follow_only_requested_seasons(self):
        self.ctx.update(ongoing=True, certain=True)
        self.b.follow(self.candidate, self.ctx)
        self.assertEqual(self.ctx["follow_seasons"], [2])
        self.assertTrue(self.ctx["follow_after"])
        self.b.sc_api.assert_not_called()

    def test_no_follow_on_uncertain_or_ended_show(self):
        self.ctx.update(ongoing=True, certain=False)
        self.b.follow(self.candidate, self.ctx)
        self.ctx.update(ongoing=False, certain=True)
        self.b.follow(self.candidate, self.ctx)
        self.assertNotIn("follow_seasons", self.ctx)

    def test_remake_uses_premiere_year_from_verified_tmdb_match(self):
        self.b.sc_candidates = Mock(return_value=[dict(self.candidate, release_date=None)])
        best, certain = self.b.find_candidate("tv", {
            "name": "Title", "firstAirDate": "2024-02-22"}, self.ctx)
        self.assertTrue(certain)
        self.assertEqual(best["release_date"], "2024")

    def test_outside_season_rejected_before_order(self):
        with self.assertRaises(ValueError):
            self.b.submit_one(self.candidate, self.ctx, 3, 1)
        self.b.sc_api.assert_not_called()

    def test_follow_does_not_expand_to_new_season(self):
        self.b.seerr_db.execute("UPDATE media_request SET status=5")
        self.ctx.update(ongoing=True, follow_seasons=[2], follow_after=1,
                        present={"2": [1, 2]})
        self.b.seerr_api.side_effect = [
            {"seasons": [{"seasonNumber": 2}]},
            {"inProduction": True, "seasons":[{"seasonNumber": 2, "episodeCount": 2},
                                              {"seasonNumber": 3, "episodeCount": 8}]},
            {"episodes": [{"episodeNumber": n, "airDate": "2023-10-10"} for n in (1,2)]}]
        self.b.save(18, "done", "tv", [], self.ctx)
        self.b.tick()
        state, _, _, ctx = self.b.work(18)
        self.assertEqual(state, "done")
        self.assertEqual(list(ctx["expected"]), ["2"])
        self.assertGreater(ctx["follow_after"], 1)
        self.b.sc_api.assert_not_called()
        self.b.arr.series.assert_not_called()

    def test_submit_only_missing_episodes(self):
        self.ctx["aired"] = {"2": [1, 2, 3]}
        self.b.sc_api.side_effect = [
            {"version": "v"}, {"seasons": [2]}, {"token": "test"},
            [{"n": 1}, {"n": 2}, {"n": 3, "in_library": True}, {"n": 4}], {"id": 12, "owner": 3}]
        self.b.submit_episodes(self.candidate, {(2, 1), (2, 2), (2, 3)}, [
            {"season": 2, "episode_number": "1", "status": "downloading"}], self.ctx)
        writes = [c.kwargs["json"] for c in self.b.sc_api.call_args_list if c.args[0] == "POST"]
        self.assertEqual([r["item"]["episode_number"] for r in writes], ["2"])

    def test_guest_requires_authorized_approval_on_resume(self):
        self.b.seerr_db.execute("UPDATE media_request SET requestedById=4,modifiedById=4")
        self.ctx.update(requester=4)
        self.b.save(18, "monitoring", "movie", [], self.ctx)
        self.b.tick()
        self.assertEqual(self.b.work(18)[0], "stopped")
        self.b.sc_api.assert_not_called()

    def test_reject_or_delete_stops_retry(self):
        self.b.seerr_db.execute("UPDATE media_request SET status=3")
        self.b.save(18, "monitoring", "movie", [], self.ctx)
        self.b.tick()
        self.assertEqual(self.b.work(18)[0], "stopped")
        self.b.sc_api.assert_not_called()
        self.b.jellyfin.assert_not_called()

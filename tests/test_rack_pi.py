from __future__ import annotations

import re
import unittest
from pathlib import Path


REPO = Path(__file__).resolve().parents[1]
RACK = REPO / "rack-pi"


class RackPiArchitectureTests(unittest.TestCase):
    def read(self, relative: str) -> str:
        return (REPO / relative).read_text(encoding="utf-8")

    def test_rest_server_is_append_only_and_tailnet_bound(self) -> None:
        compose = self.read("rack-pi/compose.yaml")
        self.assertIn("OPTIONS: --append-only --private-repos", compose)
        self.assertIn("${RACK_PI_TAILSCALE_IP", compose)
        self.assertNotIn('"0.0.0.0:8000:8000', compose)
        self.assertIn('restart: "no"', compose)

    def test_homepage_never_mounts_docker_socket(self) -> None:
        compose = self.read("rack-pi/compose.yaml")
        homepage = compose.split("  homepage:", 1)[1].split("  uptime-kuma:", 1)[0]
        self.assertNotIn("/var/run/docker.sock", homepage)
        self.assertIn("docker-socket-proxy", compose)

    def test_minipc_uptime_kuma_resolves_rack_pi_fqdn(self) -> None:
        compose = self.read("compose.yaml")
        uptime_kuma = compose.split("  uptime-kuma:", 1)[1].split("networks:", 1)[0]
        env_example = self.read(".env.example")
        self.assertIn("extra_hosts:", uptime_kuma)
        self.assertIn("${RACK_PI_TAILSCALE_FQDN", uptime_kuma)
        self.assertIn("${RACK_PI_TAILSCALE_IP", uptime_kuma)
        self.assertIn("RACK_PI_TAILSCALE_FQDN=", env_example)
        self.assertIn("RACK_PI_TAILSCALE_IP=", env_example)

    def test_rack_homepage_matches_horizontal_system_layout(self) -> None:
        settings = self.read("rack-pi/config/homepage/settings.yaml")
        services = self.read("rack-pi/config/homepage/services.yaml")
        css = self.read("rack-pi/config/homepage/custom.css")
        rack_layout = settings.split("  Sistema rack:", 1)[1].split(
            "  Servizi rack:", 1
        )[0]
        self.assertIn("style: row", rack_layout)
        self.assertIn("columns: 5", rack_layout)
        self.assertIn("header: false", rack_layout)
        for card_id in (
            "rack-system-server",
            "rack-system-nas",
            "rack-system-network",
            "rack-system-backup",
            "rack-system-ups",
        ):
            self.assertIn(f"id: {card_id}", services)
            self.assertIn(f"#{card_id} .service-block", css)
        self.assertIn("flex-direction: column-reverse", css)
        self.assertIn("#information-widgets", css)

    def test_pihole_replication_does_not_copy_dhcp_or_upstreams(self) -> None:
        compose = self.read("rack-pi/compose.yaml")
        nebula = compose.split("  nebula-sync:", 1)[1].split(
            "  docker-socket-proxy:", 1
        )[0]
        self.assertIn('FULL_SYNC: "false"', nebula)
        self.assertNotIn("SYNC_CONFIG_DHCP: \"true\"", nebula)
        self.assertIn("SYNC_CONFIG_DNS_EXCLUDE: upstreams,listeningMode", nebula)

    def test_remote_ssh_key_is_forced_and_source_restricted(self) -> None:
        installer = self.read("scripts/install-remote-backup-client.sh")
        self.assertIn('from="%s",restrict,command="/usr/bin/sudo -n %s"', installer)
        self.assertIn("Match LocalPort 2222", installer)
        self.assertIn("AllowUsers pibackup", installer)
        self.assertIn("pibackup-shell", installer)
        self.assertRegex(installer, r"NOPASSWD: %s")

    def test_photo_copy_does_not_stop_immich(self) -> None:
        photos = self.read("scripts/backup-photos.sh")
        self.assertNotIn("stop immich", photos.lower())
        self.assertNotIn('stop "${service}"', photos)
        self.assertIn("--one-file-system", photos)
        self.assertIn("PHOTO_MEDIA_MARKER", photos)
        self.assertLess(photos.index("pg_dump"), photos.index("restic backup --tag"))

    def test_backup_schedule_and_retention_are_scoped(self) -> None:
        timer = self.read("rack-pi/systemd/rack-backup.timer")
        self.assertIn("OnCalendar=*-*-* 04:15:00", timer)
        self.assertIn("RandomizedDelaySec=1h", timer)
        maintenance = self.read("rack-pi/scripts/repository-maintenance.sh")
        self.assertIn("--tag \"${tag}\"", maintenance)
        self.assertIn("--keep-within", maintenance)
        self.assertIn("14d 2m 1y", maintenance)
        self.assertIn("7d 1m 6m", maintenance)

    def test_minipc_legacy_timers_stay_disabled_in_rack_mode(self) -> None:
        remote_env = self.read("config/backup/remote-state-backup.env.example")
        installer = self.read("scripts/install-systemd.sh")
        self.assertIn("BACKUP_TIMER_MANAGED_EXTERNALLY=true", remote_env)
        self.assertIn("systemctl disable --now backup.timer backup-recovery.timer", installer)
        self.assertIn("BACKUP_TIMER_MANAGED_EXTERNALLY", installer)

    def test_backup_disk_check_triggers_automount_via_child_path(self) -> None:
        disk_check = self.read("rack-pi/scripts/check-backup-disk.sh")
        marker_assignment = disk_check.index(
            "marker=${BACKUP_MOUNTPOINT}/.rack-pi-restic"
        )
        marker_stat = disk_check.index('stat -- "${marker}"')
        findmnt = disk_check.index("findmnt -rn --mountpoint")
        self.assertLess(marker_assignment, marker_stat)
        self.assertLess(marker_stat, findmnt)
        self.assertIn('awk \'$2 != "autofs" { print; exit }\'', disk_check)
        self.assertNotIn('timeout 30s mount "${BACKUP_MOUNTPOINT}"', disk_check)
        self.assertIn("systemd-escape --path --suffix=mount", disk_check)

    def test_eaton_ups_has_ordered_thresholds_and_recovery(self) -> None:
        ups_env = self.read("rack-pi/config/ups.env.example")
        orchestrator = self.read("rack-pi/scripts/ups-orchestrator.sh")
        setup = self.read("rack-pi/scripts/setup-ups.sh")
        bootstrap = self.read("rack-pi/scripts/bootstrap.sh")
        journald = self.read("rack-pi/config/journald/90-rack-pi.conf")
        power_client = self.read("scripts/install-ups-power-client.sh")
        self.assertIn("UPS_MINIPC_SHUTDOWN_PERCENT=40", ups_env)
        self.assertIn("UPS_RACK_SHUTDOWN_PERCENT=15", ups_env)
        self.assertIn("UPS_CRITICAL_CONFIRM_SECONDS=30", ups_env)
        self.assertIn('driver = usbhid-ups', setup)
        self.assertIn('vendorid = 0463', setup)
        self.assertIn('ignorelb', setup)
        self.assertIn('override.battery.charge.low = ${UPS_RACK_SHUTDOWN_PERCENT}', setup)
        self.assertIn('override.battery.runtime.low = -1', setup)
        self.assertIn('upsmon -c fsd', orchestrator)
        self.assertIn('UPS critical candidate', orchestrator)
        self.assertIn("Storage=persistent", journald)
        self.assertIn("90-rack-pi.conf", bootstrap)
        self.assertIn('wakeonlan -i', orchestrator)
        self.assertIn('from="%s",restrict,command=', power_client)
        self.assertIn("Match LocalPort 2223", power_client)
        self.assertIn("AllowUsers pipower", power_client)

    def test_homepage_exposes_ups_status_without_usb_access(self) -> None:
        compose = self.read("rack-pi/compose.yaml")
        homepage = self.read("rack-pi/config/homepage/services.yaml")
        monitoring = self.read("scripts/monitoring-api.py")
        homepage_service = compose.split("  homepage:", 1)[1].split(
            "  uptime-kuma:", 1
        )[0]
        self.assertIn("UPS_STATUS_FILE: /status/ups.json", compose)
        self.assertIn("url: http://monitoring-api:8080/ups", homepage)
        self.assertIn('"/ups": METRICS.ups', monitoring)
        self.assertNotIn("/dev/bus/usb", homepage_service)

    def test_systemd_installer_references_existing_units(self) -> None:
        installer = self.read("rack-pi/scripts/install-systemd.sh")
        names = set(re.findall(r"rack-[a-z-]+\.(?:service|timer)", installer))
        self.assertGreaterEqual(len(names), 10)
        for name in names:
            self.assertTrue((RACK / "systemd" / name).is_file(), name)


if __name__ == "__main__":
    unittest.main()

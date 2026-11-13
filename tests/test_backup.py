import pytest

from dso_volume_backup import BackupError, VolumeBackupManager, persistent_volume_manifest


class FakeOvh:
    """Simule l'API OVH : le volume reste attache `attached_polls` fois, la sauvegarde passe creating puis ok."""

    def __init__(self, attached_polls=0, backup_final="ok"):
        self.attached_polls = attached_polls
        self.backup_final = backup_final
        self.backup_polls = 0
        self.calls = []
        self.backups = [
            {"id": "old", "name": "dso.ns.db.20250101T000000Z", "status": "ok", "creationDate": "2025-01-01"},
            {"id": "bad", "name": "dso.ns.db.20250301T000000Z", "status": "error", "creationDate": "2025-03-01"},
            {"id": "new", "name": "dso.ns.db.20250201T000000Z", "status": "ok", "creationDate": "2025-02-01"},
            {"id": "other", "name": "dso.ns.app.20250401T000000Z", "status": "ok", "creationDate": "2025-04-01"},
        ]

    def request(self, method, path, body=None):
        self.calls.append((method, path, body))
        if path == "/volume/v1":
            if self.attached_polls > 0:
                self.attached_polls -= 1
                return {"id": "v1", "status": "in-use", "attachedTo": ["i"], "region": "GRA9", "size": 10}
            return {"id": "v1", "status": "available", "attachedTo": [], "region": "GRA9", "size": 10}
        if method == "POST" and path == "/region/GRA9/volumeBackup":
            return {"id": "b1", "status": "creating"}
        if path == "/region/GRA9/volumeBackup/b1":
            self.backup_polls += 1
            return {"id": "b1", "name": body_name(self), "status": "creating" if self.backup_polls < 2 else self.backup_final}
        if method == "GET" and path == "/region/GRA9/volumeBackup":
            return self.backups
        if method == "POST" and path.endswith("/volume"):
            return {"id": "v2", "status": "creating", "size": 10}
        if path == "/volume/v2":
            return {"id": "v2", "status": "available", "size": 10}
        raise AssertionError(f"appel inattendu {method} {path}")


def body_name(fake):
    return next(c[2]["name"] for c in fake.calls if c[0] == "POST")


def manager(fake):
    clock = iter(range(0, 10_000))
    return VolumeBackupManager(fake, sleep=lambda s: None, clock=lambda: next(clock), poll=1)


def test_backup_waits_for_detach_then_for_backup_ok():
    fake = FakeOvh(attached_polls=2)
    backup = manager(fake).backup_volume("v1", "dso.ns.db.")
    assert backup["status"] == "ok"
    posted = [c for c in fake.calls if c[0] == "POST"]
    assert posted[0][2]["volumeId"] == "v1"
    assert posted[0][2]["name"].startswith("dso.ns.db.")


def test_backup_refuses_when_volume_never_detaches():
    with pytest.raises(BackupError, match="detachement"):
        manager(FakeOvh(attached_polls=10_000)).backup_volume("v1", "dso.ns.db.", timeout=30)


def test_backup_error_status_fails():
    with pytest.raises(BackupError, match="erreur"):
        manager(FakeOvh(backup_final="error")).backup_volume("v1", "dso.ns.db.")


def test_restore_uses_latest_ok_backup_of_the_prefix_only():
    fake = FakeOvh()
    volume = manager(fake).restore_to_new_volume("GRA9", "dso.ns.db.", "restored")
    assert volume["id"] == "v2"
    post = next(c for c in fake.calls if c[0] == "POST")
    assert post[1] == "/region/GRA9/volumeBackup/new/volume"
    assert post[2] == {"name": "restored"}


def test_restore_without_ok_backup_fails():
    with pytest.raises(BackupError, match="Aucune sauvegarde ok"):
        manager(FakeOvh()).restore_to_new_volume("GRA9", "dso.ns.missing.", "restored")


def test_persistent_volume_manifest_binds_to_the_claim():
    pv = persistent_volume_manifest({"id": "v2", "size": 10}, "ns", "db", "sc")
    assert pv["spec"]["claimRef"] == {"namespace": "ns", "name": "db"}
    assert pv["spec"]["csi"]["volumeHandle"] == "v2"
    assert pv["spec"]["persistentVolumeReclaimPolicy"] == "Retain"

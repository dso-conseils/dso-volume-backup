from dso_volume_backup import BackupError
from dso_volume_backup.presync import restore_if_missing


class FakeManager:
    def __init__(self, has_backup=True):
        self.has_backup = has_backup
        self.restored = []

    def latest_ok_backup(self, region, prefix):
        if not self.has_backup:
            raise BackupError("aucune")
        return {"id": "b"}

    def restore_to_new_volume(self, region, prefix, name):
        self.restored.append((prefix, name))
        return {"id": "vol-1", "size": 10}


def run(manager, pvc=False, pv=False):
    applied = []
    status = restore_if_missing(
        manager, "ns", "db", "GRA9", "sc", lambda *_: pvc, lambda *_: pv, applied.append
    )
    return status, applied


def test_existing_pvc_is_never_touched():
    manager = FakeManager()
    assert run(manager, pvc=True) == ("exists", [])
    assert manager.restored == []


def test_already_restored_volume_is_not_restored_twice():
    manager = FakeManager()
    assert run(manager, pv=True) == ("already-restored", [])
    assert manager.restored == []


def test_first_install_without_backup_creates_nothing():
    assert run(FakeManager(has_backup=False)) == ("no-backup", [])


def test_missing_pvc_is_restored_with_a_bound_static_pv():
    manager = FakeManager()
    status, applied = run(manager)
    assert status == "restored"
    assert manager.restored == [("dso.ns.db.", "restored-ns-db")]
    assert applied[0]["spec"]["claimRef"] == {"namespace": "ns", "name": "db"}
    assert applied[0]["spec"]["csi"]["volumeHandle"] == "vol-1"

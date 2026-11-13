"""Sauvegarde et restauration de volumes Public Cloud via l'API Volume Backup."""
from __future__ import annotations

import time
from datetime import datetime, timezone
from typing import Callable, Dict, List, Optional

from .ovh import OvhClient

BACKUP_TIMEOUT = 3 * 3600
DETACH_TIMEOUT = 15 * 60


class BackupError(RuntimeError):
    pass


def backup_prefix(namespace: str, pvc: str) -> str:
    return f"dso.{namespace}.{pvc}."


class VolumeBackupManager:
    def __init__(
        self,
        client: OvhClient,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
        poll: float = 10.0,
    ):
        self.client = client
        self._sleep = sleep
        self._clock = clock
        self._poll = poll

    def _wait(self, what: str, timeout: float, done: Callable[[], bool]) -> None:
        deadline = self._clock() + timeout
        while not done():
            if self._clock() >= deadline:
                raise BackupError(f"Delai depasse en attendant : {what}")
            self._sleep(self._poll)

    def volume(self, volume_id: str) -> dict:
        return self.client.request("GET", f"/volume/{volume_id}")

    def wait_detached(self, volume_id: str, timeout: float = DETACH_TIMEOUT) -> dict:
        def detached() -> bool:
            vol = self.volume(volume_id)
            return vol.get("status") == "available" and not vol.get("attachedTo")

        self._wait(f"detachement du volume {volume_id}", timeout, detached)
        return self.volume(volume_id)

    def _backup(self, region: str, backup_id: str) -> dict:
        return self.client.request("GET", f"/region/{region}/volumeBackup/{backup_id}")

    def _wait_backup_ok(self, region: str, backup_id: str, timeout: float) -> dict:
        def ready() -> bool:
            status = self._backup(region, backup_id).get("status")
            if status == "error":
                raise BackupError(f"La sauvegarde {backup_id} est en erreur.")
            return status == "ok"

        self._wait(f"sauvegarde {backup_id}", timeout, ready)
        return self._backup(region, backup_id)

    def backup_volume(self, volume_id: str, name_prefix: str, timeout: float = BACKUP_TIMEOUT) -> dict:
        """Sauvegarde un volume detache et attend que la sauvegarde soit au statut ok."""
        vol = self.wait_detached(volume_id)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        created = self.client.request(
            "POST",
            f"/region/{vol['region']}/volumeBackup",
            {"volumeId": volume_id, "name": f"{name_prefix}{stamp}"},
        )
        return self._wait_backup_ok(vol["region"], created["id"], timeout)

    def list_backups(self, region: str, name_prefix: str) -> List[dict]:
        backups = self.client.request("GET", f"/region/{region}/volumeBackup")
        return sorted(
            (b for b in backups if str(b.get("name", "")).startswith(name_prefix)),
            key=lambda b: b.get("creationDate", ""),
        )

    def latest_ok_backup(self, region: str, name_prefix: str) -> dict:
        ok = [b for b in self.list_backups(region, name_prefix) if b.get("status") == "ok"]
        if not ok:
            raise BackupError(f"Aucune sauvegarde ok pour le prefixe '{name_prefix}'.")
        return ok[-1]

    def restore_to_new_volume(
        self, region: str, name_prefix: str, volume_name: str, timeout: float = BACKUP_TIMEOUT
    ) -> dict:
        """Cree un nouveau volume depuis la derniere sauvegarde ok ; ne touche jamais au volume source."""
        backup = self.latest_ok_backup(region, name_prefix)
        created = self.client.request(
            "POST", f"/region/{region}/volumeBackup/{backup['id']}/volume", {"name": volume_name}
        )
        volume_id = created["id"]
        self._wait(
            f"volume restaure {volume_id}",
            timeout,
            lambda: self.volume(volume_id).get("status") == "available",
        )
        return self.volume(volume_id)


def persistent_volume_manifest(
    volume: Dict, namespace: str, pvc: str, storage_class: str, driver: str = "cinder.csi.openstack.org"
) -> Dict:
    """PV statique Retain reserve a un PVC precis, pour rattacher un volume restaure."""
    return {
        "apiVersion": "v1",
        "kind": "PersistentVolume",
        "metadata": {"name": f"{namespace}-{pvc}-restored"},
        "spec": {
            "capacity": {"storage": f"{volume['size']}Gi"},
            "accessModes": ["ReadWriteOnce"],
            "persistentVolumeReclaimPolicy": "Retain",
            "storageClassName": storage_class,
            "claimRef": {"namespace": namespace, "name": pvc},
            "csi": {"driver": driver, "volumeHandle": volume["id"], "fsType": "ext4"},
        },
    }

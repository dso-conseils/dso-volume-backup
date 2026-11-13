"""Restauration idempotente avant le premier deploiement d'une application."""
from __future__ import annotations

from typing import Callable, Dict

from .backup import BackupError, VolumeBackupManager, backup_prefix, persistent_volume_manifest


def restore_if_missing(
    manager: VolumeBackupManager,
    namespace: str,
    pvc: str,
    region: str,
    storage_class: str,
    pvc_exists: Callable[[str, str], bool],
    pv_exists: Callable[[str, str], bool],
    apply_pv: Callable[[Dict], None],
) -> str:
    """Restaure le PVC depuis sa derniere sauvegarde `ok` seulement s'il n'existe pas encore.

    Retourne `exists`, `already-restored`, `no-backup` ou `restored`. Sans sauvegarde,
    le PVC sera simplement cree vide (premiere installation).
    """
    if pvc_exists(namespace, pvc):
        return "exists"
    if pv_exists(namespace, pvc):
        return "already-restored"
    prefix = backup_prefix(namespace, pvc)
    try:
        manager.latest_ok_backup(region, prefix)
    except BackupError:
        return "no-backup"
    volume = manager.restore_to_new_volume(region, prefix, f"restored-{namespace}-{pvc}")
    apply_pv(persistent_volume_manifest(volume, namespace, pvc, storage_class))
    return "restored"

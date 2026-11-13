"""dso-volume-backup : sauvegarde/restauration de volumes OVH Public Cloud."""
from .backup import BackupError, VolumeBackupManager, backup_prefix, persistent_volume_manifest
from .ovh import OvhClient, OvhError

__all__ = [
    "BackupError",
    "OvhClient",
    "OvhError",
    "VolumeBackupManager",
    "backup_prefix",
    "persistent_volume_manifest",
]
__version__ = "0.1.0"

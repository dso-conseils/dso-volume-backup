from __future__ import annotations

import argparse
import os
import sys
from typing import List, Optional

import yaml

from .backup import (
    BackupError,
    VolumeBackupManager,
    backup_prefix,
    persistent_volume_manifest,
)
from .ovh import DEFAULT_CREDENTIALS_PATH, OvhClient, credentials_from_okms


def _manager(args: argparse.Namespace) -> VolumeBackupManager:
    project = args.project_id or os.environ.get("OVH_PROJECT_ID")
    if not project:
        raise SystemExit("--project-id ou OVH_PROJECT_ID est requis.")
    path = args.credentials_path
    return VolumeBackupManager(OvhClient(project, lambda: credentials_from_okms(path)))


def _pre_delete(args: argparse.Namespace) -> int:
    from . import kube

    manager = _manager(args)
    targets = kube.backup_targets(args.namespace)
    if not targets:
        print("Aucun PVC marque dso.fr/backup=true : rien a sauvegarder.")
        return 0
    kube.quiesce(args.namespace)
    for pvc, volume_id in targets:
        backup = manager.backup_volume(volume_id, backup_prefix(args.namespace, pvc))
        print(f"OK {args.namespace}/{pvc} volume={volume_id} sauvegarde={backup['id']} ({backup['name']})")
    return 0


def _pre_sync(args: argparse.Namespace) -> int:
    from . import kube
    from .presync import restore_if_missing

    manager = _manager(args)
    for pvc in args.pvc:
        status = restore_if_missing(
            manager, args.namespace, pvc, args.region, args.storage_class,
            kube.pvc_exists, kube.pv_exists, kube.apply_persistent_volume,
        )
        print(f"{args.namespace}/{pvc}: {status}")
    return 0


def _backup(args: argparse.Namespace) -> int:
    backup = _manager(args).backup_volume(args.volume_id, backup_prefix(args.namespace, args.pvc))
    print(f"OK sauvegarde={backup['id']} ({backup['name']})")
    return 0


def _restore(args: argparse.Namespace) -> int:
    manager = _manager(args)
    name = args.volume_name or f"restored-{args.namespace}-{args.pvc}"
    volume = manager.restore_to_new_volume(args.region, backup_prefix(args.namespace, args.pvc), name)
    manifest = persistent_volume_manifest(volume, args.namespace, args.pvc, args.storage_class)
    sys.stdout.write(yaml.safe_dump(manifest, sort_keys=False))
    return 0


def _list(args: argparse.Namespace) -> int:
    prefix = backup_prefix(args.namespace, args.pvc) if args.pvc else f"dso.{args.namespace}."
    for b in _manager(args).list_backups(args.region, prefix):
        print(f"{b['id']} {b['status']} {b['creationDate']} {b['name']}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="dso-volume-backup")
    parser.add_argument("--project-id")
    parser.add_argument("--credentials-path", default=DEFAULT_CREDENTIALS_PATH)
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("pre-delete", help="arrete l'appli puis sauvegarde ses PVC marques")
    p.add_argument("--namespace", required=True)
    p.set_defaults(func=_pre_delete)

    p = sub.add_parser(
        "pre-sync", help="restaure les PVC absents depuis leur derniere sauvegarde (hook Argo CD PreSync)"
    )
    p.add_argument("--namespace", required=True)
    p.add_argument("--pvc", action="append", required=True)
    p.add_argument("--region", required=True)
    p.add_argument("--storage-class", required=True)
    p.set_defaults(func=_pre_sync)

    p = sub.add_parser("backup", help="sauvegarde un volume detache")
    p.add_argument("--volume-id", required=True)
    p.add_argument("--namespace", required=True)
    p.add_argument("--pvc", required=True)
    p.set_defaults(func=_backup)

    p = sub.add_parser("restore", help="cree un nouveau volume et affiche le PV statique")
    p.add_argument("--namespace", required=True)
    p.add_argument("--pvc", required=True)
    p.add_argument("--region", required=True)
    p.add_argument("--storage-class", required=True)
    p.add_argument("--volume-name")
    p.set_defaults(func=_restore)

    p = sub.add_parser("list", help="liste les sauvegardes")
    p.add_argument("--namespace", required=True)
    p.add_argument("--pvc")
    p.add_argument("--region", required=True)
    p.set_defaults(func=_list)
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except BackupError as error:
        print(f"ERREUR: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

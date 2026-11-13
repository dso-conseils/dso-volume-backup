"""Quiescence des charges de travail et resolution PVC -> volume OVH (extra 'kube')."""
from __future__ import annotations

import time
from typing import Callable, List, Tuple

QUIESCE_LABEL = "dso.fr/backup-quiesce"
PVC_LABEL = "dso.fr/backup"


def _clients():
    from kubernetes import client, config

    try:
        config.load_incluster_config()
    except config.ConfigException:
        config.load_kube_config()
    return client.CoreV1Api(), client.AppsV1Api()


def backup_targets(namespace: str) -> List[Tuple[str, str]]:
    """Retourne (nom du PVC, id du volume OVH) pour les PVC marques `dso.fr/backup=true`."""
    core, _ = _clients()
    targets = []
    pvcs = core.list_namespaced_persistent_volume_claim(namespace, label_selector=f"{PVC_LABEL}=true")
    for pvc in pvcs.items:
        if not pvc.spec.volume_name:
            raise RuntimeError(f"Le PVC {pvc.metadata.name} n'est lie a aucun volume.")
        pv = core.read_persistent_volume(pvc.spec.volume_name)
        if not pv.spec.csi or not pv.spec.csi.volume_handle:
            raise RuntimeError(f"Le PV {pv.metadata.name} n'est pas un volume CSI.")
        targets.append((pvc.metadata.name, pv.spec.csi.volume_handle))
    return targets


def pvc_exists(namespace: str, name: str) -> bool:
    from kubernetes.client.rest import ApiException

    core, _ = _clients()
    try:
        core.read_namespaced_persistent_volume_claim(name, namespace)
    except ApiException as error:
        if error.status == 404:
            return False
        raise
    return True


def pv_exists(namespace: str, pvc: str) -> bool:
    """Vrai si un PV est deja reserve a ce PVC (restauration deja effectuee)."""
    core, _ = _clients()
    for pv in core.list_persistent_volume().items:
        claim = pv.spec.claim_ref
        if claim and claim.namespace == namespace and claim.name == pvc:
            return True
    return False


def apply_persistent_volume(manifest: dict) -> None:
    core, _ = _clients()
    core.create_persistent_volume(manifest)


def quiesce(namespace: str, timeout: float = 600, sleep: Callable[[float], None] = time.sleep) -> None:
    """Met a zero les Deployments/StatefulSets `dso.fr/backup-quiesce=true` et attend l'arret des pods."""
    core, apps = _clients()
    selector = f"{QUIESCE_LABEL}=true"
    body = {"spec": {"replicas": 0}}
    for dep in apps.list_namespaced_deployment(namespace, label_selector=selector).items:
        apps.patch_namespaced_deployment_scale(dep.metadata.name, namespace, body)
    for sts in apps.list_namespaced_stateful_set(namespace, label_selector=selector).items:
        apps.patch_namespaced_stateful_set_scale(sts.metadata.name, namespace, body)
    deadline = time.monotonic() + timeout
    while core.list_namespaced_pod(namespace, label_selector=selector).items:
        if time.monotonic() >= deadline:
            raise RuntimeError("Les pods de l'application ne se sont pas arretes a temps.")
        sleep(5)

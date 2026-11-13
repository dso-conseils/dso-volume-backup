# dso-volume-backup

Sauvegarde et restauration de volumes OVHcloud Public Cloud (API Volume Backup)
pour les applications Kubernetes du cluster MKS. Les identifiants OVH sont lus
dans OKMS via [dso-secrets](https://github.com/dso-conseils/dso-secrets)
(`infra-ovh/main/ovh/ops` par défaut ; ce rôle sait sauvegarder et restaurer
mais pas supprimer de volume).

## Contrat applicatif

L'application reste propriétaire de sa sauvegarde ; `infra_ovh` ne fait que la
déclencher avant de détruire l'infrastructure.

| Objet | Marque | Rôle |
|---|---|---|
| PVC à sauvegarder | label `dso.fr/backup=true` | volumes sauvegardés |
| Deployments/StatefulSets (et leurs pods) | label `dso.fr/backup-quiesce=true` | mis à 0 avant la sauvegarde |
| CronJob suspendu (`suspend: true`) | label `dso.fr/backup-job=true` | exécute `dso-volume-backup pre-delete` |

`scripts/backup_app_volumes.sh` d'`infra_ovh` crée un Job depuis chaque CronJob
marqué et attend sa fin ; un échec bloque `destroy` et `delete-cluster`.
Voir `vcfa_mock_server/deploy/k8s/backup.yaml` pour un exemple complet
(ServiceAccount, RBAC, CronJob).

## Commandes

```bash
dso-volume-backup --project-id P pre-delete --namespace NS
dso-volume-backup --project-id P backup --volume-id V --namespace NS --pvc PVC
dso-volume-backup --project-id P list --namespace NS --region GRA9
# Hook Argo CD PreSync : restaure seulement les PVC absents (idempotent)
dso-volume-backup --project-id P pre-sync --namespace NS --pvc PVC \
    --region GRA9 --storage-class SC
dso-volume-backup --project-id P restore --namespace NS --pvc PVC \
    --region GRA9 --storage-class SC > pv.yaml
```

- Les sauvegardes sont nommées `dso.<namespace>.<pvc>.<horodatage>` : elles se
  retrouvent même si le volume d'origine a disparu.
- Le volume doit être détaché ; `pre-delete` arrête d'abord l'application.
- `restore` crée un **nouveau** volume depuis la dernière sauvegarde `ok` et
  affiche un PV statique `Retain` réservé au PVC. L'appliquer **avant** de créer
  le PVC. Le volume source n'est jamais modifié.
- `OVH_PROJECT_ID` peut remplacer `--project-id`.

## Limites

- Les sauvegardes ne sont pas purgées automatiquement.
- L'image conteneur nécessite l'extra `kube` (client Kubernetes).
- Vérifié sur l'API OVH réelle : sauvegarde d'un volume de 10 Go en
  environ 95 s, restauration vers un nouveau volume `available`.

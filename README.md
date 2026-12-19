# dso-volume-backup

Sauvegarde et restauration des volumes **Cinder d'OVHcloud Public Cloud**
(API Volume Backup) pour les applications Kubernetes. Le code lit le
`volumeHandle` CSI des PV (`cinder.csi.openstack.org`) : l'outil s'applique
donc aux PV Cinder d'un projet OVHcloud Public Cloud.

## À quoi il sert

- `pre-delete` : à lancer **avant** la suppression d'un namespace ou d'une
  application (par un opérateur ou un pipeline CI) — il arrête l'application
  et sauvegarde ses volumes marqués. Il ne supprime rien lui-même.
- `restore` : recrée un nouveau volume depuis la dernière sauvegarde et
  génère le PV statique à appliquer avant le PVC.
- `backup` / `list` : sauvegarder un volume à la main, lister les sauvegardes.

## Prérequis

- Id du projet OVHcloud Public Cloud : `--project-id` ou `OVH_PROJECT_ID`.
- Credentials `client_id` / `client_secret` fournis par
  [dso-secrets](https://github.com/dso-conseils/dso-secrets), au chemin
  `--credentials-path`.
- Le rôle de service OVH utilisé doit avoir **au minimum**, sur ce projet :

| Appel fait par le code | Permission requise |
|---|---|
| `GET /cloud/project/{id}/volume/{id}` | lecture des volumes |
| `POST /region/{region}/volumeBackup` | création de sauvegarde |
| `GET /region/{region}/volumeBackup[/{id}]` | lecture des sauvegardes |
| `POST /region/{region}/volumeBackup/{id}/volume` | création d'un volume depuis une sauvegarde |

Aucune permission de suppression (volume ou sauvegarde) n'est nécessaire :
le code n'appelle jamais de `DELETE`.

## Labels posés par l'application

| Objet | Label | Rôle |
|---|---|---|
| PVC à sauvegarder | `dso.fr/backup=true` | volumes sauvegardés par `pre-delete` |
| Deployments/StatefulSets (et leurs pods) | `dso.fr/backup-quiesce=true` | mis à 0 pendant la sauvegarde |

## Comment lancer

En local : `pip install ".[kube]"` + kubeconfig. Dans le cluster : via l'image
Docker, dans un Job.

## Installation dans le cluster (chart Helm)

Le chart `helm/dso-volume-backup` génère automatiquement, dans le namespace de
l'application, tout ce dont le package a besoin : ServiceAccount, RBAC
(namespace + lecture des PV au niveau cluster) et le CronJob gabarit :

```bash
helm install backup helm/dso-volume-backup -n NS --set projectId=P
# migration d'une appli existante : conserver les noms actuels
helm install backup helm/dso-volume-backup -n NS --set projectId=P \
  --set fullnameOverride=backup --set cronjob.name=backup --set serviceAccount.name=backup
```

## Mode standard : CronJob suspendu + Job créé à la demande

Le CronJob déployé par le chart est un **gabarit** : `suspend: true`, planning
fictif (`0 0 1 1 *`), jamais exécuté automatiquement. Il porte le label
`dso.fr/backup-job=true`. La sauvegarde se lance à la demande en créant un
Job depuis ce CronJob :

```bash
kubectl create job --from=cronjob/backup -n NS sauvegarde-$(date +%Y%m%d%H%M%S)
kubectl wait --for=condition=complete -n NS job/sauvegarde-...
```

## Intégration dans un flow

Le package ne prescrit aucun orchestrateur : la commande s'exécute là où on la
lance. Deux modes :

- **À la main** : les commandes ci-dessus (kubectl), ou la CLI en local avec
  un kubeconfig.
- **Depuis une CI/CD** : une étape du pipeline exécute la même paire de
  commandes (`kubectl create job --from=cronjob/backup ...` puis
  `kubectl wait --for=condition=complete ...`). Si le Job échoue, l'étape
  échoue : la sauvegarde bloque alors la suite du pipeline (par exemple la
  destruction de l'infrastructure).

## pre-delete : déroulement

1. Liste les PVC du namespace labelisés `dso.fr/backup=true` et lit le
   `volumeHandle` CSI de leur PV.
2. Met à 0 les Deployments/StatefulSets labelisés `dso.fr/backup-quiesce=true`
   et attend l'arrêt complet de leurs pods (timeout 600 s).
3. Pour chaque PVC : attend que le volume soit détaché (timeout 15 min), puis
   crée la sauvegarde nommée `dso.<namespace>.<pvc>.<horodatage UTC>`.

## Commandes

```bash
dso-volume-backup --project-id P pre-delete --namespace NS
dso-volume-backup --project-id P backup --volume-id V --namespace NS --pvc PVC
dso-volume-backup --project-id P list --namespace NS --region GRA9
dso-volume-backup --project-id P restore --namespace NS --pvc PVC \
    --region GRA9 --storage-class SC > pv.yaml
```

- Les sauvegardes sont nommées `dso.<namespace>.<pvc>.<horodatage>` : elles se
  retrouvent même si le volume d'origine a disparu.
- `restore` crée un **nouveau** volume depuis la dernière sauvegarde `ok` et
  affiche un PV statique `Retain` réservé au PVC. L'appliquer **avant** de
  créer le PVC. Le volume source n'est jamais modifié.

## Limites

- Les sauvegardes ne sont pas purgées automatiquement.
- L'image conteneur nécessite l'extra `kube` (client Kubernetes).
- Vérifié sur l'API OVH réelle : sauvegarde d'un volume de 10 Go en
  environ 95 s, restauration vers un nouveau volume `available`.

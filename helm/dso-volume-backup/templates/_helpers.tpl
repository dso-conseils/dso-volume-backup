{{- define "dso-volume-backup.fullname" -}}
{{- if .Values.fullnameOverride -}}
{{- .Values.fullnameOverride | trunc 63 | trimSuffix "-" -}}
{{- else -}}
{{- printf "%s-%s" .Release.Name .Values.nameOverride | default .Chart.Name | trunc 63 | trimSuffix "-" -}}
{{- end -}}
{{- end -}}

{{- define "dso-volume-backup.serviceAccountName" -}}
{{- .Values.serviceAccount.name | default (include "dso-volume-backup.fullname" .) -}}
{{- end -}}

{{- define "dso-volume-backup.cronjobName" -}}
{{- .Values.cronjob.name | default (include "dso-volume-backup.fullname" .) -}}
{{- end -}}

{{- define "dso-volume-backup.labels" -}}
app.kubernetes.io/name: {{ .Chart.Name }}
app.kubernetes.io/instance: {{ .Release.Name }}
{{- with .Values.labels }}
{{- toYaml . | nindent 2 }}
{{- end }}
{{- end -}}

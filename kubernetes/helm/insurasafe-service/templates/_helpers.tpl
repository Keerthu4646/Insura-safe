{{- define "svc.name" -}}{{ .Values.name | trunc 50 | trimSuffix "-" }}{{- end -}}
{{- define "svc.labels" -}}
app.kubernetes.io/name: {{ include "svc.name" . }}
app.kubernetes.io/part-of: insurasafe
app.kubernetes.io/managed-by: {{ .Release.Service }}
app.kubernetes.io/version: {{ .Values.image.tag | quote }}
{{- end -}}
{{- define "svc.selector" -}}
app.kubernetes.io/name: {{ include "svc.name" . }}
{{- end -}}
{{- define "svc.env" -}}
- name: APP_NAME
  value: {{ include "svc.name" . | quote }}
- name: PORT
  value: {{ .Values.port | quote }}
{{- range $k, $v := .Values.env }}
- name: {{ $k }}
  value: {{ $v | quote }}
{{- end }}
{{- if .Values.keyVault.enabled }}
{{- range .Values.keyVault.secrets }}
- name: {{ .env }}
  valueFrom:
    secretKeyRef:
      name: {{ include "svc.name" $ }}-kv
      key: {{ .key }}
{{- end }}
{{- end }}
{{- end -}}

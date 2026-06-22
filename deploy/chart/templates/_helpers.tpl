{{- define "us.name" -}}
{{- .Values.projectName -}}
{{- end -}}

{{- define "us.serviceAccountName" -}}
{{- printf "%s-app" .Values.projectName -}}
{{- end -}}

{{- define "us.appImage" -}}
{{- printf "%s:%s" .Values.image.appRepository .Values.image.tag -}}
{{- end -}}

{{- define "us.frontendImage" -}}
{{- printf "%s:%s" .Values.image.frontendRepository .Values.image.tag -}}
{{- end -}}

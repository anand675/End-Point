from django.contrib import admin

from .models import CredentialAccessLog, WebsiteCredential


@admin.register(WebsiteCredential)
class WebsiteCredentialAdmin(admin.ModelAdmin):
    list_display = ('application_name', 'username', 'hosting_provider', 'updated_at')
    exclude = ('password_encrypted',)


admin.site.register(CredentialAccessLog)

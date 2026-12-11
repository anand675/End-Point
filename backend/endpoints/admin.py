from django.contrib import admin

from .models import DailyChecklistRecord, MonitoringHistory, MonitoringSettings, Server, Website


@admin.register(Website)
class WebsiteAdmin(admin.ModelAdmin):
    list_display = ('serial_number', 'application_name', 'environment', 'current_status', 'last_checked_at')
    list_filter = ('environment', 'current_status', 'monitoring_enabled')
    search_fields = ('application_name', 'endpoint_url', 'server_name')
    exclude = ('admin_password_encrypted',)


@admin.register(Server)
class ServerAdmin(admin.ModelAdmin):
    list_display = ('name', 'host', 'port', 'username', 'auth_type', 'last_test_ok')
    exclude = ('password_encrypted', 'pem_key_encrypted')


admin.site.register(MonitoringHistory)
admin.site.register(DailyChecklistRecord)
admin.site.register(MonitoringSettings)

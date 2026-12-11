from rest_framework import serializers

from .access import visible_servers
from .services.ppk import normalize_private_key
from .models import (
    DailyChecklistRecord,
    Notification,
    Server,
    MonitoringHistory,
    MonitoringSettings,
    Website,
)


class ServerSerializer(serializers.ModelSerializer):
    """Server payload. Password and key are write-only and never returned."""

    password = serializers.CharField(write_only=True, required=False, allow_blank=True, trim_whitespace=False)
    pem_key = serializers.CharField(write_only=True, required=False, allow_blank=True, trim_whitespace=False, max_length=20000)
    has_password = serializers.BooleanField(read_only=True)
    has_pem_key = serializers.BooleanField(read_only=True)
    website_count = serializers.IntegerField(read_only=True, default=0)
    can_edit = serializers.SerializerMethodField()

    class Meta:
        model = Server
        fields = [
            'id', 'name', 'host', 'port', 'username', 'auth_type', 'password', 'pem_key', 'pem_filename',
            'has_password', 'has_pem_key', 'description', 'last_tested_at', 'last_test_ok',
            'last_test_message', 'website_count', 'can_edit', 'created_at',
        ]
        read_only_fields = ['id', 'last_tested_at', 'last_test_ok', 'last_test_message', 'created_at']

    def get_can_edit(self, obj) -> bool:
        user = getattr(self.context.get('request'), 'user', None)
        return bool(user and user.is_authenticated and user.can_manage_servers
                    and (user.has_full_access or obj.created_by_id == user.id))

    def validate_host(self, value):
        value = value.strip()
        if not value or any(c in value for c in ' /@\t') or '://' in value:
            raise serializers.ValidationError('Enter only an IP address or hostname (no spaces, ssh:// or user@).')
        return value

    def validate_port(self, value):
        if not 1 <= value <= 65535:
            raise serializers.ValidationError('Port must be between 1 and 65535.')
        return value

    def validate_pem_key(self, value):
        try:
            return normalize_private_key(value)
        except ValueError as exc:
            raise serializers.ValidationError(str(exc))

    def validate(self, attrs):
        auth = attrs.get('auth_type') or (self.instance.auth_type if self.instance else Server.AuthType.PASSWORD)
        if auth == Server.AuthType.PASSWORD:
            has = attrs.get('password') or (self.instance and self.instance.has_password)
            if not has:
                raise serializers.ValidationError({'password': 'Password is required.'})
        else:
            has = attrs.get('pem_key') or (self.instance and self.instance.has_pem_key)
            if not has:
                raise serializers.ValidationError({'pem_key': 'Upload the .pem key file.'})
        return attrs

    def _apply_secrets(self, instance, data):
        password = data.pop('password', '')
        pem = data.pop('pem_key', '')
        fname = data.pop('pem_filename', '')
        return password, pem, fname

    def create(self, validated_data):
        password, pem, fname = self._apply_secrets(None, validated_data)
        inst = Server(**validated_data)
        if inst.auth_type == Server.AuthType.PASSWORD:
            inst.set_password(password)
        else:
            inst.set_pem_key(pem, fname)
        inst.save()
        return inst

    def update(self, instance, validated_data):
        password, pem, fname = self._apply_secrets(instance, validated_data)
        for attr, val in validated_data.items():
            setattr(instance, attr, val)
        # Switching method clears the unused secret so it is not left behind.
        if instance.auth_type == Server.AuthType.PASSWORD:
            if password:
                instance.set_password(password)
            instance.set_pem_key('')
        else:
            if pem:
                instance.set_pem_key(pem, fname)
            instance.set_password('')
        instance.save()
        return instance


class WebsiteSerializer(serializers.ModelSerializer):
    """Website payload. The admin password is write-only and never returned."""

    admin_password = serializers.CharField(write_only=True, required=False, allow_blank=True)
    has_admin_password = serializers.BooleanField(read_only=True)
    pem_key = serializers.CharField(write_only=True, required=False, allow_blank=True, trim_whitespace=False, max_length=20000)
    remove_pem_key = serializers.BooleanField(write_only=True, required=False, default=False)
    has_pem_key = serializers.BooleanField(read_only=True)
    status_display = serializers.CharField(source='get_current_status_display', read_only=True)
    environment_display = serializers.CharField(source='get_environment_display', read_only=True)
    ssl_days_remaining = serializers.SerializerMethodField()
    server_label = serializers.CharField(source='server.name', read_only=True, default='')
    created_by_username = serializers.CharField(source='created_by.username', read_only=True, default='')

    class Meta:
        model = Website
        fields = [
            'id', 'serial_number', 'application_name', 'server', 'server_label', 'created_by', 'created_by_username', 'website_url', 'endpoint_url',
            'health_check_url', 'environment', 'environment_display', 'application_type',
            'server_name', 'server_ip', 'application_port', 'admin_url', 'admin_username',
            'admin_password', 'has_admin_password', 'pem_key', 'remove_pem_key', 'has_pem_key', 'pem_filename', 'current_status', 'status_display',
            'notes', 'monitoring_enabled', 'check_interval_minutes', 'last_checked_at',
            'last_response_code', 'last_response_time_ms', 'last_error_message',
            'ssl_expiry_date', 'ssl_days_remaining', 'created_at', 'updated_at',
        ]
        extra_kwargs = {'endpoint_url': {'required': False, 'allow_blank': True}}
        read_only_fields = [
            'id', 'serial_number', 'last_checked_at', 'last_response_code',
            'last_response_time_ms', 'last_error_message', 'ssl_expiry_date',
            'created_at', 'updated_at',
        ]

    def get_ssl_days_remaining(self, obj):
        if not obj.ssl_expiry_date:
            return None
        from django.utils import timezone
        return (obj.ssl_expiry_date - timezone.localdate()).days

    def validate(self, attrs):
        request = self.context.get('request')
        user = getattr(request, 'user', None)
        if user is not None and user.is_authenticated and not user.has_full_access:
            attrs.pop('created_by', None)  # only admins may hand an application to another owner
            chosen = attrs['server'] if 'server' in attrs else (self.instance.server if self.instance else None)
            if not chosen or not visible_servers(user).filter(pk=chosen.pk).exists():
                raise serializers.ValidationError({'server': 'Choose one of the servers you have been given access to.'})
        server = attrs.get('server')
        if server:
            attrs['server_name'] = server.name  # keeps reports readable
            attrs['server_ip'] = None
        elif 'server' in attrs:
            attrs['server_name'] = ''
        # Endpoint defaults to the website URL when not given.
        if not attrs.get('endpoint_url'):
            url = attrs.get('website_url') or (self.instance.website_url if self.instance else '')
            if not self.instance or 'endpoint_url' in attrs:
                attrs['endpoint_url'] = url
        return attrs

    def validate_pem_key(self, value):
        try:
            return normalize_private_key(value)
        except ValueError as exc:
            raise serializers.ValidationError(str(exc))

    def validate_check_interval_minutes(self, value):
        if value is not None and value < 1:
            raise serializers.ValidationError('Interval must be at least 1 minute.')
        return value

    def create(self, validated_data):
        password = validated_data.pop('admin_password', '')
        pem = validated_data.pop('pem_key', '')
        validated_data.pop('remove_pem_key', None)
        fname = validated_data.pop('pem_filename', '')
        instance = Website(**validated_data)
        if password:
            instance.set_admin_password(password)
        if pem:
            instance.set_pem_key(pem, fname)
        instance.save()
        return instance

    def update(self, instance, validated_data):
        password = validated_data.pop('admin_password', None)
        pem = validated_data.pop('pem_key', '')
        remove = validated_data.pop('remove_pem_key', False)
        fname = validated_data.pop('pem_filename', '')
        for attr, val in validated_data.items():
            setattr(instance, attr, val)
        if password:
            instance.set_admin_password(password)
        if remove:
            instance.set_pem_key('')
        elif pem:
            instance.set_pem_key(pem, fname)
        instance.save()
        return instance


class StatusUpdateSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=Website.Status.choices)
    notes = serializers.CharField(required=False, allow_blank=True, default='')


class MonitoringHistorySerializer(serializers.ModelSerializer):
    application_name = serializers.CharField(source='website.application_name', read_only=True)
    status_display = serializers.CharField(source='get_status_display', read_only=True)
    source_display = serializers.CharField(source='get_check_source_display', read_only=True)
    checked_by_username = serializers.CharField(source='checked_by.username', read_only=True, default='Auto Monitor')

    class Meta:
        model = MonitoringHistory
        fields = [
            'id', 'website', 'application_name', 'checked_at', 'status', 'status_display',
            'http_status_code', 'response_time_ms', 'is_available', 'error_message', 'notes',
            'checked_by', 'checked_by_username', 'check_source', 'source_display',
        ]
        read_only_fields = fields


class DailyChecklistRecordSerializer(serializers.ModelSerializer):
    application_name = serializers.CharField(source='website.application_name', read_only=True)
    serial_number = serializers.IntegerField(source='website.serial_number', read_only=True)
    status_display = serializers.CharField(source='get_status_display', read_only=True)
    checked_by_username = serializers.CharField(source='checked_by.username', read_only=True, default='Auto Monitor')

    class Meta:
        model = DailyChecklistRecord
        fields = [
            'id', 'website', 'application_name', 'serial_number', 'check_date', 'status',
            'status_display', 'http_status_code', 'response_time_ms', 'notes',
            'checked_by', 'checked_by_username', 'checked_at',
        ]
        read_only_fields = ['id', 'checked_by', 'checked_at']


class MonitoringSettingsSerializer(serializers.ModelSerializer):
    class Meta:
        model = MonitoringSettings
        fields = [
            'auto_monitoring_enabled', 'default_interval_minutes',
            'request_timeout_seconds', 'ssl_warning_days', 'updated_at',
        ]
        read_only_fields = ['updated_at']

    def validate_default_interval_minutes(self, v):
        if v < 1:
            raise serializers.ValidationError('Must be at least 1 minute.')
        return v

    def validate_request_timeout_seconds(self, v):
        if not 1 <= v <= 120:
            raise serializers.ValidationError('Must be between 1 and 120 seconds.')
        return v


class NotificationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Notification
        fields = ['id', 'website', 'kind', 'title', 'message', 'is_read', 'created_at']
        read_only_fields = fields

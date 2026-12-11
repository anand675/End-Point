from django.conf import settings
from django.db import models
from django.db.models import Max
from django.utils import timezone
from vault.crypto import encrypt_secret, decrypt_secret


class Server(models.Model):
    """A server (SSH host) that applications run on. Credentials are entered once here."""

    class AuthType(models.TextChoices):
        PASSWORD = 'PASSWORD', 'Password'
        PEM = 'PEM', 'PEM key file'

    name = models.CharField(max_length=200, unique=True)
    host = models.CharField(max_length=255, help_text='IP address or hostname')
    port = models.PositiveIntegerField(default=22)
    username = models.CharField(max_length=100)
    auth_type = models.CharField(max_length=10, choices=AuthType.choices, default=AuthType.PASSWORD)
    password_encrypted = models.TextField(blank=True, default='')
    pem_key_encrypted = models.TextField(blank=True, default='')
    pem_filename = models.CharField(max_length=200, blank=True, default='')
    description = models.CharField(max_length=300, blank=True, default='')

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='created_servers',
    )
    allowed_users = models.ManyToManyField(
        settings.AUTH_USER_MODEL, blank=True, related_name='allowed_servers',
        help_text='Non-admin users who can see this server and its websites (admins always can).',
    )

    last_tested_at = models.DateTimeField(null=True, blank=True)
    last_test_ok = models.BooleanField(null=True, blank=True)
    last_test_message = models.CharField(max_length=500, blank=True, default='')

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['name']

    def set_password(self, plaintext: str):
        self.password_encrypted = encrypt_secret(plaintext) if plaintext else ''

    def get_password(self) -> str:
        return decrypt_secret(self.password_encrypted) if self.password_encrypted else ''

    def set_pem_key(self, text: str, filename: str = ''):
        self.pem_key_encrypted = encrypt_secret(text) if text else ''
        self.pem_filename = filename if text else ''

    def get_pem_key(self) -> str:
        return decrypt_secret(self.pem_key_encrypted) if self.pem_key_encrypted else ''

    @property
    def has_password(self) -> bool:
        return bool(self.password_encrypted)

    @property
    def has_pem_key(self) -> bool:
        return bool(self.pem_key_encrypted)

    def __str__(self):
        return f'{self.name} ({self.username}@{self.host}:{self.port})'


class Website(models.Model):
    class Environment(models.TextChoices):
        PRODUCTION = 'PRODUCTION', 'Production'
        TESTING = 'TESTING', 'Testing'
        DEVELOPMENT = 'DEVELOPMENT', 'Development'

    class Status(models.TextChoices):
        WORKING = 'WORKING', 'Working'
        NOT_WORKING = 'NOT_WORKING', 'Not Working'
        UNDER_MAINTENANCE = 'UNDER_MAINTENANCE', 'Under Maintenance'
        PENDING_VERIFICATION = 'PENDING_VERIFICATION', 'Pending Verification'

    serial_number = models.PositiveIntegerField(unique=True, editable=False)
    server = models.ForeignKey(
        'Server', on_delete=models.SET_NULL, null=True, blank=True, related_name='websites',
    )
    application_name = models.CharField(max_length=200, unique=True)
    website_url = models.URLField(max_length=500)
    endpoint_url = models.URLField(max_length=500)
    health_check_url = models.URLField(max_length=500, blank=True, default='')
    environment = models.CharField(
        max_length=20,
        choices=Environment.choices,
        default=Environment.PRODUCTION,
    )
    application_type = models.CharField(max_length=100, default='Web Application')
    server_name = models.CharField(max_length=200, blank=True, default='')
    server_ip = models.GenericIPAddressField(null=True, blank=True)
    application_port = models.PositiveIntegerField(null=True, blank=True)
    admin_url = models.URLField(max_length=500, blank=True, default='')
    admin_username = models.CharField(max_length=200, blank=True, default='')
    admin_password_encrypted = models.TextField(blank=True, default='')
    # Alternative to a password: server SSH private key (.pem), stored encrypted.
    pem_key_encrypted = models.TextField(blank=True, default='')
    pem_filename = models.CharField(max_length=200, blank=True, default='')
    current_status = models.CharField(
        max_length=30,
        choices=Status.choices,
        default=Status.PENDING_VERIFICATION,
    )
    notes = models.TextField(blank=True, default='')

    # Monitoring metadata
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='created_websites',
        help_text='Who added this application. They (and admins) receive its down/up alerts and voice.',
    )
    monitoring_enabled = models.BooleanField(default=True)
    check_interval_minutes = models.PositiveIntegerField(
        null=True, blank=True,
        help_text='Leave empty to use the default interval from Monitoring Settings.',
    )
    last_checked_at = models.DateTimeField(null=True, blank=True)
    last_response_code = models.IntegerField(null=True, blank=True)
    last_response_time_ms = models.IntegerField(null=True, blank=True)
    last_error_message = models.TextField(blank=True, default='')
    ssl_expiry_date = models.DateField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['serial_number']

    def save(self, *args, **kwargs):
        if not self.serial_number:
            max_sn = Website.objects.aggregate(Max('serial_number'))['serial_number__max'] or 0
            self.serial_number = max_sn + 1
        super().save(*args, **kwargs)

    def set_admin_password(self, plaintext: str):
        self.admin_password_encrypted = encrypt_secret(plaintext) if plaintext else ''

    def get_admin_password(self) -> str:
        return decrypt_secret(self.admin_password_encrypted) if self.admin_password_encrypted else ''

    def set_pem_key(self, text: str, filename: str = ''):
        self.pem_key_encrypted = encrypt_secret(text) if text else ''
        self.pem_filename = filename if text else ''

    def get_pem_key(self) -> str:
        return decrypt_secret(self.pem_key_encrypted) if self.pem_key_encrypted else ''

    @property
    def has_pem_key(self) -> bool:
        return bool(self.pem_key_encrypted)

    @property
    def has_admin_password(self) -> bool:
        return bool(self.admin_password_encrypted)

    def __str__(self):
        return f'#{self.serial_number} {self.application_name} ({self.get_current_status_display()})'


class MonitoringHistory(models.Model):
    class Source(models.TextChoices):
        AUTO = 'AUTO', 'Automatic Monitor'
        MANUAL = 'MANUAL', 'Manual Check'
        STATUS_UPDATE = 'STATUS_UPDATE', 'Manual Status Update'
        CHECKLIST = 'CHECKLIST', 'Daily Checklist'
        EXCEL_IMPORT = 'EXCEL_IMPORT', 'Excel Import'

    website = models.ForeignKey(Website, on_delete=models.CASCADE, related_name='history')
    checked_at = models.DateTimeField(default=timezone.now)
    status = models.CharField(max_length=30, choices=Website.Status.choices)
    http_status_code = models.IntegerField(null=True, blank=True)
    response_time_ms = models.IntegerField(null=True, blank=True)
    is_available = models.BooleanField(default=False)
    error_message = models.TextField(blank=True, default='')
    notes = models.TextField(blank=True, default='')
    checked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='endpoint_checks',
    )
    check_source = models.CharField(max_length=20, choices=Source.choices, default=Source.MANUAL)

    class Meta:
        ordering = ['-checked_at']

    def __str__(self):
        return f'{self.website.application_name} - {self.status} @ {self.checked_at:%Y-%m-%d %H:%M}'


class DailyChecklistRecord(models.Model):
    website = models.ForeignKey(Website, on_delete=models.CASCADE, related_name='daily_records')
    check_date = models.DateField(db_index=True)
    status = models.CharField(max_length=30, choices=Website.Status.choices)
    http_status_code = models.IntegerField(null=True, blank=True)
    response_time_ms = models.IntegerField(null=True, blank=True)
    notes = models.TextField(blank=True, default='')
    checked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='daily_checklist_entries',
    )
    checked_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('website', 'check_date')
        ordering = ['-check_date', 'website__serial_number']

    def __str__(self):
        return f'{self.check_date} | {self.website.application_name}: {self.status}'


class MonitoringSettings(models.Model):
    auto_monitoring_enabled = models.BooleanField(default=True)
    default_interval_minutes = models.PositiveIntegerField(default=5)
    request_timeout_seconds = models.PositiveIntegerField(default=15)
    ssl_warning_days = models.PositiveIntegerField(default=30)
    last_scan_at = models.DateTimeField(null=True, blank=True, help_text='Heartbeat: last time the monitor loop ran.')
    last_scan_checked = models.PositiveIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )

    class Meta:
        verbose_name_plural = 'Monitoring Settings'

    @classmethod
    def get_solo(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj


class Notification(models.Model):
    """An in-app alert for one user (website went down / came back)."""

    class Kind(models.TextChoices):
        DOWN = 'DOWN', 'Website down'
        RECOVERED = 'RECOVERED', 'Website recovered'

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='notifications')
    website = models.ForeignKey('Website', null=True, blank=True, on_delete=models.CASCADE, related_name='notifications')
    kind = models.CharField(max_length=12, choices=Kind.choices)
    title = models.CharField(max_length=200)
    message = models.CharField(max_length=500, blank=True, default='')
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [models.Index(fields=['user', 'is_read', '-created_at'])]

    def __str__(self):
        return f'{self.kind}: {self.title} -> {self.user}'

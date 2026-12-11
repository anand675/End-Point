from django.conf import settings
from django.db import models
from .crypto import encrypt_secret, decrypt_secret


class WebsiteCredential(models.Model):
    website = models.OneToOneField(
        'endpoints.Website',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='vault_credential',
    )
    application_name = models.CharField(max_length=200)
    admin_login_url = models.URLField(max_length=500, blank=True, default='')
    username = models.CharField(max_length=200, blank=True, default='')
    password_encrypted = models.TextField(blank=True, default='')
    hosting_provider = models.CharField(max_length=200, blank=True, default='')
    server_username = models.CharField(max_length=200, blank=True, default='')
    database_info = models.TextField(blank=True, default='')
    domain_provider = models.CharField(max_length=200, blank=True, default='')
    notes = models.TextField(blank=True, default='')
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='created_credentials',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['application_name']

    def set_password(self, plaintext: str):
        self.password_encrypted = encrypt_secret(plaintext) if plaintext else ''

    def get_password(self) -> str:
        return decrypt_secret(self.password_encrypted) if self.password_encrypted else ''

    @property
    def has_password(self) -> bool:
        return bool(self.password_encrypted)

    def __str__(self):
        return f'{self.application_name} Credentials'


class CredentialAccessLog(models.Model):
    class Action(models.TextChoices):
        VIEW_METADATA = 'VIEW_METADATA', 'Viewed Metadata'
        REVEAL_PASSWORD = 'REVEAL_PASSWORD', 'Revealed Password'
        CREATE = 'CREATE', 'Created Credential'
        UPDATE = 'UPDATE', 'Updated Credential'
        DELETE = 'DELETE', 'Deleted Credential'

    credential = models.ForeignKey(
        WebsiteCredential,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='access_logs',
    )
    credential_name = models.CharField(max_length=200, blank=True, default='')
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='credential_access_logs',
    )
    action = models.CharField(max_length=30, choices=Action.choices)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=300, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    class Role(models.TextChoices):
        SUPER_ADMIN = 'SUPER_ADMIN', 'Super Admin'
        ADMIN = 'ADMIN', 'Admin'
        DEVOPS = 'DEVOPS', 'DevOps Engineer'
        DEVELOPER = 'DEVELOPER', 'Developer'
        VIEWER = 'VIEWER', 'Viewer'

    role = models.CharField(
        max_length=20,
        choices=Role.choices,
        default=Role.VIEWER,
    )
    can_access_credentials = models.BooleanField(
        default=False,
        help_text='Separate permission required to access the Credentials Vault.',
    )
    can_add_websites = models.BooleanField(
        default=False,
        help_text='Granted by an admin: may add/edit/delete websites on the servers they have access to.',
    )
    can_add_servers = models.BooleanField(
        default=False,
        help_text='Granted by an admin: may add servers (and then manage the ones they created).',
    )
    department = models.CharField(max_length=100, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    @property
    def has_credential_access(self) -> bool:
        if self.role == self.Role.VIEWER:
            return False
        return self.role == self.Role.SUPER_ADMIN or self.can_access_credentials

    @property
    def has_full_access(self) -> bool:
        """Admins see and manage everything; everyone else only what an admin granted."""
        return self.role in (self.Role.SUPER_ADMIN, self.Role.ADMIN)

    @property
    def can_manage_websites(self) -> bool:
        return self.has_full_access or self.can_add_websites

    @property
    def can_manage_servers(self) -> bool:
        return self.has_full_access or self.can_add_servers

    @property
    def can_update_status(self) -> bool:
        return self.role in (
            self.Role.SUPER_ADMIN,
            self.Role.ADMIN,
            self.Role.DEVOPS,
            self.Role.DEVELOPER,
        )

    @property
    def can_manage_users(self) -> bool:
        return self.role == self.Role.SUPER_ADMIN

    def __str__(self):
        return f'{self.username} ({self.get_role_display()})'


class ActivityLog(models.Model):
    user = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='activity_logs',
    )
    action = models.CharField(max_length=100)
    resource_type = models.CharField(max_length=100)
    resource_id = models.CharField(max_length=100, blank=True, default='')
    details = models.TextField(blank=True, default='')
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.created_at:%Y-%m-%d %H:%M} - {self.user} - {self.action}'

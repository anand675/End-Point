from rest_framework.permissions import BasePermission, SAFE_METHODS


def get_client_ip(request):
    xff = request.META.get('HTTP_X_FORWARDED_FOR')
    if xff:
        return xff.split(',')[0].strip()
    return request.META.get('REMOTE_ADDR')


class IsSuperAdmin(BasePermission):
    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and request.user.can_manage_users)


class CanManageWebsitesOrReadOnly(BasePermission):
    def has_permission(self, request, view):
        if not (request.user and request.user.is_authenticated):
            return False
        if request.method in SAFE_METHODS:
            return True
        return request.user.can_manage_websites


class CanUpdateEndpointStatus(BasePermission):
    def has_permission(self, request, view):
        if not (request.user and request.user.is_authenticated):
            return False
        if request.method in SAFE_METHODS:
            return True
        return request.user.can_update_status


class CanAccessCredentials(BasePermission):
    message = 'You do not have permission to access the Credentials Vault.'

    def has_permission(self, request, view):
        return bool(
            request.user
            and request.user.is_authenticated
            and request.user.has_credential_access
        )


class CanManageServers(BasePermission):
    """Admins, or users an admin allowed to add servers (they can then change only servers they created)."""
    message = 'Only an admin (or a user an admin has allowed) can add or change servers.'

    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated and request.user.can_manage_servers)

    def has_object_permission(self, request, view, obj):
        user = request.user
        return user.has_full_access or getattr(obj, 'created_by_id', None) == user.id

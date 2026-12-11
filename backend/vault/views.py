from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.response import Response

from accounts.permissions import CanAccessCredentials, get_client_ip
from accounts.views import log_activity
from endpoints.access import visible_websites
from .models import WebsiteCredential, CredentialAccessLog
from .serializers import WebsiteCredentialSerializer, CredentialAccessLogSerializer


def _log_credential_access(request, credential, action_type: str, cred_name: str = ''):
    CredentialAccessLog.objects.create(
        credential=credential,
        credential_name=cred_name or (credential.application_name if credential else ''),
        user=request.user,
        action=action_type,
        ip_address=get_client_ip(request),
        user_agent=(request.META.get('HTTP_USER_AGENT', '') or '')[:300],
    )


class WebsiteCredentialViewSet(viewsets.ModelViewSet):
    queryset = WebsiteCredential.objects.select_related('website', 'created_by').all()
    serializer_class = WebsiteCredentialSerializer
    permission_classes = [CanAccessCredentials]

    def get_queryset(self):
        qs = super().get_queryset()
        user = self.request.user
        if user.has_full_access:
            return qs
        return qs.filter(website_id__in=visible_websites(user).values('id'))
    search_fields = ['application_name', 'username', 'hosting_provider', 'domain_provider']
    filterset_fields = ['website', 'hosting_provider', 'domain_provider']

    def perform_create(self, serializer):
        cred = serializer.save(created_by=self.request.user)
        _log_credential_access(self.request, cred, CredentialAccessLog.Action.CREATE)
        log_activity(self.request, 'CREATE_CREDENTIAL', 'WebsiteCredential', cred.id, f'Created credential for {cred.application_name}')

    def perform_update(self, serializer):
        cred = serializer.save()
        _log_credential_access(self.request, cred, CredentialAccessLog.Action.UPDATE)
        log_activity(self.request, 'UPDATE_CREDENTIAL', 'WebsiteCredential', cred.id, f'Updated credential for {cred.application_name}')

    def perform_destroy(self, instance):
        name = instance.application_name
        cid = instance.id
        _log_credential_access(self.request, None, CredentialAccessLog.Action.DELETE, cred_name=name)
        instance.delete()
        log_activity(self.request, 'DELETE_CREDENTIAL', 'WebsiteCredential', cid, f'Deleted credential for {name}')

    @action(detail=True, methods=['post'])
    def reveal(self, request, pk=None):
        """Reveal decrypted password only after re-authentication with current user's password."""
        cred = self.get_object()
        password_confirm = request.data.get('password', '')
        if not password_confirm or not request.user.check_password(password_confirm):
            return Response(
                {'detail': 'Re-authentication failed. Please enter your account password.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        _log_credential_access(request, cred, CredentialAccessLog.Action.REVEAL_PASSWORD)
        log_activity(
            request,
            'REVEAL_CREDENTIAL_PASSWORD',
            'WebsiteCredential',
            cred.id,
            f'Revealed password for {cred.application_name}',
        )
        return Response({
            'id': cred.id,
            'application_name': cred.application_name,
            'password': cred.get_password(),
        })


class CredentialAccessLogViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = CredentialAccessLog.objects.select_related('user', 'credential').all()
    serializer_class = CredentialAccessLogSerializer
    permission_classes = [CanAccessCredentials]
    search_fields = ['credential_name', 'user__username', 'action']
    filterset_fields = ['action', 'user', 'credential']

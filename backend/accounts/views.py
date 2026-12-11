from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import viewsets, status, permissions
from rest_framework.decorators import action, api_view, permission_classes
from rest_framework.response import Response
from rest_framework_simplejwt.views import TokenObtainPairView
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer

from .models import User, ActivityLog
from .permissions import IsSuperAdmin, get_client_ip
from .serializers import UserSerializer, ActivityLogSerializer


def log_activity(request, action: str, resource_type: str, resource_id: str = '', details: str = '', user=None):
    actor = user or (request.user if request and request.user.is_authenticated else None)
    ip = get_client_ip(request) if request else None
    ActivityLog.objects.create(
        user=actor,
        action=action,
        resource_type=resource_type,
        resource_id=str(resource_id),
        details=details,
        ip_address=ip,
    )


class CustomTokenObtainPairSerializer(TokenObtainPairSerializer):
    def validate(self, attrs):
        data = super().validate(attrs)
        data['user'] = UserSerializer(self.user).data
        return data


class CustomTokenObtainPairView(TokenObtainPairView):
    serializer_class = CustomTokenObtainPairSerializer

    def post(self, request, *args, **kwargs):
        response = super().post(request, *args, **kwargs)
        if response.status_code == 200:
            username = request.data.get('username', '')
            user = User.objects.filter(username=username).first()
            log_activity(request, 'LOGIN', 'Auth', user.id if user else '', f'User {username} logged in', user=user)
        return response


@api_view(['GET'])
@permission_classes([permissions.IsAuthenticated])
def me_view(request):
    return Response(UserSerializer(request.user).data)


@api_view(['POST'])
@permission_classes([permissions.IsAuthenticated])
def change_password_view(request):
    current_password = request.data.get('current_password', '')
    new_password = request.data.get('new_password', '')
    if not request.user.check_password(current_password):
        return Response({'detail': 'Current password is incorrect.'}, status=status.HTTP_400_BAD_REQUEST)
    if len(new_password) < 8:
        return Response({'detail': 'New password must be at least 8 characters.'}, status=status.HTTP_400_BAD_REQUEST)
    request.user.set_password(new_password)
    request.user.save()
    log_activity(request, 'CHANGE_PASSWORD', 'User', request.user.id, 'User changed own password')
    return Response({'detail': 'Password updated successfully.'})


class UserViewSet(viewsets.ModelViewSet):
    queryset = User.objects.all().order_by('id')
    serializer_class = UserSerializer
    permission_classes = [IsSuperAdmin]
    search_fields = ['username', 'email', 'first_name', 'last_name', 'department']
    filterset_fields = ['role', 'is_active', 'can_access_credentials']

    def perform_create(self, serializer):
        user = serializer.save()
        log_activity(self.request, 'CREATE_USER', 'User', user.id, f'Created user {user.username} ({user.role})')

    def perform_update(self, serializer):
        user = serializer.save()
        log_activity(self.request, 'UPDATE_USER', 'User', user.id, f'Updated user {user.username} ({user.role})')

    @action(detail=False, methods=['get'], permission_classes=[permissions.IsAuthenticated])
    def options(self, request):
        """id + username of active users, for the "alert owner" dropdown (admins only)."""
        if not request.user.has_full_access:
            return Response({'detail': 'Admins only.'}, status=status.HTTP_403_FORBIDDEN)
        return Response(list(User.objects.filter(is_active=True).order_by('username').values('id', 'username', 'role')))

    @action(detail=True, methods=['post'])
    def reset_password(self, request, pk=None):
        """Super Admin sets a new password for any user. Body: {"new_password": "..."}."""
        target = self.get_object()
        new_password = request.data.get('new_password', '')
        try:
            validate_password(new_password, user=target)
        except DjangoValidationError as exc:
            return Response({'detail': ' '.join(exc.messages)}, status=status.HTTP_400_BAD_REQUEST)
        target.set_password(new_password)
        target.save()
        log_activity(request, 'RESET_PASSWORD', 'User', target.id, f'Reset password for {target.username}')
        return Response({'detail': f'Password reset for {target.username}.'})

    def perform_destroy(self, instance):
        username = instance.username
        uid = instance.id
        instance.delete()
        log_activity(self.request, 'DELETE_USER', 'User', uid, f'Deleted user {username}')


class ActivityLogViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = ActivityLog.objects.select_related('user').all()
    serializer_class = ActivityLogSerializer
    permission_classes = [IsSuperAdmin]  # only the Super Admin may read the audit trail
    search_fields = ['action', 'resource_type', 'details', 'user__username']
    filterset_fields = ['action', 'resource_type', 'user']

from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers
from endpoints.models import Server
from .models import User, ActivityLog


class UserSerializer(serializers.ModelSerializer):
    role_display = serializers.CharField(source='get_role_display', read_only=True)
    has_credential_access = serializers.BooleanField(read_only=True)
    can_manage_websites = serializers.BooleanField(read_only=True)
    can_update_status = serializers.BooleanField(read_only=True)
    can_manage_users = serializers.BooleanField(read_only=True)
    has_full_access = serializers.BooleanField(read_only=True)
    can_manage_servers = serializers.BooleanField(read_only=True)
    allowed_servers = serializers.PrimaryKeyRelatedField(many=True, queryset=Server.objects.all(), required=False)
    password = serializers.CharField(write_only=True, required=False, allow_blank=False)

    class Meta:
        model = User
        fields = [
            'id',
            'username',
            'email',
            'first_name',
            'last_name',
            'role',
            'role_display',
            'can_access_credentials',
            'has_credential_access',
            'can_manage_websites',
            'can_update_status',
            'can_manage_users',
            'has_full_access',
            'can_add_websites',
            'can_add_servers',
            'can_manage_servers',
            'allowed_servers',
            'department',
            'is_active',
            'last_login',
            'created_at',
            'updated_at',
            'password',
        ]
        read_only_fields = ['id', 'last_login', 'created_at', 'updated_at']

    def validate_password(self, value):
        validate_password(value)
        return value

    def create(self, validated_data):
        password = validated_data.pop('password', None)
        servers = validated_data.pop('allowed_servers', [])
        if not password:
            raise serializers.ValidationError({'password': 'Password is required when creating a user.'})
        user = User(**validated_data)
        user.set_password(password)
        user.save()
        user.allowed_servers.set(servers)
        return user

    def update(self, instance, validated_data):
        password = validated_data.pop('password', None)
        servers = validated_data.pop('allowed_servers', None)
        for attr, val in validated_data.items():
            setattr(instance, attr, val)
        if password:
            instance.set_password(password)
        instance.save()
        if servers is not None:
            instance.allowed_servers.set(servers)
        return instance


class ActivityLogSerializer(serializers.ModelSerializer):
    username = serializers.CharField(source='user.username', read_only=True, default='System')

    class Meta:
        model = ActivityLog
        fields = ['id', 'user', 'username', 'action', 'resource_type', 'resource_id', 'details', 'ip_address', 'created_at']

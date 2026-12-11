from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers
from .models import User, ActivityLog


class UserSerializer(serializers.ModelSerializer):
    role_display = serializers.CharField(source='get_role_display', read_only=True)
    has_credential_access = serializers.BooleanField(read_only=True)
    can_manage_websites = serializers.BooleanField(read_only=True)
    can_update_status = serializers.BooleanField(read_only=True)
    can_manage_users = serializers.BooleanField(read_only=True)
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
        if not password:
            raise serializers.ValidationError({'password': 'Password is required when creating a user.'})
        user = User(**validated_data)
        user.set_password(password)
        user.save()
        return user

    def update(self, instance, validated_data):
        password = validated_data.pop('password', None)
        for attr, val in validated_data.items():
            setattr(instance, attr, val)
        if password:
            instance.set_password(password)
        instance.save()
        return instance


class ActivityLogSerializer(serializers.ModelSerializer):
    username = serializers.CharField(source='user.username', read_only=True, default='System')

    class Meta:
        model = ActivityLog
        fields = ['id', 'user', 'username', 'action', 'resource_type', 'resource_id', 'details', 'ip_address', 'created_at']

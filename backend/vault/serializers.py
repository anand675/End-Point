from rest_framework import serializers
from .models import WebsiteCredential, CredentialAccessLog


class WebsiteCredentialSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, required=False, allow_blank=True)
    masked_password = serializers.SerializerMethodField()
    has_password = serializers.BooleanField(read_only=True)
    created_by_username = serializers.CharField(source='created_by.username', read_only=True, default='')

    class Meta:
        model = WebsiteCredential
        fields = [
            'id',
            'website',
            'application_name',
            'admin_login_url',
            'username',
            'password',
            'masked_password',
            'has_password',
            'hosting_provider',
            'server_username',
            'database_info',
            'domain_provider',
            'notes',
            'created_by',
            'created_by_username',
            'created_at',
            'updated_at',
        ]
        read_only_fields = ['id', 'created_by', 'created_at', 'updated_at']

    def get_masked_password(self, obj):
        return '••••••••••••' if obj.has_password else ''

    def create(self, validated_data):
        password = validated_data.pop('password', '')
        instance = WebsiteCredential(**validated_data)
        if password:
            instance.set_password(password)
        instance.save()
        return instance

    def update(self, instance, validated_data):
        password = validated_data.pop('password', None)
        for attr, val in validated_data.items():
            setattr(instance, attr, val)
        if password is not None and password != '':
            instance.set_password(password)
        instance.save()
        return instance


class CredentialAccessLogSerializer(serializers.ModelSerializer):
    username = serializers.CharField(source='user.username', read_only=True, default='')
    action_display = serializers.CharField(source='get_action_display', read_only=True)

    class Meta:
        model = CredentialAccessLog
        fields = [
            'id',
            'credential',
            'credential_name',
            'user',
            'username',
            'action',
            'action_display',
            'ip_address',
            'user_agent',
            'created_at',
        ]

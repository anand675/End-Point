from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import WebsiteCredentialViewSet, CredentialAccessLogViewSet

router = DefaultRouter()
router.register('credentials', WebsiteCredentialViewSet, basename='website-credential')
router.register('access-logs', CredentialAccessLogViewSet, basename='credential-access-log')

urlpatterns = [
    path('', include(router.urls)),
]

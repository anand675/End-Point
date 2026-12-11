from django.urls import path, include
from rest_framework.routers import DefaultRouter
from rest_framework_simplejwt.views import TokenRefreshView

from .views import (
    CustomTokenObtainPairView,
    me_view,
    change_password_view,
    UserViewSet,
    ActivityLogViewSet,
)

router = DefaultRouter()
router.register('users', UserViewSet, basename='user')
router.register('activity-logs', ActivityLogViewSet, basename='activity-log')

urlpatterns = [
    path('login/', CustomTokenObtainPairView.as_view(), name='token_obtain_pair'),
    path('refresh/', TokenRefreshView.as_view(), name='token_refresh'),
    path('me/', me_view, name='auth_me'),
    path('change-password/', change_password_view, name='change_password'),
    path('', include(router.urls)),
]

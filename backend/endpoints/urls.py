from django.urls import include, path
from rest_framework.routers import DefaultRouter

from .views import (
    DailyChecklistViewSet,
    ServerViewSet,
    MonitoringHistoryViewSet,
    NotificationViewSet,
    WebsiteViewSet,
    dashboard_view,
    import_excel_view,
    monitoring_settings_view,
    report_view,
)

router = DefaultRouter()
router.register('websites', WebsiteViewSet, basename='website')
router.register('servers', ServerViewSet, basename='server')
router.register('checklist', DailyChecklistViewSet, basename='checklist')
router.register('history', MonitoringHistoryViewSet, basename='history')
router.register('notifications', NotificationViewSet, basename='notification')

urlpatterns = [
    path('dashboard/', dashboard_view, name='dashboard'),
    path('settings/', monitoring_settings_view, name='monitoring-settings'),
    path('import-excel/', import_excel_view, name='import-excel'),
    path('reports/<str:report_type>/', report_view, name='report'),
    path('', include(router.urls)),
]

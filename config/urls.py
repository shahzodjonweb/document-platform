from django.urls import include, path
from apps.core.admin import restricted_admin
urlpatterns = [path('api/v1/', include('apps.studio.urls')), path('api/v1/', include('apps.commerce.urls')), path('api/v1/', include('apps.ielts.urls')), path('api/v1/', include('apps.core.urls')), path('ops/', include('operations.urls')), path('django-admin/', restricted_admin.urls)]

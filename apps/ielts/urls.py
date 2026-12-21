from django.urls import path

from . import views

urlpatterns = [
    path('ielts/config', views.config),
    path('ielts/profile', views.profile),
    path('ielts/library', views.library),
    path('ielts/library/<slug:slug>', views.library_item),
    path('ielts/library/<slug:slug>/<str:part>', views.library_file),
    path('ielts/library/<slug:slug>/<str:part>/link', views.library_link),
    path('ielts/questions/random', views.random_question),
    path('ielts/essay-reads', views.essay_reads),
    path('ielts/essay-reads/<uuid:pk>', views.essay_read),
    path('ielts/writing/quote', views.writing_quote),
    path('ielts/attempts', views.attempts),
    path('ielts/attempts/<uuid:pk>', views.attempt),
    path('ielts/mocks', views.mocks_list),
    path('ielts/mocks/<uuid:pk>', views.mock),
    path('ielts/mocks/<uuid:pk>/again', views.mock_again),
    path('ielts/mocks/<uuid:pk>/<str:section>/<str:action>', views.mock_section),
]

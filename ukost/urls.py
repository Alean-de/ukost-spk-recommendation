"""
URL routing for U Kost application.
"""
from django.urls import path
from . import views
from . import api_views

urlpatterns = [
    # Auth
    path('login/', views.login_view, name='login'),
    path('register/', views.register_view, name='register'),
    path('logout/', views.logout_view, name='logout'),

    # Main student / public pages
    path('', views.home_view, name='home'),
    path('cari-kost/', views.cari_kost_view, name='cari_kost'),
    path('cari-kost/eksplorasi/', views.browse_kost_view, name='browse_kost'),
    path('cari-kost/fasilitas/', views.fasilitas_view, name='fasilitas'),
    path('cari-kost/prioritas/', views.prioritas_view, name='prioritas'),
    path('rekomendasi/', views.rekomendasi_view, name='rekomendasi'),
    path('kost/<str:kost_id>/', views.detail_kost_view, name='detail_kost'),
    path('bandingkan/', views.bandingkan_view, name='bandingkan'),
    path('favorit/', views.favorit_view, name='favorit'),
    path('riwayat/', views.riwayat_view, name='riwayat'),
    path('profil/', views.profile_view, name='profil'),

    # Owner / Pemilik Kost Dashboard & Listing Management
    path('owner/', views.owner_dashboard, name='owner_dashboard'),
    path('owner/kost/', views.owner_kost_list, name='owner_kost_list'),
    path('owner/kost/tambah/', views.owner_kost_create, name='owner_kost_create'),
    path('owner/kost/<str:kost_id>/edit/', views.owner_kost_edit, name='owner_kost_edit'),
    path('owner/kost/<str:kost_id>/toggle-status/', views.owner_kost_toggle_status, name='owner_kost_toggle_status'),
    path('owner/kost/<str:kost_id>/hapus/', views.owner_kost_delete, name='owner_kost_delete'),

    # Admin Moderasi Listing
    path('admin-moderasi/', views.admin_moderasi_list, name='admin_moderasi_list'),
    path('admin-moderasi/<str:kost_id>/review/', views.admin_moderasi_review, name='admin_moderasi_review'),

    # Actions & AJAX APIs
    path('api/favorite/<str:kost_id>/', views.toggle_favorite_api, name='toggle_favorite'),
    # Daftar bandingkan (disimpan di request.session). 'clear/' tidak bentrok dengan '<kost_id>/add/'.
    path('api/bandingkan/', views.compare_state_api, name='bandingkan_state'),
    path('api/bandingkan/clear/', views.compare_clear_api, name='clear_bandingkan'),
    path('api/bandingkan/<str:kost_id>/add/', views.compare_add_api, name='add_bandingkan'),
    path('api/bandingkan/<str:kost_id>/remove/', views.compare_remove_api, name='remove_bandingkan'),
    path('api/kost/', api_views.KostListAPI.as_view(), name='api_kost_list'),
    path('api/kost/<str:kost_id>/', api_views.KostDetailAPI.as_view(), name='api_kost_detail'),
    path('api/rekomendasi/', api_views.RecommendationAPI.as_view(), name='api_rekomendasi'),
    path('api/riwayat/', api_views.HistoryListAPI.as_view(), name='api_riwayat'),
]
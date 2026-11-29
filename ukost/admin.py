from django.contrib import admin
from .models import (
    University,
    Faculty,
    StudyProgram,
    UserDetail,
    Kost,
    Facility,
    KostPromotion,
    KostFacility,
    KostPhoto,
    Favorite,
    History,
    Cluster,
)

class KostPhotoInline(admin.TabularInline):
    model = KostPhoto
    extra = 1

class KostFacilityInline(admin.TabularInline):
    model = KostFacility
    extra = 1

@admin.register(UserDetail)
class UserDetailAdmin(admin.ModelAdmin):
    list_display = ('user', 'role', 'nim', 'phone_number', 'university', 'faculty')
    list_filter = ('role', 'university', 'faculty')
    search_fields = ('user__username', 'nim', 'user__email', 'phone_number')

@admin.register(Kost)
class KostAdmin(admin.ModelAdmin):
    list_display = ('name', 'gender_type', 'price', 'status', 'owner', 'room_available', 'city')
    list_filter = ('status', 'gender_type', 'city', 'waiting_list', 'no_deposit_required')
    search_fields = ('name', 'location', 'address_details', 'owner__username')
    inlines = [KostPhotoInline, KostFacilityInline]

@admin.register(Facility)
class FacilityAdmin(admin.ModelAdmin):
    list_display = ('name', 'category', 'icon_class')
    list_filter = ('category',)
    search_fields = ('name',)

@admin.register(StudyProgram)
class StudyProgramAdmin(admin.ModelAdmin):
    list_display = ('name', 'faculty')
    list_filter = ('faculty',)

admin.site.register(University)
admin.site.register(Faculty)
admin.site.register(KostPromotion)
admin.site.register(KostFacility)
admin.site.register(KostPhoto)
admin.site.register(Favorite)
admin.site.register(History)
admin.site.register(Cluster)
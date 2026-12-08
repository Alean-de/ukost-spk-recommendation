from django.contrib import admin
from django.contrib.auth.admin import GroupAdmin as BaseGroupAdmin
from django.contrib.auth.forms import ReadOnlyPasswordHashField, UserCreationForm
from django.contrib.auth.models import Group
from django import forms
from unfold.admin import ModelAdmin, TabularInline

from .models import (
    Cluster,
    Facility,
    Faculty,
    Kost,
    KostFacility,
    KostPolicy,
    KostPromotion,
    Policy,
    StudyProgram,
    University,
    User,
)


class CustomUserCreationForm(UserCreationForm):
    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("nim", "email", "first_name", "last_name", "role")


class CustomUserChangeForm(forms.ModelForm):
    password = ReadOnlyPasswordHashField(
        label="Password",
        help_text=(
            "Password tidak disimpan dalam bentuk teks biasa. "
            "Ubah password melalui halaman ubah password bawaan Django jika diperlukan."
        ),
    )

    class Meta:
        model = User
        fields = "__all__"

    def clean_password(self):
        return self.initial.get("password")


class KostFacilityInline(TabularInline):
    model = KostFacility
    extra = 1
    autocomplete_fields = ["facility"]


class KostPolicyInline(TabularInline):
    model = KostPolicy
    extra = 1
    autocomplete_fields = ["policy"]


class KostPromotionInline(TabularInline):
    model = KostPromotion
    extra = 1


class StudyProgramInline(TabularInline):
    model = StudyProgram
    extra = 1


admin.site.unregister(Group)


@admin.register(User)
class UserAdmin(ModelAdmin):
    form = CustomUserChangeForm
    add_form = CustomUserCreationForm
    ordering = ("nim",)
    list_display = (
        "nim",
        "email",
        "first_name",
        "last_name",
        "role",
        "university",
        "is_staff",
        "is_active",
    )
    list_filter = ("role", "university", "is_staff", "is_superuser", "is_active")
    search_fields = ("nim", "first_name", "last_name", "email", "phone_number")
    fieldsets = (
        (None, {"fields": ("nim", "password")}),
        (
            "Personal info",
            {
                "fields": (
                    "first_name",
                    "last_name",
                    "email",
                    "phone_number",
                    "role",
                    "university",
                    "faculty",
                    "study_program",
                )
            },
        ),
        (
            "Permissions",
            {
                "fields": (
                    "is_active",
                    "is_staff",
                    "is_superuser",
                    "groups",
                    "user_permissions",
                )
            },
        ),
        ("Important dates", {"fields": ("last_login", "date_joined")}),
    )
    add_fieldsets = (
        (
            None,
            {
                "classes": ("wide",),
                "fields": (
                    "nim",
                    "email",
                    "first_name",
                    "last_name",
                    "role",
                    "password1",
                    "password2",
                ),
            },
        ),
    )


@admin.register(Group)
class GroupAdmin(BaseGroupAdmin, ModelAdmin):
    pass


@admin.register(Kost)
class KostAdmin(ModelAdmin):
    list_display = (
        "name",
        "owner",
        "gender_type",
        "price",
        "room_available",
        "room_total",
        "location",
        "waiting_list",
        "deposit",
    )
    list_filter = ("gender_type", "electricity_type", "waiting_list", "deposit")
    search_fields = ("name", "location", "address_details")
    inlines = [
        KostFacilityInline,
        KostPolicyInline,
        KostPromotionInline,
    ]


@admin.register(Facility)
class FacilityAdmin(ModelAdmin):
    list_display = ("name", "facility_type")
    list_filter = ("facility_type",)
    search_fields = ("name",)


@admin.register(StudyProgram)
class StudyProgramAdmin(ModelAdmin):
    list_display = ("name", "faculty")
    list_filter = ("faculty",)
    search_fields = ("name", "faculty__name")


@admin.register(University)
class UniversityAdmin(ModelAdmin):
    list_display = ("name", "location", "address_detail")
    search_fields = ("name", "location")


@admin.register(Faculty)
class FacultyAdmin(ModelAdmin):
    list_display = ("name",)
    inlines = [StudyProgramInline]


@admin.register(Cluster)
class ClusterAdmin(ModelAdmin):
    list_display = ("cluster",)


@admin.register(Policy)
class PolicyAdmin(ModelAdmin):
    list_display = ("name",)
    search_fields = ("name",)
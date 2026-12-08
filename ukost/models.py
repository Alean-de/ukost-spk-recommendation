from django.conf import settings
from django.contrib.auth.base_user import BaseUserManager
from django.contrib.auth.models import AbstractUser
from django.db import models


class University(models.Model):
    name = models.CharField(max_length=255)
    location = models.CharField(max_length=255)
    address_detail = models.CharField(max_length=355)

    class Meta:
        verbose_name_plural = 'Universities'

    def __str__(self):
        return self.name


class Faculty(models.Model):
    name = models.CharField(max_length=255)

    class Meta:
        verbose_name_plural = 'Faculties'

    def __str__(self):
        return self.name


class StudyProgram(models.Model):
    faculty = models.ForeignKey(Faculty, on_delete=models.CASCADE, related_name='study_programs')
    name = models.CharField(max_length=255)

    def __str__(self):
        return f'{self.name} - {self.faculty.name}'


class UserManager(BaseUserManager):
    """
    Manager untuk User tanpa field username.
    Akun dibuat lewat `nim`: NIM untuk mahasiswa, atau ID/username unik untuk pemilik kost dan admin.
    Manager bawaan Django mewajibkan `username`, sehingga create_user(nim=...) dan createsuperuser gagal.
    """

    def _create_user(self, nim, email, password, **extra_fields):
        nim = (nim or '').strip()
        if not nim:
            raise ValueError('NIM / ID akun wajib diisi.')
        user = self.model(nim=nim, email=self.normalize_email(email), **extra_fields)
        user.set_password(password)  # password None menghasilkan password tidak dapat dipakai login
        user.save(using=self._db)
        return user

    def create_user(self, nim, email=None, password=None, **extra_fields):
        extra_fields.setdefault('is_staff', False)
        extra_fields.setdefault('is_superuser', False)
        return self._create_user(nim, email, password, **extra_fields)

    def create_superuser(self, nim, email=None, password=None, **extra_fields):
        extra_fields.setdefault('is_staff', True)
        extra_fields.setdefault('is_superuser', True)
        extra_fields.setdefault('role', 'admin')
        if extra_fields.get('is_staff') is not True:
            raise ValueError('Superuser harus memiliki is_staff=True.')
        if extra_fields.get('is_superuser') is not True:
            raise ValueError('Superuser harus memiliki is_superuser=True.')
        return self._create_user(nim, email, password, **extra_fields)


class User(AbstractUser):
    class Role(models.TextChoices):
        MAHASISWA = 'mahasiswa', 'Mahasiswa'
        OWNER_KOST = 'owner_kost', 'Owner Kost'
        ADMIN = 'admin', 'Admin'

    username = None
    nim = models.CharField(max_length=50, unique=True)
    role = models.CharField(
        max_length=20,
        choices=Role.choices,
        default=Role.MAHASISWA,
    )
    university = models.ForeignKey(
        University,
        on_delete=models.SET_NULL,
        related_name='users',
        blank=True,
        null=True,
    )
    faculty = models.ForeignKey(
        Faculty,
        on_delete=models.SET_NULL,
        related_name='users',
        blank=True,
        null=True,
    )
    study_program = models.ForeignKey(
        StudyProgram,
        on_delete=models.SET_NULL,
        related_name='users',
        blank=True,
        null=True,
    )
    phone_number = models.CharField(max_length=20, blank=True, null=True)

    objects = UserManager()

    USERNAME_FIELD = 'nim'
    REQUIRED_FIELDS = ['email', 'first_name', 'last_name']

    def __str__(self):
        return f'{self.nim} - {self.get_full_name() or self.role}'

    # Penanda peran. Dipakai view, permissions.py, dan template (request.user.is_owner dst.)
    @property
    def is_owner(self):
        return self.role == self.Role.OWNER_KOST

    @property
    def is_admin_role(self):
        return bool(self.is_staff or self.is_superuser or self.role == self.Role.ADMIN)

    # Kompatibilitas: template lama memakai request.user.profile.<atribut>.
    # Tidak ada model Profile terpisah, jadi profile adalah user itu sendiri.
    @property
    def profile(self):
        return self

    @property
    def avatar_url(self):
        return ''


class Cluster(models.Model):
    cluster = models.CharField(max_length=255)

    def __str__(self):
        return self.cluster


class Kost(models.Model):
    class GenderType(models.TextChoices):
        CAMPUR = 'Campur', 'Campur'
        PUTRA = 'Putra', 'Putra'
        PUTRI = 'Putri', 'Putri'

    class ElectricityType(models.TextChoices):
        TERMASUK_LISTRIK = 'Termasuk Listrik', 'Termasuk Listrik'
        TIDAK_TERMASUK_LISTRIK = 'Tidak Termasuk Listrik', 'Tidak Termasuk Listrik'

    class KostStatus(models.TextChoices):
        DRAFT = 'draft', 'Draft'
        MENUNGGU = 'menunggu', 'Menunggu Verifikasi'
        DISETUJUI = 'disetujui', 'Aktif / Disetujui'
        REVISI = 'revisi', 'Perlu Revisi'
        NONAKTIF = 'nonaktif', 'Nonaktif'

    id = models.CharField(max_length=20, primary_key=True)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='owned_kosts',
    )
    status = models.CharField(
        max_length=20,
        choices=KostStatus.choices,
        default=KostStatus.DISETUJUI,
    )
    owner_notes = models.TextField(blank=True, null=True)
    cluster_id = models.ForeignKey(
        Cluster,
        on_delete=models.CASCADE,
        related_name='kost_list',
        null=True,
        blank=True,
    )
    gender_type = models.CharField(
        max_length=10,
        choices=GenderType.choices,
        default=GenderType.CAMPUR,
    )
    name = models.CharField(max_length=255)
    location = models.CharField(max_length=255)
    district = models.CharField(max_length=120, blank=True, default='')
    city = models.CharField(max_length=120, blank=True, default='Jakarta Barat')
    address_details = models.CharField(max_length=355)
    location_notes = models.CharField(max_length=255, blank=True, default='')
    latitude = models.FloatField(null=True, blank=True)
    longitude = models.FloatField(null=True, blank=True)
    price = models.IntegerField()
    electricity_type = models.CharField(
        max_length=25,
        choices=ElectricityType.choices,
        default=ElectricityType.TIDAK_TERMASUK_LISTRIK,
    )
    distance_to_campus_1 = models.IntegerField(default=0)
    distance_to_campus_2 = models.IntegerField(default=0)
    room_available = models.PositiveIntegerField(default=1)
    room_total = models.PositiveIntegerField(default=1)
    description = models.TextField(blank=True, default='')
    rules = models.TextField(blank=True, default='')
    main_image = models.URLField(max_length=500, blank=True, default='')
    waiting_list = models.BooleanField(default=False)
    room_size = models.FloatField(null=True, blank=True)
    deposit = models.BooleanField(default=False)

    def __str__(self):
        return f'{self.name} - {self.cluster_id}'

    @property
    def formatted_price(self):
        return f"Rp{int(self.price or 0):,}".replace(',', '.')

    @property
    def status_badge_class(self):
        mapping = {
            self.KostStatus.DISETUJUI: 'badge-success',
            self.KostStatus.MENUNGGU: 'badge-warning',
            self.KostStatus.REVISI: 'badge-danger',
            self.KostStatus.NONAKTIF: 'badge-secondary',
            self.KostStatus.DRAFT: 'badge-light border',
        }
        return mapping.get(self.status, 'badge-secondary')

    def get_display_image(self):
        if self.main_image:
            return self.main_image
        return 'https://placehold.co/600x400/e2e8f0/475569?text=Foto+Kost'

class Facility(models.Model):
    class FacilityType(models.TextChoices):
        UMUM = 'Umum', 'Umum'
        KAMAR = 'Kamar', 'Kamar'
        KEAMANAN = 'Keamanan', 'Keamanan'

    name = models.CharField(max_length=255)
    facility_type = models.CharField(
        max_length=20,
        choices=FacilityType.choices,
        default=FacilityType.UMUM,
    )

    class Meta:
        verbose_name_plural = 'Facilities'
        ordering = ['name', 'facility_type']

    def __str__(self):
        return self.name


class Policy(models.Model):
    name = models.CharField(max_length=255)

    class Meta:
        verbose_name_plural = 'Policies'

    def __str__(self):
        return self.name


class KostPolicy(models.Model):
    kost = models.ForeignKey(Kost, on_delete=models.CASCADE, related_name='kost_policies')
    policy = models.ForeignKey(Policy, on_delete=models.CASCADE, related_name='policy_kosts')
    value = models.PositiveIntegerField(null=True, blank=True)

    class Meta:
        unique_together = ('kost', 'policy')
        verbose_name_plural = 'Kost Policies'

    def __str__(self):
        return f'{self.kost.name} - {self.policy.name}'

    @property
    def icon(self):
        icon_map = {
            'wifi': 'fas fa-wifi',
            'kamar mandi': 'fas fa-bath',
            'ac': 'fas fa-snowflake',
            'parkir': 'fas fa-car',
            'security': 'fas fa-shield-alt',
            'cctv': 'fas fa-video',
            'dapur': 'fas fa-utensils',
            'laundry': 'fas fa-tshirt',
            'listrik': 'fas fa-bolt',
            'akses 24': 'fas fa-clock',
            'furnitur': 'fas fa-couch',
            'kasur': 'fas fa-bed',
            'jendela': 'fas fa-window-maximize',
            'meja': 'fas fa-laptop',
            'lemari': 'fas fa-door-closed',
            'balkon': 'fas fa-wind',
            'tv': 'fas fa-tv',
            'water heater': 'fas fa-temperature-high',
            'ruang tamu': 'fas fa-couch',
            'jemuran': 'fas fa-sun',
            'cleaning': 'fas fa-broom',
        }
        if self.policy and self.policy.name:
            name_lower = self.policy.name.lower()
            for key, val in icon_map.items():
                if key in name_lower:
                    return val
        return 'fas fa-check-circle'


class KostPromotion(models.Model):
    kost = models.ForeignKey(Kost, on_delete=models.CASCADE, related_name='promotions')
    discount_name = models.CharField(max_length=255)
    is_first_month_promo = models.BooleanField(default=False)
    first_month_discount = models.IntegerField(default=0)
    other_promo_label = models.CharField(max_length=255, blank=True, null=True)
    has_long_term_promo = models.BooleanField(default=False)
    long_term_promo_detail = models.CharField(max_length=255, blank=True, null=True)
    long_term_savings_amount = models.IntegerField(default=0)

    class Meta:
        verbose_name_plural = 'Kost Promotions'

    def __str__(self):
        return f'{self.kost.name} - {self.discount_name}'


class KostFacility(models.Model):
    kost = models.ForeignKey(Kost, on_delete=models.CASCADE, related_name='kost_facilities')
    facility = models.ForeignKey(Facility, on_delete=models.CASCADE, related_name='facility_kosts')

    class Meta:
        unique_together = ('kost', 'facility')
        verbose_name_plural = 'Kost Facilities'

    def __str__(self):
        return f'{self.kost.name} - {self.facility.name}'


class Favorite(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='user_favorites')
    kost = models.ForeignKey(Kost, on_delete=models.CASCADE, related_name='favorited_by')
    time_added = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('user', 'kost')

    def __str__(self):
        return f'{self.user.nim} - {self.kost.name}'


class History(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='search_histories')
    university = models.ForeignKey(University, on_delete=models.CASCADE, related_name='histories')
    gender = models.CharField(max_length=10, choices=Kost.GenderType.choices, default=Kost.GenderType.CAMPUR)
    budget_limit = models.IntegerField()
    radius_limit = models.IntegerField()
    facility = models.JSONField()
    criteria_weight = models.JSONField()
    search_time = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name_plural = 'Histories'

    def __str__(self):
        return f'History {self.user.nim} - {self.search_time}'
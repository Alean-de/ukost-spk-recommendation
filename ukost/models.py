from django.conf import settings
from django.db import models

# Create your models here.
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
    faculty = models.ForeignKey(Faculty, on_delete=models.CASCADE, related_name="study_programs")
    name = models.CharField(max_length=255)

    def __str__(self):
        return f"{self.name} - {self.faculty.name}"

class UserDetail(models.Model):
    class UserRole(models.TextChoices):
        MAHASISWA = 'mahasiswa', 'Mahasiswa / Pencari Kost'
        PEMILIK = 'pemilik', 'Pemilik Kost'
        ADMIN = 'admin', 'Admin Pengelola'

    role = models.CharField(
        max_length=20,
        choices=UserRole.choices,
        default=UserRole.MAHASISWA,
        verbose_name="Peran Akun"
    )
    university = models.ForeignKey(University, on_delete=models.CASCADE, related_name="studying_at", blank=True, null=True)
    faculty = models.ForeignKey(Faculty, on_delete=models.CASCADE, related_name="from_the_faculty", blank=True, null=True)
    study_program = models.ForeignKey(StudyProgram, on_delete=models.CASCADE, related_name="from_the_study_program", blank=True, null=True)
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="profile")
    nim = models.CharField(max_length=50, blank=True, null=True, verbose_name="NIM / ID Identitas")
    phone_number = models.CharField(max_length=20, blank=True, null=True, verbose_name="Nomor WhatsApp/HP")
    bio = models.TextField(max_length=500, blank=True, null=True, verbose_name="Bio / Deskripsi Singkat")
    avatar = models.ImageField(upload_to='avatars/', blank=True, null=True, verbose_name="Foto Profil")

    def __str__(self):
        return f"{self.user.username} ({self.get_role_display()})"

    @property
    def is_owner(self):
        return self.role == self.UserRole.PEMILIK

    @property
    def is_student(self):
        return self.role == self.UserRole.MAHASISWA

    @property
    def is_admin_role(self):
        return self.role == self.UserRole.ADMIN or self.user.is_staff

    @property
    def avatar_url(self):
        if self.avatar and hasattr(self.avatar, 'url'):
            try:
                return self.avatar.url
            except Exception:
                return None
        return None

class Cluster(models.Model):
    cluster = models.CharField(max_length=255)

class Kost(models.Model):
    class GenderType(models.TextChoices):
        CAMPUR = 'Campur'
        PUTRA = 'Putra'
        PUTRI = 'Putri'

    class KostStatus(models.TextChoices):
        DRAFT = 'draft', 'Draft'
        MENUNGGU = 'menunggu', 'Menunggu Verifikasi'
        REVISI = 'revisi', 'Perlu Revisi'
        DISETUJUI = 'disetujui', 'Disetujui / Aktif'
        DITOLAK = 'ditolak', 'Ditolak'
        NONAKTIF = 'nonaktif', 'Tidak Aktif'

    id = models.CharField(max_length=20, primary_key=True)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='owned_kosts',
        verbose_name="Pemilik Kost"
    )
    status = models.CharField(
        max_length=20,
        choices=KostStatus.choices,
        default=KostStatus.DISETUJUI,
        verbose_name="Status Verifikasi"
    )
    admin_notes = models.TextField(
        blank=True,
        null=True,
        verbose_name="Catatan Admin / Revisi"
    )
    cluster_id = models.ForeignKey(Cluster, on_delete=models.CASCADE, related_name='kost_list', null=True, blank=True)
    gender_type = models.CharField(
        max_length=10,
        choices=GenderType.choices,
        default=GenderType.CAMPUR
    )
    name = models.CharField(max_length=255)
    location = models.CharField(max_length=255)
    address_details = models.CharField(max_length=355)
    city = models.CharField(max_length=100, default='Jakarta Barat')
    district = models.CharField(max_length=100, default='Tanjung Duren')
    latitude = models.FloatField(null=True, blank=True, default=-6.1702)
    longitude = models.FloatField(null=True, blank=True, default=106.7825)
    location_notes = models.TextField(blank=True, default='Dekat halte busway, minimarket 24 jam, dan tempat makan.')
    price = models.IntegerField()
    deposit = models.IntegerField(default=0, verbose_name="Uang Jaminan / Deposit")
    room_size = models.CharField(max_length=50, default='3 x 4 m', verbose_name="Ukuran Kamar")
    room_available = models.IntegerField(default=2, verbose_name="Kamar Tersedia")
    room_total = models.IntegerField(default=6, verbose_name="Total Kamar")
    distance_to_campus_1 = models.IntegerField(help_text="Jarak ke Kampus 1 Tanjung Duren (meter)")
    distance_to_campus_2 = models.IntegerField(help_text="Jarak ke Kampus 2 Kedoya (meter)")
    rating = models.FloatField(default=4.7, verbose_name="Rating")
    description = models.TextField(blank=True, default='')
    rules = models.TextField(
        blank=True,
        default='Tidak boleh membawa hewan peliharaan\nJam malam pukul 23:00\nTamu lawan jenis di ruang tamu\nMenjaga kebersihan bersama'
    )

    @property
    def address(self):
        """Compatibility property for address lookup."""
        return self.address_details or self.location
    waiting_list = models.BooleanField(default=False)
    no_deposit_required = models.BooleanField(default=False)
    main_image = models.ImageField(upload_to='kost_photos/', blank=True, null=True, verbose_name="Foto Utama Kost")
    created_at = models.DateTimeField(auto_now_add=True, null=True)
    updated_at = models.DateTimeField(auto_now=True, null=True)

    def __str__(self):
        return f"{self.name} ({self.get_gender_type_display()}) - {self.get_status_display()}"

    @property
    def formatted_price(self):
        return f"Rp{self.price:,.0f}".replace(",", ".")

    @property
    def price_display(self):
        """Compatibility property for price display."""
        return self.formatted_price

    @property
    def formatted_deposit(self):
        return f"Rp{self.deposit:,.0f}".replace(",", ".")

    @property
    def rules_list(self):
        if not self.rules:
            return []
        return [r.strip() for r in self.rules.splitlines() if r.strip()]

    @property
    def facilities_pribadi(self):
        return [kf.facility for kf in self.kost_facilities.select_related('facility').filter(facility__category=Facility.Category.PRIBADI)]

    @property
    def facilities_umum(self):
        return [kf.facility for kf in self.kost_facilities.select_related('facility').filter(facility__category=Facility.Category.UMUM)]

    @property
    def all_facilities_list(self):
        return [kf.facility for kf in self.kost_facilities.select_related('facility').all()]

    @property
    def get_display_image(self):
        if self.main_image and hasattr(self.main_image, 'url'):
            try:
                return self.main_image.url
            except Exception:
                pass
        # Curated high-res editorial property photo fallback by ID
        fallbacks = [
            'https://images.unsplash.com/photo-1522708323590-d24dbb6b0267?auto=format&fit=crop&w=800&q=80',
            'https://images.unsplash.com/photo-1502672260266-1c1ef2d93688?auto=format&fit=crop&w=800&q=80',
            'https://images.unsplash.com/photo-1560448204-e02f11c3d0e2?auto=format&fit=crop&w=800&q=80',
            'https://images.unsplash.com/photo-1598928506311-c55ded91a20c?auto=format&fit=crop&w=800&q=80',
            'https://images.unsplash.com/photo-1586023492125-27b2c045efd7?auto=format&fit=crop&w=800&q=80',
            'https://images.unsplash.com/photo-1513694203232-719a280e022f?auto=format&fit=crop&w=800&q=80',
            'https://images.unsplash.com/photo-1554995207-c18c203602cb?auto=format&fit=crop&w=800&q=80',
            'https://images.unsplash.com/photo-1493809842364-78817add7ffb?auto=format&fit=crop&w=800&q=80',
        ]
        try:
            # Hash or numeric id index
            num = int(''.join(c for c in str(self.id) if c.isdigit()) or 1)
            return fallbacks[(num - 1) % len(fallbacks)]
        except Exception:
            return fallbacks[0]

    @property
    def status_badge_class(self):
        mapping = {
            self.KostStatus.DRAFT: 'badge-secondary',
            self.KostStatus.MENUNGGU: 'badge-warning',
            self.KostStatus.REVISI: 'badge-info',
            self.KostStatus.DISETUJUI: 'badge-success',
            self.KostStatus.DITOLAK: 'badge-danger',
            self.KostStatus.NONAKTIF: 'badge-dark',
        }
        return mapping.get(self.status, 'badge-light')

class Facility(models.Model):
    class Category(models.TextChoices):
        PRIBADI = 'pribadi', 'Fasilitas Kamar (Pribadi)'
        UMUM = 'umum', 'Fasilitas Bersama (Umum)'

    name = models.CharField(max_length=255)
    category = models.CharField(
        max_length=20,
        choices=Category.choices,
        default=Category.UMUM,
        verbose_name="Kelompok Fasilitas"
    )
    icon_class = models.CharField(
        max_length=100,
        blank=True,
        null=True,
        verbose_name="Class Icon FontAwesome",
        help_text="Contoh: fas fa-snowflake"
    )

    class Meta:
        verbose_name_plural = 'Facilities'
        ordering = ['category', 'name']

    def __str__(self):
        return f"{self.name} ({self.get_category_display()})"

    @property
    def icon(self):
        if self.icon_class:
            return self.icon_class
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
        name_lower = self.name.lower()
        for key, val in icon_map.items():
            if key in name_lower:
                return val
        return 'fas fa-check-circle'

class KostPromotion(models.Model):
    kost = models.ForeignKey(Kost, on_delete=models.CASCADE, related_name="promotions")
    discount_name = models.CharField(max_length=255)
    is_first_month_promo = models.BooleanField(default=False)
    first_month_discount = models.IntegerField(default=0, help_text='Potongan harga pada bulan pertama')
    other_promo_label = models.CharField(max_length=255, blank=True, null=True)
    has_long_term_promo = models.BooleanField(default=False)
    long_term_promo_detail = models.CharField(max_length=255, blank=True, null=True)
    long_term_savings_amount = models.IntegerField(default=0, help_text='Jumlah penghematan sewa jangka panjang')

    def __str__(self):
        return f'{self.kost.name} - {self.discount_name}'

class KostFacility(models.Model):
    kost = models.ForeignKey(Kost, on_delete=models.CASCADE, related_name="kost_facilities")
    facility = models.ForeignKey(Facility, on_delete=models.CASCADE, related_name="facility_kosts")

    class Meta:
        unique_together = ('kost', 'facility')
        verbose_name_plural = 'Kost Facilities'

    def __str__(self):
        return f"{self.kost.name} - {self.facility.name}"


class KostPhoto(models.Model):
    kost = models.ForeignKey(Kost, on_delete=models.CASCADE, related_name="photos")
    image = models.ImageField(upload_to='kost_photos/', verbose_name="File Foto")
    caption = models.CharField(max_length=255, blank=True, verbose_name="Keterangan Foto")
    is_primary = models.BooleanField(default=False, verbose_name="Foto Utama")
    order = models.PositiveIntegerField(default=0, verbose_name="Urutan")

    class Meta:
        ordering = ['order', 'id']
        verbose_name_plural = 'Kost Photos'

    def __str__(self):
        return f"Foto {self.kost.name} - {self.caption or self.id}"


class Favorite(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="user_favorites")
    kost = models.ForeignKey(Kost, on_delete=models.CASCADE, related_name="favorited_by")
    time_added = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('user', 'kost')

    def __str__(self):
        return f"{self.user.username} - {self.kost.name}"

class History(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="search_histories")
    university = models.ForeignKey(University, on_delete=models.CASCADE, related_name="histories")
    gender = models.CharField(max_length=10, choices=Kost.GenderType.choices, default=Kost.GenderType.CAMPUR)
    budget_limit = models.IntegerField()
    radius_limit = models.IntegerField()
    facility = models.JSONField()
    criteria_weight = models.JSONField()
    search_time = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name_plural = 'Histories'

    def __str__(self):
        return f'History {self.user.username} - {self.search_time}'

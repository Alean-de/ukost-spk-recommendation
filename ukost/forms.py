import re

from django import forms
from django.contrib.auth import authenticate, get_user_model, password_validation
from django.core.exceptions import ValidationError
from django.db import transaction

from .constants import PRIORITY_CRITERIA
from .models import Facility, Faculty, Kost, StudyProgram, University

User = get_user_model()

# NIM mahasiswa atau ID/username pemilik: huruf, angka, titik, strip, garis bawah.
# Tanpa spasi dan tanpa "@" agar tidak pernah tertukar dengan email saat login.
ACCOUNT_ID_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._-]{2,49}$')


def _split_full_name(full_name):
    parts = ' '.join((full_name or '').split()).split(' ', 1)
    return parts[0], (parts[1] if len(parts) > 1 else '')


def _clean_account_id(value, label):
    value = (value or '').strip()
    if not ACCOUNT_ID_RE.match(value):
        raise ValidationError(
            f'{label} hanya boleh berisi huruf, angka, titik, strip, atau garis bawah '
            '(3 sampai 50 karakter, tanpa spasi atau "@").'
        )
    return value


def _normalize_phone(raw):
    """Nomor WhatsApp Indonesia disimpan sebagai 08xxxxxxxxxx (+62 dan 62 diubah ke 0)."""
    cleaned = re.sub(r'[\s\-().]', '', raw or '')
    if cleaned.startswith('+62'):
        cleaned = '0' + cleaned[3:]
    elif cleaned.startswith('62'):
        cleaned = '0' + cleaned[2:]
    if not re.fullmatch(r'08\d{8,12}', cleaned):
        raise ValidationError('Nomor WhatsApp tidak valid. Contoh: 081234567890 atau +6281234567890.')
    return cleaned


def _clean_email(value):
    email = (value or '').strip().lower()
    if not email:
        raise ValidationError('Alamat email wajib diisi.')
    if User.objects.filter(email__iexact=email).exists():
        raise ValidationError('Alamat email ini sudah terdaftar pada akun lain.')
    return email


def _check_new_password(form, cleaned, password_field, confirm_field):
    """Cek kecocokan dan validasi password standar Django (AUTH_PASSWORD_VALIDATORS)."""
    p1 = cleaned.get(password_field)
    p2 = cleaned.get(confirm_field)
    if not p1 or not p2:
        return
    if p1 != p2:
        form.add_error(confirm_field, 'Konfirmasi kata sandi tidak cocok.')
        return
    first, last = _split_full_name(cleaned.get('full_name'))
    candidate = User(
        nim=cleaned.get('nim') or cleaned.get('username') or '',
        email=cleaned.get('email') or '',
        first_name=first,
        last_name=last,
    )
    try:
        password_validation.validate_password(p1, candidate)
    except ValidationError as exc:
        form.add_error(password_field, exc)


class StudentRegisterForm(forms.ModelForm):
    full_name = forms.CharField(
        label='Nama Lengkap',
        max_length=255,
        required=True,
        error_messages={'required': 'Nama lengkap wajib diisi.'},
        widget=forms.TextInput(
            attrs={
                'id': 'reg_nama',
                'placeholder': 'Nama Lengkap Sesuai KTM',
                'class': 'form-control',
                'autocomplete': 'name',
            }
        ),
    )
    nim = forms.CharField(
        label='NIM',
        max_length=50,
        required=True,
        error_messages={'required': 'NIM wajib diisi.'},
        widget=forms.TextInput(
            attrs={
                'id': 'reg_nim',
                'placeholder': 'Contoh: 412021000',
                'class': 'form-control',
                'autocomplete': 'off',
            }
        ),
    )
    university = forms.ModelChoiceField(
        queryset=University.objects.all(),
        required=True,
        empty_label='Pilih Kampus Utama Anda',
        error_messages={'required': 'Kampus utama wajib dipilih.'},
        widget=forms.Select(attrs={'id': 'reg_campus', 'class': 'form-control'}),
    )
    faculty = forms.ModelChoiceField(
        queryset=Faculty.objects.all(),
        required=True,
        empty_label='Pilih Fakultas Anda',
        error_messages={'required': 'Fakultas wajib dipilih.'},
        widget=forms.Select(attrs={'id': 'reg_fakultas', 'class': 'form-control'}),
    )
    study_program = forms.ModelChoiceField(
        queryset=StudyProgram.objects.all(),
        required=False,
        empty_label='Pilih Program Studi (Opsional)',
        widget=forms.Select(attrs={'id': 'reg_prodi', 'class': 'form-control'}),
    )
    email = forms.EmailField(
        label='Email',
        required=True,
        error_messages={'required': 'Alamat email wajib diisi.', 'invalid': 'Format alamat email tidak valid.'},
        widget=forms.EmailInput(
            attrs={
                'id': 'reg_email',
                'placeholder': 'Masukkan Email Civitas',
                'class': 'form-control',
                'autocomplete': 'email',
            }
        ),
    )
    password1 = forms.CharField(
        label='Kata Sandi',
        error_messages={'required': 'Kata sandi wajib diisi.'},
        widget=forms.PasswordInput(
            attrs={
                'id': 'reg_pass',
                'class': 'form-control',
                'placeholder': '\u2022\u2022\u2022\u2022\u2022\u2022\u2022\u2022',
                'autocomplete': 'new-password',
            }
        ),
    )
    password2 = forms.CharField(
        label='Konfirmasi Sandi',
        error_messages={'required': 'Konfirmasi kata sandi wajib diisi.'},
        widget=forms.PasswordInput(
            attrs={
                'id': 'reg_confirm',
                'class': 'form-control',
                'placeholder': '\u2022\u2022\u2022\u2022\u2022\u2022\u2022\u2022',
                'autocomplete': 'new-password',
            }
        ),
    )

    class Meta:
        model = User
        fields = ['nim', 'email', 'university', 'faculty', 'study_program']

    def clean_nim(self):
        nim = _clean_account_id(self.cleaned_data.get('nim'), 'NIM')
        if User.objects.filter(nim__iexact=nim).exists():
            raise ValidationError('NIM ini sudah terdaftar. Silakan masuk menggunakan akun tersebut.')
        return nim

    def clean_email(self):
        return _clean_email(self.cleaned_data.get('email'))

    def clean(self):
        cleaned = super().clean()

        faculty = cleaned.get('faculty')
        program = cleaned.get('study_program')
        if faculty and program and program.faculty_id != faculty.id:
            self.add_error('study_program', 'Program studi tidak termasuk dalam fakultas yang dipilih.')

        _check_new_password(self, cleaned, 'password1', 'password2')
        return cleaned

    def save(self, commit=True):
        user = super().save(commit=False)
        user.nim = self.cleaned_data['nim']
        user.email = self.cleaned_data['email']
        user.role = User.Role.MAHASISWA
        user.university = self.cleaned_data.get('university')
        user.faculty = self.cleaned_data.get('faculty')
        user.study_program = self.cleaned_data.get('study_program')
        user.first_name, user.last_name = _split_full_name(self.cleaned_data.get('full_name'))
        user.set_password(self.cleaned_data['password1'])

        if commit:
            with transaction.atomic():
                user.save()
        return user


class StudentLoginForm(forms.Form):
    """
    Login untuk semua peran. Identitas bisa NIM mahasiswa, username/ID pemilik atau admin
    (semuanya tersimpan di User.nim), atau email. NIM bersifat unik, jadi tidak perlu memilih kampus.
    """

    nim = forms.CharField(
        label='NIM / Username / Email',
        max_length=100,
        required=True,
        error_messages={'required': 'NIM, username, atau email wajib diisi.'},
        widget=forms.TextInput(
            attrs={
                'id': 'nim',
                'placeholder': 'Masukkan NIM, username, atau email',
                'class': 'form-control',
                'autocomplete': 'username',
            }
        ),
    )
    password = forms.CharField(
        label='Kata Sandi',
        required=True,
        error_messages={'required': 'Kata sandi wajib diisi.'},
        widget=forms.PasswordInput(
            attrs={
                'id': 'password',
                'placeholder': '\u2022\u2022\u2022\u2022\u2022\u2022\u2022\u2022',
                'class': 'form-control',
                'autocomplete': 'current-password',
            }
        ),
    )
    remember = forms.BooleanField(required=False)

    def __init__(self, *args, request=None, **kwargs):
        self.request = request
        super().__init__(*args, **kwargs)

    @staticmethod
    def _find_candidate(login_id):
        user = User.objects.filter(nim__iexact=login_id).order_by('pk').first()
        if user:
            return user
        if '@' in login_id:
            return User.objects.filter(email__iexact=login_id).order_by('pk').first()
        return None

    def clean(self):
        cleaned = super().clean()
        login_id = (cleaned.get('nim') or '').strip()
        password = cleaned.get('password')

        if not login_id or not password:
            return cleaned

        candidate = self._find_candidate(login_id)
        user = None
        if candidate:
            user = authenticate(self.request, nim=candidate.nim, password=password)
            # authenticate() mengembalikan None untuk akun nonaktif; bedakan dari password salah
            if user is None and not candidate.is_active and candidate.check_password(password):
                raise ValidationError('Akun ini sedang dinonaktifkan. Hubungi administrator.', code='inactive')

        if user is None:
            raise ValidationError('Kredensial login atau kata sandi tidak sesuai. Silakan periksa kembali.', code='invalid_login')

        cleaned['user'] = user
        return cleaned


class OwnerRegisterForm(forms.Form):
    """
    Registrasi pemilik kost. Tidak memerlukan NIM maupun kampus.
    `username` disimpan ke User.nim (USERNAME_FIELD) dan dipakai untuk login.
    """

    full_name = forms.CharField(
        label='Nama Lengkap Pemilik',
        max_length=255,
        required=True,
        error_messages={'required': 'Nama pemilik atau pengelola wajib diisi.'},
        widget=forms.TextInput(
            attrs={'class': 'form-control', 'placeholder': 'Nama Lengkap Pemilik / Pengelola', 'autocomplete': 'name'}
        ),
    )
    phone_number = forms.CharField(
        label='Nomor WhatsApp / HP',
        max_length=20,
        required=True,
        error_messages={'required': 'Nomor WhatsApp wajib diisi.'},
        widget=forms.TextInput(
            attrs={'class': 'form-control', 'placeholder': 'Contoh: 081234567890', 'autocomplete': 'tel'}
        ),
    )
    email = forms.EmailField(
        label='Alamat Email',
        required=True,
        error_messages={'required': 'Alamat email wajib diisi.', 'invalid': 'Format alamat email tidak valid.'},
        widget=forms.EmailInput(
            attrs={'class': 'form-control', 'placeholder': 'email@pemilik.com', 'autocomplete': 'email'}
        ),
    )
    username = forms.CharField(
        label='Username',
        max_length=50,
        required=True,
        error_messages={'required': 'Username wajib diisi.'},
        widget=forms.TextInput(
            attrs={'class': 'form-control', 'placeholder': 'Contoh: kost.griya.asri', 'autocomplete': 'username'}
        ),
    )
    password = forms.CharField(
        label='Kata Sandi',
        required=True,
        error_messages={'required': 'Kata sandi wajib diisi.'},
        widget=forms.PasswordInput(
            attrs={'class': 'form-control', 'placeholder': 'Minimal 8 karakter', 'autocomplete': 'new-password'}
        ),
    )
    confirm_password = forms.CharField(
        label='Konfirmasi Kata Sandi',
        required=True,
        error_messages={'required': 'Konfirmasi kata sandi wajib diisi.'},
        widget=forms.PasswordInput(
            attrs={'class': 'form-control', 'placeholder': 'Ulangi kata sandi', 'autocomplete': 'new-password'}
        ),
    )

    def clean_full_name(self):
        name = ' '.join((self.cleaned_data.get('full_name') or '').split())
        if len(name) < 2:
            raise ValidationError('Nama terlalu pendek (minimal 2 karakter).')
        return name

    def clean_phone_number(self):
        return _normalize_phone(self.cleaned_data.get('phone_number'))

    def clean_email(self):
        return _clean_email(self.cleaned_data.get('email'))

    def clean_username(self):
        username = _clean_account_id(self.cleaned_data.get('username'), 'Username')
        if User.objects.filter(nim__iexact=username).exists():
            raise ValidationError('Username ini sudah dipakai. Gunakan username lain.')
        return username

    def clean(self):
        cleaned = super().clean()
        _check_new_password(self, cleaned, 'password', 'confirm_password')
        return cleaned

    def save(self):
        data = self.cleaned_data
        first_name, last_name = _split_full_name(data['full_name'])

        with transaction.atomic():
            user = User.objects.create_user(
                nim=data['username'],
                email=data['email'],
                password=data['password'],
                first_name=first_name,
                last_name=last_name,
                role=User.Role.OWNER_KOST,
                phone_number=data['phone_number'],
            )
        return user


class KostListingForm(forms.ModelForm):
    facilities = forms.ModelMultipleChoiceField(
        queryset=Facility.objects.all(),
        widget=forms.CheckboxSelectMultiple(attrs={'class': 'custom-facility-checkbox'}),
        required=False,
        label='Fasilitas Kost',
    )

    class Meta:
        model = Kost
        fields = [
            'name',
            'gender_type',
            'price',
            'deposit',
            'room_size',
            'location',
            'address_details',
            'distance_to_campus_1',
            'distance_to_campus_2',
            'waiting_list',
        ]
        widgets = {
            'name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Contoh: Kost Griya Asri Kampus'}),
            'gender_type': forms.Select(attrs={'class': 'form-control'}),
            'price': forms.NumberInput(attrs={'class': 'form-control', 'placeholder': 'Harga per bulan (Rp)'}),
            'deposit': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'room_size': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.1', 'placeholder': 'Luas kamar (m2), misal: 12.0'}),
            'location': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Contoh: Tanjung Duren Utara'}),
            'address_details': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Nama jalan, nomor rumah, RT/RW'}),
            'distance_to_campus_1': forms.NumberInput(attrs={'class': 'form-control', 'placeholder': 'Jarak dalam meter ke Kampus 1'}),
            'distance_to_campus_2': forms.NumberInput(attrs={'class': 'form-control', 'placeholder': 'Jarak dalam meter ke Kampus 2'}),
            'waiting_list': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }


class PreferenceForm(forms.Form):
    ROOM_TYPE_CHOICES = [
        ('Semua', 'Semua'),
        ('Putra', 'Kost Putra'),
        ('Putri', 'Kost Putri'),
        ('Campur', 'Kost Campur'),
    ]

    university = forms.ModelChoiceField(
        queryset=University.objects.all(),
        required=True,
        empty_label='Pilih Kampus Utama Anda',
        widget=forms.Select(attrs={'class': 'form-control'}),
    )
    room_type = forms.ChoiceField(
        choices=ROOM_TYPE_CHOICES,
        required=False,
        initial='Semua',
        widget=forms.RadioSelect,
    )
    min_price = forms.IntegerField(
        required=True,
        initial=2000000,
        min_value=700000,
        max_value=3500000,
        widget=forms.NumberInput(
            attrs={
                'type': 'range',
                'id': 'priceSlider',
                'class': 'custom-range',
                'min': '700000',
                'max': '3500000',
                'step': '100000',
            }
        ),
    )
    max_distance = forms.FloatField(
        required=True,
        initial=3.0,
        min_value=0.5,
        max_value=8.0,
        widget=forms.NumberInput(
            attrs={
                'type': 'range',
                'id': 'distanceSlider',
                'class': 'custom-range',
                'min': '500',
                'max': '8000',
                'step': '500',
            }
        ),
    )
    facilities = forms.MultipleChoiceField(
        required=False,
        widget=forms.CheckboxSelectMultiple,
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for criteria in PRIORITY_CRITERIA:
            field_name = f"priority_{criteria['id']}"
            self.fields[field_name] = forms.IntegerField(
                min_value=1,
                max_value=5,
                initial=3,
                required=False,
            )
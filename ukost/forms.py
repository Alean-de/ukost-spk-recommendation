from django import forms
from django.db import transaction
from django.contrib.auth import authenticate
from django.contrib.auth.models import User
from django.contrib.auth.forms import UserCreationForm
from .models import Faculty, University, UserDetail, StudyProgram, Facility, Kost
from .constants import PRIORITY_CRITERIA

class StudentRegisterForm(UserCreationForm):
    full_name = forms.CharField(
        label='Nama Lengkap',
        max_length=255,
        required=True,
        widget=forms.TextInput(
            attrs={
                'id': 'reg_nama',
                'placeholder': 'Nama Lengkap Sesuai KTM',
                'class': 'form-control'
            }
        ),
    )

    nim = forms.CharField(
        label='NIM',
        max_length=20,
        required=True,
        widget=forms.TextInput(
            attrs={
                'id': 'reg_nim',
                'placeholder': 'Contoh: 412021000',
                'class': 'form-control'
            }
        ),
    )

    university = forms.ModelChoiceField(
        queryset=University.objects.all(),
        required=True,
        empty_label='Pilih Kampus Utama Anda',
        widget=forms.Select(attrs={'id': 'reg_campus', 'class': 'form-control'})
    )

    faculty = forms.ModelChoiceField(
        queryset=Faculty.objects.all(),
        required=True,
        empty_label='Pilih Fakultas Anda',
        widget=forms.Select(attrs={'id': 'reg_fakultas', 'class': 'form-control'})
    )

    study_program = forms.ModelChoiceField(
        queryset=StudyProgram.objects.all(),
        required=False,
        empty_label='Pilih Program Studi (Opsional)',
        widget=forms.Select(attrs={'id': 'reg_prodi', 'class': 'form-control'})
    )

    email = forms.EmailField(
        label='Email',
        required=True,
        widget=forms.EmailInput(
            attrs={
                'id': 'reg_email',
                'placeholder': 'Masukkan Email Civitas',
                'class': 'form-control'
            }
        )
    )

    password1 = forms.CharField(
        label='Kata Sandi',
        widget=forms.PasswordInput(
            attrs={
                'id': 'reg_pass',
                'class': 'form-control',
                'placeholder': '••••••••',
            }
        ),
    )
    password2 = forms.CharField(
        label='Konfirmasi Sandi',
        widget=forms.PasswordInput(
            attrs={
                'id': 'reg_confirm',
                'class': 'form-control',
                'placeholder': '••••••••',
            }
        ),
    )

    class Meta:
        model = User
        fields = ['email']

    def clean_nim(self):
        nim = self.cleaned_data.get('nim', '').strip()
        if not nim:
            raise forms.ValidationError('NIM wajib diisi.')
        if User.objects.filter(username=nim).exists() or UserDetail.objects.filter(nim=nim).exists():
            raise forms.ValidationError('NIM ini sudah terdaftar. Silakan masuk menggunakan akun tersebut.')
        return nim

    def clean_email(self):
        email = self.cleaned_data.get('email', '').strip()
        if not email:
            raise forms.ValidationError('Alamat email wajib diisi.')
        if User.objects.filter(email=email).exists():
            raise forms.ValidationError('Alamat email ini sudah terdaftar pada akun lain.')
        return email

    def save(self, commit=True):
        user = super().save(commit=False)
        user.username = self.cleaned_data['nim']
        user.email = self.cleaned_data['email']
        full_name = self.cleaned_data.get('full_name', '').strip()

        if full_name:
            name_parts = full_name.split(' ', 1)
            user.first_name = name_parts[0]
            user.last_name = (
                name_parts[1] if len(name_parts) > 1 else ''
            )

        if commit:
            with transaction.atomic():
                user.save() 
                UserDetail.objects.create(
                    user=user,
                    nim=self.cleaned_data['nim'],
                    university=self.cleaned_data['university'],
                    faculty=self.cleaned_data['faculty'],
                    study_program=self.cleaned_data.get('study_program')
                )

        return user

class StudentLoginForm(forms.Form):
    nim = forms.CharField(
        label='NIM / Username / Email',
        max_length=100,
        required=True,
        widget=forms.TextInput(
            attrs={
                'id': 'nim',
                'placeholder': 'Masukkan NIM, Username, atau Email',
                'class': 'form-control',
                'autocomplete': 'username',
            }
        )
    )
    
    university = forms.ModelChoiceField(
        queryset=University.objects.all(),
        required=False,
        empty_label='Pilih Kampus Utama (Opsional untuk Pemilik/Admin)',
        widget=forms.Select(attrs={'id': 'campus_select', 'class': 'form-control'})
    )

    password = forms.CharField(
        label='Kata Sandi',
        required=True,
        widget=forms.PasswordInput(
            attrs={
                'id': 'password',
                'placeholder': '••••••••',
                'class': 'form-control',
                'autocomplete': 'current-password',
            }
        )
    )

    def clean(self):
        cleaned_data = super().clean()
        login_id = cleaned_data.get('nim', '').strip()
        university = cleaned_data.get('university')
        password = cleaned_data.get('password')

        if not login_id or not password:
            return cleaned_data

        user = None

        # 1. Try finding by NIM & university (student path)
        if university:
            detail = UserDetail.objects.filter(nim=login_id, university=university).select_related('user').first()
            if detail and detail.user:
                auth_user = authenticate(username=detail.user.username, password=password)
                if auth_user:
                    user = auth_user

        # 2. Try direct username or email or NIM without university
        if not user:
            # Direct username
            auth_user = authenticate(username=login_id, password=password)
            if auth_user:
                user = auth_user

        # 3. Try finding user by email
        if not user:
            user_by_email = User.objects.filter(email__iexact=login_id).first()
            if user_by_email:
                auth_user = authenticate(username=user_by_email.username, password=password)
                if auth_user:
                    user = auth_user

        # 4. Try finding UserDetail by nim regardless of university
        if not user:
            detail_any = UserDetail.objects.filter(nim=login_id).select_related('user').first()
            if detail_any and detail_any.user:
                auth_user = authenticate(username=detail_any.user.username, password=password)
                if auth_user:
                    user = auth_user

        if user is None:
            raise forms.ValidationError('Kredensial login atau kata sandi tidak sesuai. Silakan periksa kembali.')
        if not user.is_active:
            raise forms.ValidationError('Akun ini sedang dinonaktifkan. Hubungi administrator.')

        cleaned_data['user'] = user
        return cleaned_data


class OwnerRegisterForm(forms.Form):
    full_name = forms.CharField(
        label='Nama Lengkap Pemilik',
        max_length=255,
        required=True,
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Nama Lengkap Pemilik / Pengelola'})
    )
    phone_number = forms.CharField(
        label='Nomor WhatsApp / HP',
        max_length=20,
        required=True,
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Contoh: 081234567890'})
    )
    email = forms.EmailField(
        label='Alamat Email',
        required=True,
        widget=forms.EmailInput(attrs={'class': 'form-control', 'placeholder': 'email@pemilik.com'})
    )
    username = forms.CharField(
        label='Username Akun',
        max_length=50,
        required=True,
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'username_kost'})
    )
    password = forms.CharField(
        label='Kata Sandi',
        required=True,
        widget=forms.PasswordInput(attrs={'class': 'form-control', 'placeholder': 'Minimal 8 karakter'})
    )
    confirm_password = forms.CharField(
        label='Konfirmasi Kata Sandi',
        required=True,
        widget=forms.PasswordInput(attrs={'class': 'form-control', 'placeholder': 'Ulangi kata sandi'})
    )

    def clean_email(self):
        email = self.cleaned_data.get('email', '').strip().lower()
        if User.objects.filter(email=email).exists():
            raise forms.ValidationError('Email ini sudah terdaftar.')
        return email

    def clean_username(self):
        username = self.cleaned_data.get('username', '').strip()
        if User.objects.filter(username=username).exists():
            raise forms.ValidationError('Username ini sudah dipakai. Gunakan username lain.')
        return username

    def clean(self):
        data = super().clean()
        p1 = data.get('password')
        p2 = data.get('confirm_password')
        if p1 and p2 and p1 != p2:
            raise forms.ValidationError('Konfirmasi kata sandi tidak cocok.')
        return data

    def save(self):
        data = self.cleaned_data
        name_parts = data['full_name'].strip().split(' ', 1)
        first_name = name_parts[0]
        last_name = name_parts[1] if len(name_parts) > 1 else ''

        user = User.objects.create_user(
            username=data['username'],
            email=data['email'],
            password=data['password'],
            first_name=first_name,
            last_name=last_name,
        )
        UserDetail.objects.create(
            user=user,
            role=UserDetail.UserRole.PEMILIK,
            phone_number=data['phone_number'],
            nim=f"OWNER-{user.id}"
        )
        return user


class KostListingForm(forms.ModelForm):
    facilities = forms.ModelMultipleChoiceField(
        queryset=Facility.objects.all(),
        widget=forms.CheckboxSelectMultiple(attrs={'class': 'custom-facility-checkbox'}),
        required=False,
        label="Fasilitas Kost"
    )

    class Meta:
        model = Kost
        fields = [
            'name', 'gender_type', 'price', 'deposit', 'room_size',
            'room_available', 'room_total', 'location', 'address_details',
            'city', 'district', 'latitude', 'longitude', 'location_notes',
            'distance_to_campus_1', 'distance_to_campus_2', 'description',
            'rules', 'waiting_list', 'no_deposit_required', 'main_image',
        ]
        widgets = {
            'name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Contoh: Kost Griya Asri Kampus'}),
            'gender_type': forms.Select(attrs={'class': 'form-control'}),
            'price': forms.NumberInput(attrs={'class': 'form-control', 'placeholder': 'Harga per bulan (Rp)'}),
            'deposit': forms.NumberInput(attrs={'class': 'form-control', 'placeholder': 'Uang jaminan / deposit (Rp)'}),
            'room_size': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Contoh: 3 x 4 m'}),
            'room_available': forms.NumberInput(attrs={'class': 'form-control', 'min': '0'}),
            'room_total': forms.NumberInput(attrs={'class': 'form-control', 'min': '1'}),
            'location': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Contoh: Tanjung Duren Utara'}),
            'address_details': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Nama jalan, nomor rumah, RT/RW'}),
            'city': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Contoh: Jakarta Barat'}),
            'district': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Contoh: Grogol Petamburan'}),
            'latitude': forms.NumberInput(attrs={'class': 'form-control', 'step': 'any', 'id': 'inputLat'}),
            'longitude': forms.NumberInput(attrs={'class': 'form-control', 'step': 'any', 'id': 'inputLng'}),
            'location_notes': forms.Textarea(attrs={'class': 'form-control', 'rows': 2, 'placeholder': 'Patokan, landmark terdekat, akses jalan'}),
            'distance_to_campus_1': forms.NumberInput(attrs={'class': 'form-control', 'placeholder': 'Jarak dalam meter ke Kampus 1 Tanjung Duren'}),
            'distance_to_campus_2': forms.NumberInput(attrs={'class': 'form-control', 'placeholder': 'Jarak dalam meter ke Kampus 2 Kedoya'}),
            'description': forms.Textarea(attrs={'class': 'form-control', 'rows': 4, 'placeholder': 'Deskripsikan keunggulan dan kenyamanan kost...'}),
            'rules': forms.Textarea(attrs={'class': 'form-control', 'rows': 3, 'placeholder': '1 aturan per baris...'}),
            'main_image': forms.FileInput(attrs={'class': 'form-control-file'}),
        }

class PreferenceForm(forms.Form):
    ROOM_TYPE_CHOICES = [
        ('Semua', 'Semua'),
        ('Putra', 'Kost Putra'),
        ('Putri', 'Kost Putri'),
        ('Campur', 'Kost Campur'),
    ]

    # Step 1: Kebutuhan Dasar
    university = forms.ModelChoiceField(
            queryset=University.objects.all(),
            required=True,
            empty_label='Pilih Kampus Utama Anda',
            widget=forms.Select(attrs={'class': 'form-control'})
        )
    room_type = forms.ChoiceField(
        choices=ROOM_TYPE_CHOICES,
        required=False,
        initial='Semua',
        widget=forms.RadioSelect
    )
    max_price = forms.IntegerField(
        required=True,
        initial=2000000,
        min_value=800000,
        max_value=3500000,
        widget=forms.NumberInput(attrs={
            'type': 'range',
            'id': 'priceSlider',
            'class': 'custom-range',
            'min': '800000',
            'max': '3500000',
            'step': '100000',
        })
    )
    max_distance = forms.FloatField(
        required=True,
        initial=3.0,
        min_value=0.5,
        max_value=8.0,
        widget=forms.NumberInput(attrs={
            'type': 'range',
            'id': 'distanceSlider',
            'class': 'custom-range',
            'min': '500',
            'max': '8000',
            'step': '500',
        })
    )

    # Step 2: Fasilitas
    facilities = forms.MultipleChoiceField(
        required=False,
        widget=forms.CheckboxSelectMultiple
    )

    # Step 3: Pembobotan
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

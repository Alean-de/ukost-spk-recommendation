from django.contrib.auth.models import User
from django.test import TestCase, Client
from django.urls import reverse

from ukost.models import (
    University, Kost, Facility, KostFacility, History,
)
from ukost.services import apply_hard_filters, calculate_topsis

PRIORITIES = {'harga': 3, 'jarak': 3, 'fasilitas': 3}


class BaseTestCase(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('tester', password='pass12345')
        self.client = Client()
        self.client.login(username='tester', password='pass12345')

        self.univ = University.objects.create(
            name='UKRIDA Kampus 1', location='Jakarta', address_detail='-'
        )
        self.wifi = Facility.objects.create(name='WiFi')
        self.ac = Facility.objects.create(name='AC')

        # Murah, dekat, punya WiFi + AC, putri
        self.kost_a = Kost.objects.create(
            id='K001', name='Kost A', gender_type='Putri',
            location='x', address_details='x',
            price=1000000, distance_to_campus_1=300, distance_to_campus_2=5000,
        )
        # Mahal, jauh, punya WiFi saja, putra
        self.kost_b = Kost.objects.create(
            id='K002', name='Kost B', gender_type='Putra',
            location='x', address_details='x',
            price=2000000, distance_to_campus_1=2000, distance_to_campus_2=300,
        )
        KostFacility.objects.create(kost=self.kost_a, facility=self.wifi)
        KostFacility.objects.create(kost=self.kost_a, facility=self.ac)
        KostFacility.objects.create(kost=self.kost_b, facility=self.wifi)


class HardFilterTests(BaseTestCase):
    def test_filter_gender(self):
        qs = apply_hard_filters(campus_id=self.univ.id, room_type='Putri')
        self.assertEqual([k.id for k in qs], ['K001'])

    def test_semua_tidak_memfilter_gender(self):
        qs = apply_hard_filters(campus_id=self.univ.id, room_type='Semua')
        self.assertEqual(qs.count(), 2)

    def test_filter_harga_minimal(self):
        qs = apply_hard_filters(campus_id=self.univ.id, min_price=1500000)
        self.assertEqual([k.id for k in qs], ['K002'])

    def test_filter_jarak_kampus_1(self):
        qs = apply_hard_filters(campus_id=1, max_distance=1000)
        self.assertEqual([k.id for k in qs], ['K001'])

    def test_filter_jarak_kampus_2(self):
        qs = apply_hard_filters(campus_id=2, max_distance=1000)
        self.assertEqual([k.id for k in qs], ['K002'])

    def test_fasilitas_wajib(self):
        qs = apply_hard_filters(
            campus_id=self.univ.id, mandatory_facilities=[self.ac.id]
        )
        self.assertEqual([k.id for k in qs], ['K001'])

    def test_semua_fasilitas_wajib_harus_terpenuhi(self):
        qs = apply_hard_filters(
            campus_id=self.univ.id,
            mandatory_facilities=[self.wifi.id, self.ac.id],
        )
        self.assertEqual([k.id for k in qs], ['K001'])


class TopsisTests(BaseTestCase):
    def test_kosong_mengembalikan_list_kosong(self):
        qs = Kost.objects.none()
        self.assertEqual(
            calculate_topsis(kost=qs, user_priorities=PRIORITIES, univ_id=1), []
        )

    def test_kost_lebih_murah_dan_dekat_ranking_1(self):
        results = calculate_topsis(
            kost=Kost.objects.all(), user_priorities=PRIORITIES, univ_id=1
        )
        self.assertEqual(results[0]['kost'].id, 'K001')
        self.assertEqual(results[0]['rank'], 1)
        self.assertGreater(results[0]['score'], results[1]['score'])

    def test_satu_kost_skornya_1(self):
        results = calculate_topsis(
            kost=Kost.objects.filter(id='K001'),
            user_priorities=PRIORITIES, univ_id=1,
        )
        self.assertEqual(results[0]['score'], 1.0)

    def test_key_hasil_lengkap(self):
        results = calculate_topsis(
            kost=Kost.objects.all(), user_priorities=PRIORITIES, univ_id=1
        )
        for key in ['kost', 'score', 'id', 'price', 'distance',
                    'room_type', 'scores', 'rank']:
            self.assertIn(key, results[0])

    def test_prioritas_mengubah_urutan(self):
        Kost.objects.create(
            id='K003', name='Kost C', gender_type='Putri',
            location='x', address_details='x',
            price=600000, distance_to_campus_1=3000, distance_to_campus_2=3000,
        )
        qs = Kost.objects.filter(id__in=['K001', 'K003'])

        harga_dominan = calculate_topsis(
            kost=qs,
            user_priorities={'harga': 5, 'jarak': 1, 'fasilitas': 1},
            univ_id=1,
        )
        jarak_dominan = calculate_topsis(
            kost=qs,
            user_priorities={'harga': 1, 'jarak': 5, 'fasilitas': 1},
            univ_id=1,
        )
        self.assertEqual(harga_dominan[0]['kost'].id, 'K003')  # murah menang
        self.assertEqual(jarak_dominan[0]['kost'].id, 'K001')  # dekat menang


class WizardSessionTests(BaseTestCase):
    def test_alur_wizard_lengkap(self):
        r1 = self.client.post(reverse('cari_kost'), {
            'campus': self.univ.id, 'room_type': 'Putri',
            'min_price': 1500000, 'max_distance': 1000,
        })
        self.assertRedirects(r1, reverse('fasilitas'))

        r2 = self.client.post(reverse('fasilitas'), {'facilities': [self.wifi.id]})
        self.assertRedirects(r2, reverse('prioritas'))

        r3 = self.client.post(reverse('prioritas'), {
            'priority_harga': 5, 'priority_jarak': 3, 'priority_fasilitas': 2,
        })
        self.assertRedirects(r3, reverse('rekomendasi'))

        prefs = self.client.session['search_prefs']
        self.assertEqual(prefs['room_type'], 'Putri')
        self.assertEqual(prefs['priorities']['harga'], 5)

        self.assertEqual(History.objects.filter(user=self.user).count(), 1)

        r4 = self.client.get(reverse('rekomendasi'))
        self.assertEqual(r4.status_code, 200)
        self.assertContains(r4, 'Kost A')
        self.assertNotContains(r4, 'Kost B')

    def test_rekomendasi_tanpa_session_redirect_ke_langkah_1(self):
        r = self.client.get(reverse('rekomendasi'))
        self.assertRedirects(r, reverse('cari_kost'))

    def test_fasilitas_tanpa_langkah_1_redirect(self):
        r = self.client.post(reverse('fasilitas'), {'facilities': [self.wifi.id]})
        self.assertRedirects(r, reverse('cari_kost'))

    def test_halaman_wizard_butuh_login(self):
        anon = Client()
        r = anon.get(reverse('cari_kost'))
        self.assertEqual(r.status_code, 302)
        self.assertIn('/login', r.url)


class ApiTests(BaseTestCase):
    def test_list_kost(self):
        r = self.client.get(reverse('api_kost_list'))
        self.assertEqual(r.status_code, 200)

    def test_detail_kost(self):
        r = self.client.get(reverse('api_kost_detail', kwargs={'kost_id': 'K001'}))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()['name'], 'Kost A')

    def test_detail_kost_tidak_ada_404(self):
        r = self.client.get(reverse('api_kost_detail', kwargs={'kost_id': 'XXX'}))
        self.assertEqual(r.status_code, 404)

    def test_rekomendasi_dan_riwayat_tersimpan(self):
        r = self.client.post(
            reverse('api_rekomendasi'),
            {
                'univ': self.univ.id, 'room_type': 'Putri',
                'min_price': 1500000, 'max_distance': 1000,
                'facilities': [self.wifi.id],
                'priorities': {'harga': 5, 'jarak': 3, 'fasilitas': 2},
            },
            content_type='application/json',
        )
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()['count'], 1)

        riwayat = self.client.get(reverse('api_riwayat'))
        self.assertEqual(riwayat.status_code, 200)
        self.assertEqual(len(riwayat.json()), 1)

    def test_rekomendasi_input_tidak_valid(self):
        r = self.client.post(
            reverse('api_rekomendasi'),
            {'room_type': 'Salah'},
            content_type='application/json',
        )
        self.assertEqual(r.status_code, 400)

    def test_api_butuh_login(self):
        anon = Client()
        r = anon.get(reverse('api_kost_list'))
        self.assertIn(r.status_code, (401, 403))


from django.core.files.uploadedfile import SimpleUploadedFile
from ukost.models import UserDetail, Faculty, StudyProgram

class ProfileManagementTests(BaseTestCase):
    def setUp(self):
        super().setUp()
        self.faculty = Faculty.objects.create(name='Fakultas Teknik')
        self.prodi = StudyProgram.objects.create(faculty=self.faculty, name='Informatika')
        self.detail = UserDetail.objects.create(
            user=self.user,
            nim='412021001',
            university=self.univ,
            faculty=self.faculty,
            study_program=self.prodi,
        )

    def test_profile_page_tabs_rendering(self):
        for tab in ['biodata', 'edit', 'security', 'favorit', 'riwayat']:
            response = self.client.get(f'/profil/?tab={tab}')
            self.assertEqual(response.status_code, 200)
            self.assertTemplateUsed(response, 'profile/index.html')

    def test_update_profile_success(self):
        response = self.client.post('/profil/?tab=edit', {
            'action': 'update_profile',
            'full_name': 'Jonathan Agustinus',
            'username': 'jonathan_agus',
            'email': 'jonathan@civitas.ukrida.ac.id',
            'phone_number': '081234567890',
            'bio': 'Mahasiswa Informatika UKRIDA angkatan 2021.',
            'university': self.univ.id,
            'faculty': self.faculty.id,
            'study_program': self.prodi.id,
        }, follow=True)

        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.detail.refresh_from_db()

        self.assertEqual(self.user.first_name, 'Jonathan')
        self.assertEqual(self.user.last_name, 'Agustinus')
        self.assertEqual(self.user.username, 'jonathan_agus')
        self.assertEqual(self.user.email, 'jonathan@civitas.ukrida.ac.id')
        self.assertEqual(self.detail.phone_number, '081234567890')
        self.assertEqual(self.detail.bio, 'Mahasiswa Informatika UKRIDA angkatan 2021.')

    def test_update_profile_duplicate_username_fails(self):
        User.objects.create_user(username='other_user', password='password123')
        response = self.client.post('/profil/?tab=edit', {
            'action': 'update_profile',
            'full_name': 'Jonathan',
            'username': 'other_user',
            'email': 'valid@civitas.ukrida.ac.id',
        }, follow=True)

        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertNotEqual(self.user.username, 'other_user')

    def test_update_profile_invalid_email_fails(self):
        response = self.client.post('/profil/?tab=edit', {
            'action': 'update_profile',
            'full_name': 'Jonathan',
            'username': 'tester',
            'email': 'invalid-email-format',
        }, follow=True)

        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertNotEqual(self.user.email, 'invalid-email-format')

    def test_change_password_success(self):
        response = self.client.post('/profil/?tab=security', {
            'action': 'change_password',
            'old_password': 'pass12345',
            'new_password': 'NewPassword2026!',
            'confirm_password': 'NewPassword2026!',
        }, follow=True)

        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password('NewPassword2026!'))

    def test_change_password_wrong_current_password(self):
        response = self.client.post('/profil/?tab=security', {
            'action': 'change_password',
            'old_password': 'WrongPassword!',
            'new_password': 'NewPassword2026!',
            'confirm_password': 'NewPassword2026!',
        }, follow=True)

        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password('pass12345'))

    def test_change_password_too_short(self):
        response = self.client.post('/profil/?tab=security', {
            'action': 'change_password',
            'old_password': 'pass12345',
            'new_password': 'short1',
            'confirm_password': 'short1',
        }, follow=True)

        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password('pass12345'))

    def test_change_password_mismatch(self):
        response = self.client.post('/profil/?tab=security', {
            'action': 'change_password',
            'old_password': 'pass12345',
            'new_password': 'NewPassword2026!',
            'confirm_password': 'DifferentPassword2026!',
        }, follow=True)

        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password('pass12345'))

    def test_avatar_upload_and_delete(self):
        # 1x1 GIF dummy image
        tiny_gif = (
            b'\x47\x49\x46\x38\x39\x61\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00'
            b'\xff\xff\xff\x21\xf9\x04\x01\x00\x00\x00\x00\x2c\x00\x00\x00\x00'
            b'\x01\x00\x01\x00\x00\x02\x02\x44\x01\x00\x3b'
        )
        avatar = SimpleUploadedFile('my_avatar.gif', tiny_gif, content_type='image/gif')

        # Upload avatar
        upload_resp = self.client.post('/profil/?tab=edit', {
            'action': 'update_avatar',
            'avatar': avatar,
        }, follow=True)
        self.assertEqual(upload_resp.status_code, 200)

        self.detail.refresh_from_db()
        self.assertTrue(bool(self.detail.avatar))

        # Delete avatar
        delete_resp = self.client.post('/profil/?tab=edit', {
            'action': 'delete_avatar',
        }, follow=True)
        self.assertEqual(delete_resp.status_code, 200)

        self.detail.refresh_from_db()
        self.assertFalse(bool(self.detail.avatar))


class OwnerAndAdminFlowTests(BaseTestCase):
    def setUp(self):
        super().setUp()
        # Owner User
        self.owner_user = User.objects.create_user(username='pemilik_budi', password='password123', first_name='Budi', last_name='Santoso')
        self.owner_detail = UserDetail.objects.create(
            user=self.owner_user,
            role=UserDetail.UserRole.PEMILIK,
            phone_number='081299887766',
            nim='OWNER-BUDI'
        )

        # Admin Staff User
        self.admin_user = User.objects.create_user(username='admin_web', password='adminpass123', is_staff=True)
        self.admin_detail = UserDetail.objects.create(
            user=self.admin_user,
            role=UserDetail.UserRole.ADMIN,
            nim='ADMIN-001'
        )

        self.owner_client = Client()
        self.owner_client.login(username='pemilik_budi', password='password123')

        self.admin_client = Client()
        self.admin_client.login(username='admin_web', password='adminpass123')

    def test_owner_dashboard_denied_for_students(self):
        # self.client is logged in as regular student 'tester'
        res = self.client.get('/owner/', follow=True)
        self.assertIn(res.status_code, (200, 302))
        self.assertNotEqual(res.resolver_match.url_name, 'owner_dashboard')

    def test_owner_dashboard_allowed_for_owner(self):
        res = self.owner_client.get('/owner/')
        self.assertEqual(res.status_code, 200)
        self.assertTemplateUsed(res, 'owner/dashboard.html')

    def test_owner_create_kost(self):
        res = self.owner_client.post('/owner/kost/tambah/', {
            'name': 'Kost Melati Owner',
            'gender_type': 'Putri',
            'price': 1600000,
            'deposit': 500000,
            'room_size': '3.5 x 4 m',
            'room_available': 3,
            'room_total': 8,
            'location': 'Tanjung Duren',
            'address_details': 'Jl. Apel Manis No. 22',
            'city': 'Jakarta Barat',
            'district': 'Tanjung Duren Utara',
            'latitude': -6.1688,
            'longitude': 106.7830,
            'distance_to_campus_1': 600,
            'distance_to_campus_2': 3100,
            'facilities': [self.wifi.id, self.ac.id],
            'submit_action': 'publish',
        }, follow=True)

        self.assertEqual(res.status_code, 200)
        created_kost = Kost.objects.filter(name='Kost Melati Owner').first()
        self.assertIsNotNone(created_kost)
        self.assertEqual(created_kost.owner, self.owner_user)
        self.assertEqual(created_kost.status, Kost.KostStatus.MENUNGGU)

    def test_admin_moderasi_approve_kost(self):
        new_kost = Kost.objects.create(
            id='K_REV_TEST',
            name='Kost Menunggu Test',
            owner=self.owner_user,
            status=Kost.KostStatus.MENUNGGU,
            price=1200000,
            distance_to_campus_1=700,
            distance_to_campus_2=3000,
        )

        res = self.admin_client.post(f'/admin-moderasi/{new_kost.id}/review/', {
            'action': 'approve',
            'owner_notes': 'Data dan sertifikat kepemilikan terverifikasi.',
        }, follow=True)

        self.assertEqual(res.status_code, 200)
        new_kost.refresh_from_db()
        self.assertEqual(new_kost.status, Kost.KostStatus.DISETUJUI)

    def test_admin_moderasi_revision_kost(self):
        new_kost = Kost.objects.create(
            id='K_REV_TEST2',
            name='Kost Perlu Revisi',
            owner=self.owner_user,
            status=Kost.KostStatus.MENUNGGU,
            price=1400000,
            distance_to_campus_1=900,
            distance_to_campus_2=3200,
        )

        res = self.admin_client.post(f'/admin-moderasi/{new_kost.id}/review/', {
            'action': 'revision',
            'owner_notes': 'Foto kamar mandi belum jelas, mohon perbarui.',
        }, follow=True)

        self.assertEqual(res.status_code, 200)
        new_kost.refresh_from_db()
        self.assertEqual(new_kost.status, Kost.KostStatus.REVISI)
        self.assertIn('Foto kamar mandi', new_kost.admin_notes)

    def test_browse_kost_filters_and_views(self):
        # Test browse view rendering
        res_grid = self.client.get('/cari-kost/eksplorasi/?view=grid')
        self.assertEqual(res_grid.status_code, 200)
        self.assertTemplateUsed(res_grid, 'search/browse.html')

        res_list = self.client.get('/cari-kost/eksplorasi/?view=list&room_type=Putri')
        self.assertEqual(res_list.status_code, 200)
        self.assertTemplateUsed(res_list, 'search/browse.html')

    def test_facilities_categorization(self):
        pribadi = Facility.objects.create(name='TV Pribadi', category=Facility.Category.PRIBADI)
        umum = Facility.objects.create(name='CCTV 24 Jam', category=Facility.Category.UMUM)

        self.assertEqual(pribadi.category, 'pribadi')
        self.assertEqual(umum.category, 'umum')


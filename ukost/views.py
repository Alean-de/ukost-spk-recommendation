import json
import logging
import re
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model, login, logout, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_http_methods
from django.core.paginator import Paginator

from .admin_moderasi_views import admin_moderasi_list, admin_moderasi_review
from .constants import PRIORITY_CRITERIA
from .forms import KostListingForm, OwnerRegisterForm, StudentLoginForm, StudentRegisterForm
from .mock_data import (
    MOCK_HISTORY,
    MOCK_KOST_DATA,
    get_all_kost,
    get_kost_by_id,
    get_kost_for_landing,
    get_recommended_kost,
)
from .models import (
    Facility,
    Faculty,
    Favorite,
    History,
    Kost,
    StudyProgram,
    University,
)
from .owner_views import (
    owner_dashboard,
    owner_kost_create,
    owner_kost_delete,
    owner_kost_edit,
    owner_kost_list,
    owner_kost_toggle_status,
)
from .services import apply_hard_filters, calculate_topsis

User = get_user_model()
logger = logging.getLogger(__name__)

# Lama sesi saat "Ingat sesi login saya" dicentang; tanpa centang sesi berakhir saat browser ditutup
REMEMBER_ME_SECONDS = getattr(settings, 'SESSION_COOKIE_AGE', 60 * 60 * 24 * 14)


def _is_owner(user):
    return bool(getattr(user, 'is_owner', False))


def _is_admin_role(user):
    return bool(getattr(user, 'is_admin_role', False))


def _role_home_url(user):
    """Nama URL tujuan setelah login, sesuai peran."""
    if _is_owner(user):
        return 'owner_dashboard'
    if _is_admin_role(user):
        return 'admin_moderasi_list'
    return 'home'


def _safe_next_url(request):
    """Parameter `next` yang aman: satu host dan bukan halaman auth (hindari open redirect dan loop logout)."""
    candidate = (request.POST.get('next') or request.GET.get('next') or '').strip()
    if not candidate:
        return ''
    if not url_has_allowed_host_and_scheme(
        candidate, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return ''
    path = candidate.split('?', 1)[0].split('#', 1)[0]
    if path in {reverse('login'), reverse('register'), reverse('logout')}:
        return ''
    return candidate


def _build_session_user(user):
    return {
        'name': user.get_full_name() or user.nim,
        'nim': user.nim,
        'email': user.email,
        'campus': user.university.name if user.university else 'UKRIDA',
        'faculty': user.faculty.name if user.faculty else '',
        'study_program': user.study_program.name if user.study_program else '',
        'avatar_url': getattr(user, 'avatar_url', '') or None,
        'phone': user.phone_number or '',
        'bio': '',
        'role': user.role,
    }


def _first_form_error(form):
    non_field = form.non_field_errors()
    if non_field:
        return non_field[0]
    for errors in form.errors.values():
        if errors:
            return errors[0]
    return None


def _flash_form_errors(request, form):
    """Tampilkan tiap pesan error form sekali saja sebagai message."""
    seen = set()
    for errors in form.errors.values():
        for err in errors:
            if err not in seen:
                seen.add(err)
                messages.error(request, err)


# ---------------------------------------------------------------------------
# Struktur request.session untuk Bandingkan dan Rekomendasi
#
#   compare_ids       -> ['12', '45']  daftar bandingkan (maks. COMPARE_MAX), urut penambahan
#   topsis_results    -> hasil TOPSIS dari pencarian aktif di sesi ini (diisi rekomendasi_view)
#   facility_history  -> pilihan fasilitas terakhir; tidak ikut terhapus saat pencarian baru
#   search_prefs      -> preferensi pencarian yang sedang diisi di wizard (sudah ada)
#
# Sesi baru (login ulang atau logout) otomatis kosong, jadi skor SPK tidak bocor ke sesi lain.
# Riwayat pilihan fasilitas lintas sesi dibaca dari tabel History.
# ---------------------------------------------------------------------------
COMPARE_SESSION_KEY = 'compare_ids'
TOPSIS_SESSION_KEY = 'topsis_results'
FACILITY_HISTORY_SESSION_KEY = 'facility_history'
COMPARE_MAX = 3
RECOMMENDATION_LIMIT = 5  # jumlah kost teratas yang ditampilkan di halaman Rekomendasi
TOPSIS_SESSION_LIMIT = 100  # batasi ukuran session; kost di luar peringkat ini tidak punya skor


def _digits_only(values):
    """Daftar string angka unik dengan urutan asli."""
    out = []
    for value in values or []:
        text = str(value).strip()
        if text.isdigit() and text not in out:
            out.append(text)
    return out


def _wa_number(phone):
    """Nomor WhatsApp format internasional untuk wa.me: 0812... atau 812... menjadi 62812..."""
    digits = re.sub(r'\D', '', phone or '')
    if not digits:
        return ''
    if digits.startswith('0'):
        return '62' + digits[1:]
    if digits.startswith('8'):
        return '62' + digits
    return digits


def _to_int(value):
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def _get_compare_ids(request):
    raw = request.session.get(COMPARE_SESSION_KEY, [])
    if not isinstance(raw, list):
        raw = []
    ids = []
    for value in raw:
        text = str(value).strip()
        if text and text not in ids:
            ids.append(text)
    return ids[:COMPARE_MAX]


def _set_compare_ids(request, ids):
    request.session[COMPARE_SESSION_KEY] = list(ids)[:COMPARE_MAX]
    request.session.modified = True


def _compare_state(request):
    """Dipakai template untuk mengisi badge dan tombol bandingkan tanpa menunggu request API."""
    return {'ids': _get_compare_ids(request), 'max': COMPARE_MAX}


def _compare_payload(request, **extra):
    ids = _get_compare_ids(request)
    payload = {'status': 'success', 'ids': ids, 'count': len(ids), 'max': COMPARE_MAX}
    payload.update(extra)
    return payload


def _kost_exists(kost_id):
    try:
        if Kost.objects.filter(id=kost_id).exists():
            return True
    except (ValueError, TypeError):
        pass  # ID bukan angka: mungkin data contoh (mock)
    try:
        return bool(get_kost_by_id(kost_id))  # data contoh (mock) saat database kosong
    except Exception:
        return False


def _kost_name(kost_id):
    try:
        name = Kost.objects.filter(id=kost_id).values_list('name', flat=True).first()
    except (ValueError, TypeError):
        name = None
    if name:
        return name
    try:
        mock = get_kost_by_id(kost_id)
        return (mock or {}).get('name') or 'Kost'
    except Exception:
        return 'Kost'


def _pct(value):
    try:
        return int(round(float(value)))
    except (TypeError, ValueError):
        return 0


def _store_topsis_results(request, results, campus_id):
    """Simpan skor TOPSIS pencarian yang sedang aktif (menimpa hasil sebelumnya di sesi ini)."""
    items = {}
    for rank, item in enumerate(list(results)[:TOPSIS_SESSION_LIMIT], start=1):
        scores = item.get('scores') if isinstance(item.get('scores'), dict) else {}
        items[str(item['kost'].id)] = {
            'score': _pct(float(item['score']) * 100),  # skor TOPSIS bernilai 0 sampai 1
            'rank': rank,
            'harga': _pct(scores.get('harga')),
            'jarak': _pct(scores.get('jarak')),
            'fasilitas': _pct(scores.get('fasilitas')),
        }
    request.session[TOPSIS_SESSION_KEY] = {
        'computed_at': timezone.now().isoformat(),
        'campus': str(campus_id),
        'total': len(results),
        'items': items,
    }
    request.session.modified = True


def _load_topsis_results(request):
    """Hasil TOPSIS sesi ini, atau None kalau belum ada pencarian yang selesai dihitung."""
    data = request.session.get(TOPSIS_SESSION_KEY)
    if not isinstance(data, dict) or not isinstance(data.get('items'), dict) or not data['items']:
        return None
    return data


def _facility_items(ids):
    """[{'id': 3, 'name': 'AC'}] sesuai urutan ids; fasilitas yang sudah dihapus dilewati."""
    wanted = [int(i) for i in _digits_only(ids)]
    if not wanted:
        return []
    by_id = Facility.objects.in_bulk(wanted)
    return [{'id': i, 'name': by_id[i].name} for i in wanted if i in by_id]


def _remember_facility_filter(request, facility_ids):
    ids = _digits_only(facility_ids)
    if not ids:
        return  # pilihan kosong tidak menimpa pilihan sebelumnya
    request.session[FACILITY_HISTORY_SESSION_KEY] = {
        'ids': ids,
        'saved_at': timezone.now().isoformat(),
    }
    request.session.modified = True


def _resolve_facility_filter(request):
    """
    Fasilitas yang dibandingkan, berurutan dari yang paling relevan:
      1. 'current'  : pilihan di pencarian yang sedang berjalan (search_prefs)
      2. 'previous' : pilihan terakhir di sesi ini, lalu pencarian terakhir di tabel History
      3. 'none'     : belum pernah memilih (template memakai fasilitas kost yang dibandingkan)
    """
    prefs = request.session.get('search_prefs') or {}
    items = _facility_items(prefs.get('facilities'))
    if items:
        return {'source': 'current', 'items': items}

    remembered = request.session.get(FACILITY_HISTORY_SESSION_KEY)
    items = _facility_items(remembered.get('ids') if isinstance(remembered, dict) else None)
    if items:
        return {'source': 'previous', 'items': items}

    for entry in History.objects.filter(user=request.user).order_by('-id')[:20]:
        items = _facility_items(entry.facility if isinstance(entry.facility, list) else None)
        if items:
            return {'source': 'previous', 'items': items}

    return {'source': 'none', 'items': []}


def login_view(request):
    next_url = _safe_next_url(request)

    if request.user.is_authenticated:
        return redirect(next_url or _role_home_url(request.user))

    error = None
    if request.method == 'POST':
        form = StudentLoginForm(request.POST, request=request)
        if form.is_valid():
            user = form.cleaned_data['user']
            login(request, user)
            request.session['user'] = _build_session_user(user)

            # "Ingat sesi login saya": sesi panjang jika dicentang, selain itu berakhir saat browser ditutup
            request.session.set_expiry(REMEMBER_ME_SECONDS if form.cleaned_data.get('remember') else 0)
            request.session.modified = True

            if _is_owner(user):
                messages.success(request, f'Selamat datang kembali di Dashboard Pemilik, {user.first_name or user.nim}!')
            elif _is_admin_role(user):
                messages.success(request, f'Selamat datang di Portal Administrasi U-Kost, {user.nim}!')

            return redirect(next_url or _role_home_url(user))

        error = _first_form_error(form) or 'NIM, kampus, atau kata sandi yang dimasukkan tidak sesuai.'
    else:
        form = StudentLoginForm(request=request)

    return render(request, 'auth/login.html', {'form': form, 'error': error, 'next': next_url})


def register_view(request):
    # Tab aktif: ?role=pemilik membuka tab pemilik kost, selain itu mahasiswa
    reg_role = 'pemilik' if request.GET.get('role') == 'pemilik' else 'mahasiswa'

    if request.user.is_authenticated:
        if _is_owner(request.user):
            return redirect('owner_dashboard')
        if reg_role == 'pemilik':
            # Pengguna yang sedang masuk ingin mendaftar sebagai pemilik: akhiri sesi lalu buka tab pemilik
            logout(request)
            return redirect(f"{reverse('register')}?role=pemilik")
        return redirect(_role_home_url(request.user))

    student_form = StudentRegisterForm()
    owner_form = OwnerRegisterForm()

    if request.method == 'POST':
        reg_role = 'pemilik' if request.POST.get('register_role') == 'pemilik' else 'mahasiswa'

        if reg_role == 'pemilik':
            owner_form = OwnerRegisterForm(request.POST)
            active_form = owner_form
            success_message = 'Registrasi akun pemilik berhasil! Silakan masuk untuk mulai menambahkan listing kost Anda.'
        else:
            student_form = StudentRegisterForm(request.POST)
            active_form = student_form
            success_message = 'Registrasi berhasil! Akun mahasiswa Anda telah dibuat. Silakan masuk.'

        if active_form.is_valid():
            try:
                active_form.save()
            except IntegrityError:
                # Dua pendaftaran dengan NIM/ID atau email sama pada saat bersamaan
                messages.error(request, 'NIM/username atau email ini baru saja didaftarkan. Gunakan data lain atau masuk.')
            except Exception:
                logger.exception('Registrasi gagal (%s)', reg_role)
                messages.error(request, 'Terjadi kendala saat pendaftaran. Silakan coba lagi beberapa saat lagi.')
            else:
                messages.success(request, success_message)
                return redirect('login')
        else:
            _flash_form_errors(request, active_form)

    return render(request, 'auth/register.html', {
        'form': student_form,
        'student_form': student_form,
        'owner_form': owner_form,
        'reg_role': reg_role,
    })


@require_http_methods(['GET', 'POST'])
def logout_view(request):
    # Tanpa @login_required: sesi yang sudah habis tidak boleh memantulkan ke /login/?next=/logout/
    was_authenticated = request.user.is_authenticated
    logout(request)  # flush sesi: compare_ids, topsis_results, search_prefs, dan facility_history ikut bersih
    if was_authenticated:
        messages.info(request, 'Anda telah berhasil keluar dari akun U Kost. Silakan masuk kembali.')
    return redirect('login')


@login_required
def home_view(request):
    verified_kosts = Kost.objects.prefetch_related('kost_facilities__facility').order_by('id')[:8]
    campuses = University.objects.all()
    preview_kost = get_kost_for_landing()
    total_kost_count = Kost.objects.count()
    total_room_count = total_kost_count

    context = {
        'preview_kost': preview_kost,
        'verified_kosts': verified_kosts,
        'campuses': campuses,
        'total_kost_count': total_kost_count,
        'total_room_count': total_room_count,
        'user': request.session.get('user', _build_session_user(request.user)),
    }
    return render(request, 'home/index.html', context)


@login_required
def cari_kost_view(request):
    if request.method == 'POST':
        request.session['search_prefs'] = {
            'campus': request.POST.get('campus'),
            'room_type': request.POST.get('room_type', 'Semua'),
            'min_price': request.POST.get('min_price'),
            'max_distance': request.POST.get('max_distance'),
        }
        return redirect('fasilitas')
    campuses = University.objects.all()
    return render(request, 'search/preference.html', {'campus_data': campuses, 'step': 1})


@login_required
def fasilitas_view(request):
    if request.method == 'POST':
        prefs = request.session.get('search_prefs')
        if not prefs:
            return redirect('cari_kost')
        prefs['facilities'] = request.POST.getlist('facilities')
        request.session['search_prefs'] = prefs
        _remember_facility_filter(request, prefs['facilities'])
        return redirect('prioritas')

    facilities = Facility.objects.all()
    facilities_pribadi = Facility.objects.filter(facility_type=Facility.FacilityType.KAMAR)
    facilities_umum = Facility.objects.filter(facility_type=Facility.FacilityType.UMUM)
    facilities_keamanan = Facility.objects.filter(facility_type=Facility.FacilityType.KEAMANAN)
    context = {
        'facilities': facilities,
        'facilities_pribadi': facilities_pribadi,
        'facilities_umum': facilities_umum,
        'facilities_keamanan': facilities_keamanan,
        'step': 2,
    }
    return render(request, 'search/fasilitas.html', context)


@login_required
def prioritas_view(request):
    if request.method == 'POST':
        prefs = request.session.get('search_prefs')
        if not prefs:
            return redirect('cari_kost')

        priorities = {
            crit['id']: int(request.POST.get(f"priority_{crit['id']}", 3))
            for crit in PRIORITY_CRITERIA
        }
        prefs['priorities'] = priorities
        request.session['search_prefs'] = prefs

        History.objects.create(
            user=request.user,
            university_id=prefs.get('campus'),
            gender=prefs.get('room_type', 'Semua'),
            budget_limit=int(prefs.get('min_price') or 0),
            radius_limit=int(float(prefs.get('max_distance') or 0)),
            facility=prefs.get('facilities', []),
            criteria_weight=priorities,
        )
        return redirect('rekomendasi')
    return render(request, 'search/prioritas.html', {'criteria': PRIORITY_CRITERIA, 'step': 3})


def format_recommendation(topsis_items):
    output = []
    for item in topsis_items:
        kost_obj = item['kost']
        output.append({
            'id': kost_obj.id,
            'name': kost_obj.name,
            'price': kost_obj.price,
            'score': item['score'],
            'rank': item['rank'],
            'scores': item['scores'],
            'price_display': item['price_display'],
            'distance': item['distance'],
            'room_type': kost_obj.gender_type,
            'kost': {
                'id': kost_obj.id,
                'name': kost_obj.name,
                'address_details': kost_obj.address_details,
            },
        })
    return output


@login_required
def rekomendasi_view(request):
    prefs = request.session.get('search_prefs')
    if not prefs or 'priorities' not in prefs:
        return redirect('cari_kost')

    campus_id = prefs.get('campus', '1')
    campus = University.objects.filter(id=campus_id).first() or University.objects.first()
    room_type = prefs.get('room_type', 'Semua')
    min_price = prefs.get('min_price')
    max_distance = prefs.get('max_distance')
    mandatory = [int(f) for f in prefs.get('facilities', []) if str(f).isdigit()]

    user_priorities = {
        crit['id']: int(prefs.get('priorities', {}).get(crit['id'], 3))
        for crit in PRIORITY_CRITERIA
    }

    filtered_kosts = apply_hard_filters(
        campus_id=campus_id,
        room_type=room_type,
        min_price=min_price,
        max_distance=max_distance,
        mandatory_facilities=mandatory,
    )

    is_fallback = False
    fallback_reason = ''

    if not filtered_kosts.exists() and mandatory:
        filtered_kosts = apply_hard_filters(
            campus_id=campus_id,
            room_type=room_type,
            min_price=min_price,
            max_distance=max_distance,
            mandatory_facilities=[],
        )
        is_fallback = True
        fallback_reason = 'Kriteria fasilitas wajib telah dilonggarkan agar sistem SPK dapat menghitung alternatif hunian terbaik untuk Anda.'

    if not filtered_kosts.exists():
        qs = Kost.objects.all()
        if room_type and room_type not in ('Semua', 'Campur/Bebas'):
            room_qs = qs.filter(gender_type=room_type)
            if room_qs.exists():
                qs = room_qs
        filtered_kosts = qs
        is_fallback = True
        fallback_reason = 'Rentang jarak & anggaran disesuaikan secara dinamis agar seluruh pilihan kost berkualitas di sekitar UKRIDA tetap dapat diperingkatkan.'

    results = calculate_topsis(
        kost=filtered_kosts,
        user_priorities=user_priorities,
        univ_id=campus_id,
        selected_facility_ids=mandatory,
    )

    # Tandai kost yang sudah masuk favorit agar ikon hati langsung benar saat halaman dibuka
    fav_ids = set(Favorite.objects.filter(user=request.user).values_list('kost_id', flat=True))
    for item in results:
        item['is_favorite'] = item['kost'].id in fav_ids

    # Skor TOPSIS sesi aktif: dibaca halaman Bandingkan dari request.session
    _store_topsis_results(request, results, campus_id)

    selected_fac_names = list(Facility.objects.filter(id__in=mandatory).values_list('name', flat=True))

    context = {
        'campus': campus,
        'prefs': prefs,
        'recommended': results[:RECOMMENDATION_LIMIT],
        'all_kost': results,
        'is_fallback': is_fallback,
        'fallback_reason': fallback_reason,
        'selected_facilities_names': selected_fac_names,
        'selected_facilities_count': len(selected_fac_names),
        'compare_state': _compare_state(request),
        'user': request.session.get('user', _build_session_user(request.user)),
    }
    return render(request, 'recommendation/result.html', context)


def _kost_rating_field():
    """Nama field rating di model Kost, atau None kalau rating bukan field database."""
    names = {f.name for f in Kost._meta.get_fields()}
    for candidate in ('rating', 'avg_rating'):
        if candidate in names:
            return candidate
    return None


@login_required
def browse_kost_view(request):
    KOST_PER_PAGE = 24

    search_q = request.GET.get('q', '').strip()
    campus_id = request.GET.get('campus', '')
    room_type = request.GET.get('room_type', 'Semua')
    min_price = request.GET.get('min_price')
    max_price = request.GET.get('max_price')
    max_distance = request.GET.get('max_distance')
    selected_facilities = request.GET.getlist('facility')
    sort_by = request.GET.get('sort', 'price_asc')
    view_mode = request.GET.get('view', 'grid')

    qs = Kost.objects.prefetch_related('kost_facilities__facility')

    # ---- Filter ----
    if search_q:
        qs = qs.filter(
            Q(name__icontains=search_q)
            | Q(location__icontains=search_q)
            | Q(address_details__icontains=search_q)
        )

    if room_type and room_type != 'Semua':
        qs = qs.filter(gender_type=room_type)

    if min_price and str(min_price).isdigit():
        qs = qs.filter(price__gte=int(min_price))

    if max_price and str(max_price).isdigit():
        qs = qs.filter(price__lte=int(max_price))

    if max_distance and str(max_distance).isdigit():
        dist_m = int(max_distance)
        if str(campus_id) == '2':
            qs = qs.filter(distance_to_campus_2__lte=dist_m)
        else:
            qs = qs.filter(distance_to_campus_1__lte=dist_m)

    # Setiap fasilitas yang dicentang wajib dimiliki kost (logika AND)
    for fac_id in selected_facilities:
        if str(fac_id).isdigit():
            qs = qs.filter(kost_facilities__facility_id=int(fac_id))

    # ---- Urutan (selalu ada tie-breaker 'id' agar paginasi stabil) ----
    distance_field = 'distance_to_campus_2' if str(campus_id) == '2' else 'distance_to_campus_1'
    rating_field = _kost_rating_field()

    if sort_by == 'price_desc':
        qs = qs.order_by('-price', 'id')
    elif sort_by == 'distance_asc':
        qs = qs.order_by(distance_field, 'price', 'id')
    elif sort_by == 'rating_desc' and rating_field:
        qs = qs.order_by(f'-{rating_field}', 'price', 'id')
    else:
        qs = qs.order_by('price', 'id')

    # ---- Paginasi: dibuat SETELAH semua filter diterapkan ----
    kosts_qs = qs.distinct()
    paginator = Paginator(kosts_qs, KOST_PER_PAGE)
    page_obj = paginator.get_page(request.GET.get('page'))
    page_range = list(paginator.get_elided_page_range(page_obj.number, on_each_side=1, on_ends=1))

    # Semua parameter aktif (filter, urutan, tampilan) tanpa 'page', dipakai link paginasi
    params = request.GET.copy()
    params.pop('page', None)
    query_string = params.urlencode()

    campuses = University.objects.all()
    facilities_pribadi = Facility.objects.filter(facility_type=Facility.FacilityType.KAMAR)
    facilities_umum = Facility.objects.filter(facility_type=Facility.FacilityType.UMUM)
    facilities_keamanan = Facility.objects.filter(facility_type=Facility.FacilityType.KEAMANAN)

    user_fav_ids = set(Favorite.objects.filter(user=request.user).values_list('kost_id', flat=True))

    context = {
        'kosts': page_obj,
        'page_obj': page_obj,
        'page_range': page_range,
        'query_string': query_string,
        'total_count': paginator.count,
        'search_q': search_q,
        'campus_id': campus_id,
        'room_type': room_type,
        'min_price': min_price or '',
        'max_price': max_price or '',
        'max_distance': max_distance or '',
        'selected_facilities': [int(f) for f in selected_facilities if str(f).isdigit()],
        'sort_by': sort_by,
        'view_mode': view_mode,
        'campuses': campuses,
        'facilities_pribadi': facilities_pribadi,
        'facilities_umum': facilities_umum,
        'facilities_keamanan': facilities_keamanan,
        'user_fav_ids': user_fav_ids,
        'compare_state': _compare_state(request),
        'user': request.session.get('user', _build_session_user(request.user)),
    }
    return render(request, 'search/browse.html', context)


@login_required
def detail_kost_view(request, kost_id):
    db_kost = Kost.objects.prefetch_related('kost_facilities__facility', 'owner').filter(id=kost_id).first()

    if db_kost:
        all_active = list(Kost.objects.order_by('id'))
        current_index = next((i for i, k in enumerate(all_active) if k.id == db_kost.id), None)

        prev_kost = all_active[current_index - 1] if current_index and current_index > 0 else None
        next_kost = all_active[current_index + 1] if current_index is not None and current_index < len(all_active) - 1 else None
        similar_kost = [k for k in all_active if k.id != db_kost.id][:3]
        is_favorite = Favorite.objects.filter(user=request.user, kost=db_kost).exists()

        context = {
            'kost': db_kost,
            'is_db_kost': True,
            'prev_kost': prev_kost,
            'next_kost': next_kost,
            'similar_kost': similar_kost,
            'is_favorite': is_favorite,
            'total_kost': len(all_active),
            'compare_state': _compare_state(request),
            'user': request.session.get('user', _build_session_user(request.user)),
        }
        return render(request, 'kost/detail.html', context)

    kost = get_kost_by_id(kost_id)
    if not kost:
        return redirect('rekomendasi')

    all_kost = get_recommended_kost(8)
    current_index = next((i for i, k in enumerate(all_kost) if str(k.get('id')) == str(kost_id)), None)

    prev_kost = all_kost[current_index - 1] if current_index and current_index > 0 else None
    next_kost = all_kost[current_index + 1] if current_index is not None and current_index < len(all_kost) - 1 else None
    similar = [k for k in all_kost if str(k.get('id')) != str(kost_id)][:3]

    context = {
        'kost': kost,
        'is_db_kost': False,
        'prev_kost': prev_kost,
        'next_kost': next_kost,
        'similar_kost': similar,
        'total_kost': len(MOCK_KOST_DATA),
        'compare_state': _compare_state(request),
        'user': request.session.get('user', _build_session_user(request.user)),
    }
    return render(request, 'kost/detail.html', context)


def _kost_image_url(kost_obj):
    getter = getattr(kost_obj, 'get_display_image', None)
    try:
        value = getter() if callable(getter) else getter
    except Exception:
        value = ''
    return str(value) if value else ''


@login_required
def bandingkan_view(request):
    rating_field = _kost_rating_field()
    db_kosts = Kost.objects.prefetch_related('kost_facilities__facility')

    kost_list_json = []
    for k in db_kosts:
        facilities = [kf.facility for kf in k.kost_facilities.all()]
        fac_names = [f.name for f in facilities]
        fac_lower = [f.lower() for f in fac_names]
        rating = getattr(k, rating_field, None) if rating_field else None
        kost_list_json.append({
            'id': str(k.id),
            'name': k.name,
            'price': int(k.price or 0),
            'price_display': f"Rp{int(k.price or 0):,}".replace(',', '.'),
            'deposit_display': 'Ada Deposit' if k.deposit else 'Tanpa Deposit',
            'distance': round((k.distance_to_campus_1 or 0) / 1000.0, 1),
            'distance_campus_1': round((k.distance_to_campus_1 or 0) / 1000.0, 1),
            'distance_campus_2': round((k.distance_to_campus_2 or 0) / 1000.0, 1),
            'rating': float(rating) if rating is not None else None,
            'room_type': k.gender_type,
            'room_size': k.room_size,
            'availability': 0 if k.waiting_list else 1,
            'facilities': fac_names,
            'facility_ids': [f.id for f in facilities],
            'image': _kost_image_url(k),
            'wifi': any('wifi' in f for f in fac_lower),
            'wifi_speed': '50 Mbps',
            'bathroom': any('kamar mandi' in f for f in fac_lower),
            'ac': any('ac' in f for f in fac_lower),
            'security': any('security' in f for f in fac_lower),
            'cctv': any('cctv' in f for f in fac_lower),
            'parking': any('parkir' in f for f in fac_lower),
            'kitchen': any('dapur' in f for f in fac_lower),
            'laundry': any('laundry' in f for f in fac_lower),
            'electricity_included': k.electricity_type == Kost.ElectricityType.TERMASUK_LISTRIK,
            'access_24h': any('akses 24' in f for f in fac_lower),
            'address': k.address_details or k.location,
        })

    if not kost_list_json:
        all_kost = get_all_kost()
        kost_list_json = [
            {
                'id': str(k['id']),
                'name': k['name'],
                'price': k['price'],
                'price_display': k['price_display'],
                'distance': k['distance'],
                'rating': k['rating'],
                'room_type': k['room_type'],
                'room_size': k['room_size'],
                'facilities': k['facilities'],
                'wifi': k['wifi'],
                'wifi_speed': k.get('wifi_speed', '-'),
                'bathroom': k['bathroom'],
                'ac': k['ac'],
                'security': k['security'],
                'cctv': k['cctv'],
                'parking': k['parking'],
                'kitchen': k['kitchen'],
                'laundry': k['laundry'],
                'electricity_included': k['electricity_included'],
                'access_24h': k['access_24h'],
                'address': k['address'],
                'availability': k['availability'],
            }
            for k in all_kost
        ]

    # Buang ID di daftar bandingkan yang kost-nya sudah tidak ada
    valid_ids = {k['id'] for k in kost_list_json}
    stored_ids = _get_compare_ids(request)
    compare_ids = [i for i in stored_ids if i in valid_ids]
    if compare_ids != stored_ids:
        _set_compare_ids(request, compare_ids)

    # Skor SPK hanya dari pencarian aktif di sesi ini; tanpa pencarian, bagian skor disembunyikan template
    topsis = _load_topsis_results(request)
    prefs = request.session.get('search_prefs') or {}

    page_state = {
        'compareIds': compare_ids,
        'compareMax': COMPARE_MAX,
        'spk': {
            'active': bool(topsis),
            'items': topsis['items'] if topsis else {},
            'computedAt': topsis.get('computed_at') if topsis else None,
        },
        'facilityFilter': _resolve_facility_filter(request),
        'defaultFacilities': [
            {'id': f.id, 'name': f.name} for f in Facility.objects.order_by('id')[:12]
        ],
        'prefs': {
            'campus': '2' if str(prefs.get('campus')) == '2' else '1',
            'budget': _to_int(prefs.get('min_price')),
            'maxDistance': _to_int(prefs.get('max_distance')),
        },
    }

    dumped_json = json.dumps(kost_list_json)
    context = {
        'all_kost': kost_list_json,
        'all_kosts': kost_list_json,
        'all_kost_json': dumped_json,
        'all_kosts_json': dumped_json,
        'compare_page_state': page_state,
        'compare_state': {'ids': compare_ids, 'max': COMPARE_MAX},
        'user': request.session.get('user', _build_session_user(request.user)),
    }
    return render(request, 'comparison/index.html', context)


@login_required
@require_http_methods(['GET'])
def compare_state_api(request):
    return JsonResponse(_compare_payload(request))


@login_required
@require_http_methods(['POST'])
def compare_add_api(request, kost_id):
    if not _kost_exists(kost_id):
        return JsonResponse(
            _compare_payload(request, status='error', message='Kost tidak ditemukan.'),
            status=404,
        )

    ids = _get_compare_ids(request)
    sid = str(kost_id)
    if sid in ids:
        return JsonResponse(_compare_payload(request, action='exists', message='Kost sudah ada di daftar bandingkan.'))

    if len(ids) >= COMPARE_MAX:
        return JsonResponse(
            _compare_payload(
                request,
                status='full',
                action='full',
                message=f'Slot bandingkan penuh (maksimal {COMPARE_MAX} kost).',
            ),
            status=409,
        )

    ids.append(sid)
    _set_compare_ids(request, ids)
    return JsonResponse(_compare_payload(
        request, action='added', message=f"'{_kost_name(kost_id)}' ditambahkan ke daftar bandingkan.",
    ))


@login_required
@require_http_methods(['POST'])
def compare_remove_api(request, kost_id):
    sid = str(kost_id)
    ids = [i for i in _get_compare_ids(request) if i != sid]
    _set_compare_ids(request, ids)
    return JsonResponse(_compare_payload(
        request, action='removed', message=f"'{_kost_name(kost_id)}' dihapus dari daftar bandingkan.",
    ))


@login_required
@require_http_methods(['POST'])
def compare_clear_api(request):
    _set_compare_ids(request, [])
    return JsonResponse(_compare_payload(request, action='cleared', message='Daftar bandingkan dikosongkan.'))


@login_required
@require_http_methods(['POST'])
def toggle_favorite_api(request, kost_id):
    """Tambah atau hapus kost dari favorit milik user. Hasilnya tampil di Profil > Favorit."""
    kost = Kost.objects.filter(id=kost_id).first()
    if not kost:
        return JsonResponse({'status': 'error', 'message': 'Kost tidak ditemukan'}, status=404)

    # get_or_create aman terhadap klik ganda: tidak melempar IntegrityError (unique user+kost).
    fav, created = Favorite.objects.get_or_create(user=request.user, kost=kost)
    if created:
        is_fav = True
        msg = f"Kost '{kost.name}' ditambahkan ke favorit."
    else:
        fav.delete()
        is_fav = False
        msg = f"Kost '{kost.name}' dihapus dari favorit."

    return JsonResponse({
        'status': 'success',
        'kost_id': str(kost.id),
        'is_favorite': is_fav,
        'message': msg,
        'total_favorites': Favorite.objects.filter(user=request.user).count(),
    })


@login_required
def favorit_view(request):
    return redirect('/profil/?tab=favorit')


@login_required
def riwayat_view(request):
    return redirect('/profil/?tab=riwayat')


@login_required
def profile_view(request):
    tab = request.GET.get('tab', 'biodata')
    if tab not in ['biodata', 'edit', 'security', 'favorit', 'riwayat']:
        tab = 'biodata'

    if request.method == 'POST':
        action = request.POST.get('action')

        if action == 'update_profile':
            full_name = request.POST.get('full_name', '').strip()
            nim_input = request.POST.get('nim', '').strip()
            email = request.POST.get('email', '').strip()
            phone_number = request.POST.get('phone_number', '').strip()
            univ_id = request.POST.get('university')
            faculty_id = request.POST.get('faculty')
            prodi_id = request.POST.get('study_program')

            if not full_name:
                messages.error(request, 'Nama lengkap wajib diisi.')
                return redirect('/profil/?tab=edit')
            if len(full_name) < 2:
                messages.error(request, 'Nama lengkap terlalu pendek (minimal 2 karakter).')
                return redirect('/profil/?tab=edit')

            if nim_input:
                if User.objects.filter(nim=nim_input).exclude(pk=request.user.pk).exists():
                    messages.error(request, f'NIM "{nim_input}" sudah digunakan akun lain.')
                    return redirect('/profil/?tab=edit')
                request.user.nim = nim_input

            if not email:
                messages.error(request, 'Alamat email wajib diisi.')
                return redirect('/profil/?tab=edit')
            if not re.match(r'^[\w\.-]+@[\w\.-]+\.\w+$', email):
                messages.error(request, 'Format alamat email tidak valid.')
                return redirect('/profil/?tab=edit')
            if User.objects.filter(email=email).exclude(pk=request.user.pk).exists():
                messages.error(request, 'Alamat email ini sudah terdaftar pada akun lain.')
                return redirect('/profil/?tab=edit')

            if phone_number:
                cleaned_phone = re.sub(r'[\s\-\(\)]', '', phone_number)
                if not re.match(r'^\+?[0-9]{9,16}$', cleaned_phone):
                    messages.error(request, 'Format nomor telepon/WhatsApp tidak valid. Contoh: 08123456789 atau +628123456789.')
                    return redirect('/profil/?tab=edit')
                request.user.phone_number = phone_number
            else:
                request.user.phone_number = ''

            parts = full_name.split(' ', 1)
            request.user.first_name = parts[0]
            request.user.last_name = parts[1] if len(parts) > 1 else ''
            request.user.email = email

            if univ_id:
                request.user.university_id = univ_id
            if faculty_id:
                request.user.faculty_id = faculty_id
            if prodi_id:
                request.user.study_program_id = prodi_id

            request.user.save()
            request.user.refresh_from_db()

            request.session['user'] = _build_session_user(request.user)
            request.session.modified = True

            messages.success(request, 'Informasi akun profil berhasil diperbarui!')
            return redirect('/profil/?tab=edit')

        if action == 'change_password':
            old_password = request.POST.get('old_password', '')
            new_password = request.POST.get('new_password', '')
            confirm_password = request.POST.get('confirm_password', '')

            if not old_password:
                messages.error(request, 'Harap masukkan kata sandi saat ini.')
                return redirect('/profil/?tab=security')
            if not request.user.check_password(old_password):
                messages.error(request, 'Kata sandi saat ini yang Anda masukkan salah.')
                return redirect('/profil/?tab=security')
            if len(new_password) < 8:
                messages.error(request, 'Kata sandi baru minimal harus terdiri dari 8 karakter.')
                return redirect('/profil/?tab=security')
            if old_password == new_password:
                messages.error(request, 'Kata sandi baru tidak boleh sama dengan kata sandi saat ini.')
                return redirect('/profil/?tab=security')
            has_letter = any(c.isalpha() for c in new_password)
            has_digit = any(c.isdigit() for c in new_password)
            if not (has_letter and has_digit):
                messages.error(request, 'Kata sandi baru harus mengombinasikan huruf dan angka demi keamanan akun.')
                return redirect('/profil/?tab=security')
            if new_password != confirm_password:
                messages.error(request, 'Konfirmasi kata sandi baru tidak cocok dengan kata sandi baru.')
                return redirect('/profil/?tab=security')

            request.user.set_password(new_password)
            request.user.save()
            update_session_auth_hash(request, request.user)
            messages.success(request, 'Kata sandi akun Anda berhasil diperbarui! Gunakan kata sandi baru untuk login berikutnya.')
            return redirect('/profil/?tab=security')

        if action == 'remove_favorite':
            kost_id = request.POST.get('kost_id')
            Favorite.objects.filter(user=request.user, kost_id=kost_id).delete()
            messages.info(request, 'Kost berhasil dihapus dari daftar favorit.')
            return redirect('/profil/?tab=favorit')

        if action == 'clear_history':
            History.objects.filter(user=request.user).delete()
            messages.info(request, 'Riwayat pencarian berhasil dibersihkan.')
            return redirect('/profil/?tab=riwayat')

    favorites = list(
        Favorite.objects.filter(user=request.user)
        .select_related('kost', 'kost__owner')
        .order_by('-time_added')
    )
    for fav in favorites:
        owner = fav.kost.owner
        fav.wa_number = _wa_number(owner.phone_number) if owner else ''
    histories = History.objects.filter(user=request.user).select_related('university').order_by('-search_time')
    universities = University.objects.all()
    faculties = Faculty.objects.all()
    study_programs = StudyProgram.objects.all()
    all_kost = get_all_kost()

    all_kost_json = json.dumps([
        {
            'id': k['id'],
            'name': k['name'],
            'price': k['price'],
            'price_display': k['price_display'],
            'distance': k['distance'],
            'rating': k['rating'],
            'room_type': k['room_type'],
            'facilities': k['facilities'],
            'score': k['score'],
            'address': k['address'],
            'availability': k['availability'],
            'owner_phone': k.get('owner_phone', ''),
        }
        for k in all_kost
    ])

    history_list = []
    for h in histories:
        crit_text = ', '.join([f'{k.capitalize()}: {v}' for k, v in (h.criteria_weight or {}).items()]) if h.criteria_weight else 'Prioritas Seimbang'
        history_list.append({
            'id': h.id,
            'date': h.search_time.strftime('%d %B %Y'),
            'time': h.search_time.strftime('%H:%M WIB'),
            'campus': h.university.name if h.university else 'UKRIDA',
            'gender': h.gender or 'Semua',
            'budget': f'Rp{h.budget_limit:,}'.replace(',', '.') if h.budget_limit else 'Rp2.000.000',
            'distance': f'{h.radius_limit / 1000:.1f} km' if h.radius_limit and h.radius_limit >= 1000 else f'{h.radius_limit or 3000} m',
            'priority': crit_text,
            'results_count': 5,
        })
    if not history_list:
        history_list = MOCK_HISTORY

    context = {
        'student': request.user,
        'profile': request.user,
        'favorites': favorites,
        'histories': histories,
        'history_list': history_list,
        'all_kost': all_kost,
        'all_kost_json': all_kost_json,
        'history_json': json.dumps(history_list),
        'favorite_count': len(favorites),
        'history_count': len(history_list),
        'universities': universities,
        'faculties': faculties,
        'study_programs': study_programs,
        'active_tab': tab,
        'user': request.session.get('user', _build_session_user(request.user)),
    }
    return render(request, 'profile/index.html', context)
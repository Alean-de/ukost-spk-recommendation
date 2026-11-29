import numpy as np
from django.db.models import Q
from .models import Kost, Facility
from .constants import PRIORITY_CRITERIA, CRITERIA_BASE_WEIGHTS


def apply_hard_filters(campus_id, room_type=None, min_price=None, max_distance=None, mandatory_facilities=None):
    """
    Melakukan query penyaringan awal di database (Hard Filter).
    - room_type: sesuai gender pilihan (kecuali 'Semua')
    - min_price: harga minimal (kost di bawah harga ini tidak ditampilkan)
    - max_distance: jarak maksimal dalam meter (kost di atas jarak ini tidak ditampilkan)
    """
    filters = Q()

    # 1. Hard Filter tipe kamar / gender
    if room_type and room_type not in ['Semua', 'Campur/Bebas']:
        filters &= Q(gender_type=room_type)

    # 2. Hard Filter harga minimal (price >= min_price)
    if min_price:
        clean_price = str(min_price).replace('.', '').replace(',', '').strip()
        if clean_price.isdigit():
            filters &= Q(price__gte=float(clean_price))

    # 3. Hard Filter jarak maksimal (distance <= max_distance)
    if max_distance:
        dist_val = float(str(max_distance).replace(',', '.'))
        if dist_val < 100:  # antisipasi jika slider mengirim satuan km
            dist_val *= 1000
        if str(campus_id) == '2':
            filters &= Q(distance_to_campus_2__lte=dist_val)
        else:
            filters &= Q(distance_to_campus_1__lte=dist_val)

    queryset = Kost.objects.filter(filters)

    # 4. Filter fasilitas wajib (dengan fallback jika data fasilitas di DB belum lengkap)
    if mandatory_facilities:
        filtered_with_fac = queryset
        for fac_id in mandatory_facilities:
            filtered_with_fac = filtered_with_fac.filter(kost_facilities__facility_id=fac_id)
        if filtered_with_fac.exists():
            queryset = filtered_with_fac

    return queryset.distinct()

def calculate_facility_score(kost_facility_ids, all_facility_ids):
    if not all_facility_ids:
        return 50.0
    owned = set(kost_facility_ids) & set(all_facility_ids)
    if not owned:
        return 10.0  # Skor dasar minimal agar tidak memicu pembagian nol
    return (len(owned) / len(all_facility_ids)) * 100.0


def calculate_topsis(kost, user_priorities, univ_id=None):
    if not kost:
        return []

    kost_list = list(kost)
    all_facility_ids = list(Facility.objects.values_list('id', flat=True))
    security_facility_ids = set(
        Facility.objects.filter(facility_type=Facility.FacilityType.KEAMANAN).values_list('id', flat=True)
    )

    criteria_keys = ['harga', 'jarak', 'fasilitas', 'luas_kamar']
    criteria_types = {
        'harga': -1,      # Cost (semakin murah semakin baik)
        'jarak': -1,      # Cost (semakin dekat semakin baik)
        'fasilitas': 1,   # Benefit (semakin lengkap semakin baik)
        'luas_kamar': 1,  # Benefit (semakin luas semakin baik)
    }

    # Normalisasi Bobot
    raw = np.array([
        CRITERIA_BASE_WEIGHTS[k] * user_priorities.get(k, 3)
        for k in criteria_keys
    ], dtype=float)
    if raw.sum() == 0:
        raw = np.ones(len(criteria_keys))
    weights = raw / raw.sum()

    # Fallback aman jika ada kost dengan room_size bernilai None/0
    valid_sizes = [float(k.room_size) for k in kost_list if k.room_size and k.room_size > 0]
    default_room_size = sum(valid_sizes) / len(valid_sizes) if valid_sizes else 9.0

    # Pembentukan Matriks Keputusan (X) ukuran N x 4
    matrix = []
    security_scores = []
    for k in kost_list:
        dist_val = k.distance_to_campus_2 if str(univ_id) == '2' else k.distance_to_campus_1
        kost_fac_ids = list(k.kost_facilities.values_list('facility_id', flat=True))
        fac_score = calculate_facility_score(kost_fac_ids, all_facility_ids)
        room_size_val = float(k.room_size) if (k.room_size and k.room_size > 0) else default_room_size

        # Sub-skor keamanan (berdasarkan fasilitas bertipe 'Keamanan')
        if security_facility_ids:
            owned_sec = len(set(kost_fac_ids) & security_facility_ids)
            sec_score = round((owned_sec / len(security_facility_ids)) * 100)
        else:
            sec_score = round(fac_score)
        security_scores.append(sec_score)

        matrix.append([
            float(k.price),
            float(dist_val),
            fac_score,
            room_size_val,
        ])

    X = np.array(matrix, dtype=float)
    num_houses, num_criteria = X.shape

    norm_factors = np.sqrt(np.sum(X**2, axis=0))
    norm_factors[norm_factors == 0] = 1.0
    R = X / norm_factors

    Y = R * weights

    A_pos = np.zeros(num_criteria)
    A_neg = np.zeros(num_criteria)

    for j, key in enumerate(criteria_keys):
        if criteria_types[key] == 1:
            A_pos[j] = np.max(Y[:, j])
            A_neg[j] = np.min(Y[:, j])
        else:
            A_pos[j] = np.min(Y[:, j])
            A_neg[j] = np.max(Y[:, j])

    D_pos = np.sqrt(np.sum((Y - A_pos) ** 2, axis=1))
    D_neg = np.sqrt(np.sum((Y - A_neg) ** 2, axis=1))

    denom = D_pos + D_neg
    denom[denom == 0] = 1.0
    V = D_neg / denom
    if num_houses == 1:
        V = np.array([1.0])

    # Pengurutan Rangking
    min_price = X[:, 0].min()
    min_dist = X[:, 1].min()
    max_size = X[:, 3].max()

    results = []
    for i, k in enumerate(kost_list):
        price, dist, fac, r_size = X[i]
        results.append({
            'kost': k,
            'score': round(float(V[i]), 4),
            'facility_score': round(float(fac), 2),
            'id': k.id,
            'price': int(price),
            'price_display': 'Rp' + f"{int(price):,}".replace(',', '.'),
            'distance': dist,
            'room_size': r_size,
            'room_type': k.gender_type,
            'facilities': list(
                k.kost_facilities.values_list('facility__name', flat=True)
            ),
            'scores': {
                'harga': round(min_price / price * 100) if price else 0,
                'jarak': round(min_dist / dist * 100) if dist else 100,
                'fasilitas': round(fac),
                'luas_kamar': round(r_size / max_size * 100) if max_size else 0,
                'keamanan': security_scores[i],
            },
        })

    results.sort(key=lambda item: item['score'], reverse=True)
    for rank, item in enumerate(results, start=1):
        item['rank'] = rank

    return results
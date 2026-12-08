import uuid
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.db.models import Sum
from .models import Kost, Facility, KostFacility #KostPhoto
from .forms import KostListingForm
from .permissions import owner_required
from django.core.paginator import Paginator

@owner_required
def owner_dashboard(request):
    """
    Dashboard ringkasan untuk Pemilik Kost.
    """
    user = request.user
    user_kosts = Kost.objects.filter(owner=user).prefetch_related('kost_facilities__facility')

    total_kost = user_kosts.count()
    aktif_count = user_kosts.filter(status=Kost.KostStatus.DISETUJUI).count()
    menunggu_count = user_kosts.filter(status=Kost.KostStatus.MENUNGGU).count()
    revisi_count = user_kosts.filter(status=Kost.KostStatus.REVISI).count()
    nonaktif_count = user_kosts.filter(status=Kost.KostStatus.NONAKTIF).count()
    total_rooms_avail = user_kosts.aggregate(total=Sum('room_available'))['total'] or 0

    recent_kosts = user_kosts.order_by('-id')[:6]

    context = {
        'total_kost': total_kost,
        'aktif_count': aktif_count,
        'menunggu_count': menunggu_count,
        'revisi_count': revisi_count,
        'nonaktif_count': nonaktif_count,
        'total_rooms_avail': total_rooms_avail,
        'recent_kosts': recent_kosts,
        'owner_profile': getattr(user, 'profile', None),
    }
    return render(request, 'owner/dashboard.html', context)

@owner_required
def owner_kost_list(request):
    """
    Daftar listing kost milik pemilik dengan filter status.
    """
    user = request.user
    status_filter = request.GET.get('status', 'all')
    search_q = request.GET.get('q', '').strip()

    qs = Kost.objects.filter(owner=user).prefetch_related('kost_facilities__facility').order_by('-id')

    paginator = Paginator(qs, 10)   # 10 listing per halaman
    page_obj = paginator.get_page(request.GET.get("page"))

    if status_filter and status_filter != 'all':
        qs = qs.filter(status=status_filter)

    if search_q:
        qs = qs.filter(name__icontains=search_q)

    context = {
        'kosts': page_obj,
        'page_obj': page_obj,
        'status_filter': status_filter,
        'search_q': search_q,
        'total_count': qs.count(),
        'all_statuses': Kost.KostStatus.choices,
    }
    return render(request, 'owner/kost_list.html', context)

@owner_required
def owner_kost_create(request):
    """
    Form penambahan listing kost baru oleh Pemilik Kost.
    """
    facilities_pribadi = Facility.objects.filter(category=Facility.Category.PRIBADI)
    facilities_umum = Facility.objects.filter(category=Facility.Category.UMUM)

    if request.method == 'POST':
        form = KostListingForm(request.POST, request.FILES)
        action = request.POST.get('submit_action', 'publish')

        if form.is_valid():
            kost = form.save(commit=False)
            # Generate ID unik untuk kost jika belum ada
            clean_name = ''.join(c for c in kost.name if c.isalnum())[:4].upper() or 'KOST'
            kost.id = f"{clean_name}_{uuid.uuid4().hex[:6].upper()}"
            kost.owner = request.user

            if action == 'draft':
                kost.status = Kost.KostStatus.DRAFT
                msg_status = "Tersimpan sebagai Draft. Anda dapat melanjutkannya nanti."
            else:
                kost.status = Kost.KostStatus.MENUNGGU
                msg_status = "Pengajuan listing berhasil dikirim! Menunggu pemeriksaan dari tim Admin."

            kost.save()

            # Simpan fasilitas yang dipilih
            selected_facilities = form.cleaned_data.get('facilities', [])
            for fac in selected_facilities:
                KostFacility.objects.create(kost=kost, facility=fac)

            # Tambahan: Simpan foto tambahan jika ada
            extra_photos = request.FILES.getlist('extra_photos')
            for idx, photo in enumerate(extra_photos):
                KostPhoto.objects.create(
                    kost=kost,
                    image=photo,
                    caption=f"Foto {idx+1}",
                    order=idx+1
                )

            messages.success(request, f"Kost '{kost.name}' berhasil ditambahkan! {msg_status}")
            return redirect('owner_dashboard')
        else:
            messages.error(request, "Harap periksa kembali kolom formulir yang wajib diisi.")
    else:
        # Default koordinat di sekitar UKRIDA Kampus 1 Tanjung Duren
        initial_data = {
            'city': 'Jakarta Barat',
            'district': 'Tanjung Duren',
            'latitude': -6.1702,
            'longitude': 106.7825,
            'price': 1500000,
            'deposit': 500000,
            'room_size': '3 x 4 m',
            'room_available': 2,
            'room_total': 6,
            'distance_to_campus_1': 800,
            'distance_to_campus_2': 3200,
            'rules': 'Tidak boleh membawa hewan peliharaan\nJam malam pukul 23:00\nTamu lawan jenis di ruang tamu\nMenjaga kebersihan bersama',
        }
        form = KostListingForm(initial=initial_data)

    context = {
        'form': form,
        'facilities_pribadi': facilities_pribadi,
        'facilities_umum': facilities_umum,
        'is_edit': False,
    }
    return render(request, 'owner/kost_form.html', context)

@owner_required
def owner_kost_edit(request, kost_id):
    """
    Form edit data listing kost milik pemilik.
    """
    kost = get_object_or_404(Kost, id=kost_id)
    if kost.owner != request.user and not request.user.is_staff:
        messages.error(request, "Anda tidak memiliki hak akses untuk mengedit kost ini.")
        return redirect('owner_dashboard')

    facilities_pribadi = Facility.objects.filter(category=Facility.Category.PRIBADI)
    facilities_umum = Facility.objects.filter(category=Facility.Category.UMUM)
    current_facility_ids = list(kost.kost_facilities.values_list('facility_id', flat=True))

    if request.method == 'POST':
        form = KostListingForm(request.POST, request.FILES, instance=kost)
        action = request.POST.get('submit_action', 'publish')

        if form.is_valid():
            kost = form.save(commit=False)
            if action == 'draft':
                kost.status = Kost.KostStatus.DRAFT
            elif kost.status in [Kost.KostStatus.REVISI, Kost.KostStatus.DRAFT, Kost.KostStatus.DITOLAK]:
                kost.status = Kost.KostStatus.MENUNGGU
            kost.save()

            # Update fasilitas
            selected_facilities = form.cleaned_data.get('facilities', [])
            KostFacility.objects.filter(kost=kost).delete()
            for fac in selected_facilities:
                KostFacility.objects.create(kost=kost, facility=fac)

            # Foto tambahan jika diupload
            extra_photos = request.FILES.getlist('extra_photos')
            for idx, photo in enumerate(extra_photos):
                KostPhoto.objects.create(
                    kost=kost,
                    image=photo,
                    caption=f"Foto {idx+1}",
                    order=idx+1
                )

            messages.success(request, f"Data kost '{kost.name}' berhasil diperbarui.")
            return redirect('owner_dashboard')
        else:
            messages.error(request, "Terdapat kesalahan pengisian data. Silakan periksa kembali formulir.")
    else:
        form = KostListingForm(instance=kost, initial={'facilities': current_facility_ids})

    context = {
        'form': form,
        'kost': kost,
        'facilities_pribadi': facilities_pribadi,
        'facilities_umum': facilities_umum,
        'current_facility_ids': current_facility_ids,
        'is_edit': True,
    }
    return render(request, 'owner/kost_form.html', context)

@owner_required
def owner_kost_toggle_status(request, kost_id):
    """
    Toggle status listing aktif / nonaktif.
    """
    kost = get_object_or_404(Kost, id=kost_id)
    if kost.owner != request.user and not request.user.is_staff:
        messages.error(request, "Akses ditolak.")
        return redirect('owner_dashboard')

    if kost.status == Kost.KostStatus.DISETUJUI:
        kost.status = Kost.KostStatus.NONAKTIF
        messages.info(request, f"Kost '{kost.name}' dinonaktifkan sementara dari pencarian publik.")
    elif kost.status == Kost.KostStatus.NONAKTIF:
        kost.status = Kost.KostStatus.DISETUJUI
        messages.success(request, f"Kost '{kost.name}' kembali aktif dan dapat dicari oleh mahasiswa.")
    else:
        messages.warning(request, f"Status kost '{kost.name}' belum disetujui oleh admin.")

    kost.save()
    return redirect('owner_kost_list')

@owner_required
def owner_kost_delete(request, kost_id):
    """
    Hapus listing kost milik pemilik.
    """
    kost = get_object_or_404(Kost, id=kost_id)
    if kost.owner != request.user and not request.user.is_staff:
        messages.error(request, "Akses ditolak.")
        return redirect('owner_dashboard')

    name = kost.name
    kost.delete()
    messages.success(request, f"Listing kost '{name}' berhasil dihapus.")
    return redirect('owner_kost_list')

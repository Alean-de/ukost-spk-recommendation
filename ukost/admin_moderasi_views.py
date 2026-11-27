from django.shortcuts import render, redirect, get_object_or_404
from django.contrib import messages
from django.db.models import Count
from .models import Kost, Facility
from .permissions import admin_required

@admin_required
def admin_moderasi_list(request):
    """
    Halaman antrean moderasi dan manajemen publikasi listing kost bagi Administrator.
    """
    status_filter = request.GET.get('status', 'menunggu')
    search_q = request.GET.get('q', '').strip()

    qs = Kost.objects.select_related('owner').prefetch_related('kost_facilities__facility').order_by('-created_at', '-id')

    # Hitung metrik
    counts = {
        'all': Kost.objects.count(),
        'menunggu': Kost.objects.filter(status=Kost.KostStatus.MENUNGGU).count(),
        'revisi': Kost.objects.filter(status=Kost.KostStatus.REVISI).count(),
        'disetujui': Kost.objects.filter(status=Kost.KostStatus.DISETUJUI).count(),
        'ditolak': Kost.objects.filter(status=Kost.KostStatus.DITOLAK).count(),
        'draft': Kost.objects.filter(status=Kost.KostStatus.DRAFT).count(),
    }

    if status_filter and status_filter != 'all':
        qs = qs.filter(status=status_filter)

    if search_q:
        qs = qs.filter(name__icontains=search_q)

    context = {
        'kosts': qs,
        'status_filter': status_filter,
        'search_q': search_q,
        'counts': counts,
        'all_statuses': Kost.KostStatus.choices,
    }
    return render(request, 'admin_moderasi/index.html', context)

@admin_required
def admin_moderasi_review(request, kost_id):
    """
    Halaman detail review verifikasi pengajuan listing kost oleh Admin.
    """
    kost = get_object_or_404(Kost.objects.select_related('owner'), id=kost_id)

    if request.method == 'POST':
        action = request.POST.get('action')
        admin_notes = request.POST.get('admin_notes', '').strip()

        if action == 'approve':
            kost.status = Kost.KostStatus.DISETUJUI
            kost.admin_notes = admin_notes or "Disetujui untuk dipublikasikan."
            messages.success(request, f"Kost '{kost.name}' berhasil DISETUJUI dan sekarang aktif di pencarian publik!")
        elif action == 'revision':
            if not admin_notes:
                messages.error(request, "Harap berikan catatan revisi yang jelas untuk pemilik kost.")
                return redirect('admin_moderasi_review', kost_id=kost.id)
            kost.status = Kost.KostStatus.REVISI
            kost.admin_notes = admin_notes
            messages.warning(request, f"Kost '{kost.name}' dikembalikan ke pemilik dengan status PERLU REVISI.")
        elif action == 'reject':
            if not admin_notes:
                messages.error(request, "Harap berikan alasan penolakan pada catatan.")
                return redirect('admin_moderasi_review', kost_id=kost.id)
            kost.status = Kost.KostStatus.DITOLAK
            kost.admin_notes = admin_notes
            messages.error(request, f"Pengajuan kost '{kost.name}' DITOLAK.")

        kost.save()
        return redirect('admin_moderasi_list')

    context = {
        'kost': kost,
        'owner': kost.owner,
        'facilities_pribadi': kost.facilities_pribadi,
        'facilities_umum': kost.facilities_umum,
    }
    return render(request, 'admin_moderasi/review.html', context)

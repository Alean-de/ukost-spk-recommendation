from functools import wraps

from django.contrib import messages
from django.shortcuts import redirect


def _is_admin(user):
    return bool(getattr(user, 'is_admin_role', False) or user.is_staff or user.is_superuser)


def _is_owner(user):
    return bool(getattr(user, 'is_owner', False))


def owner_required(view_func):
    """
    Hanya Pemilik Kost atau Admin/Staff yang dapat mengakses.
    Peran dibaca dari User.role lewat properti is_owner dan is_admin_role (models.py).
    """
    @wraps(view_func)
    def _wrapped_view(request, *args, **kwargs):
        if not request.user.is_authenticated:
            messages.warning(request, 'Silakan masuk ke akun Anda terlebih dahulu.')
            return redirect('login')

        if not (_is_owner(request.user) or _is_admin(request.user)):
            messages.error(request, 'Akses khusus pemilik kost. Akun Anda terdaftar sebagai mahasiswa / pencari.')
            return redirect('home')

        return view_func(request, *args, **kwargs)
    return _wrapped_view


def admin_required(view_func):
    """
    Hanya Admin / Pengelola Website yang dapat mengakses.
    """
    @wraps(view_func)
    def _wrapped_view(request, *args, **kwargs):
        if not request.user.is_authenticated:
            messages.warning(request, 'Silakan masuk ke akun Anda terlebih dahulu.')
            return redirect('login')

        if not _is_admin(request.user):
            messages.error(request, 'Halaman ini hanya dapat diakses oleh Administrator U-Kost.')
            return redirect('home')

        return view_func(request, *args, **kwargs)
    return _wrapped_view
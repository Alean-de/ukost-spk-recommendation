from functools import wraps
from django.shortcuts import redirect
from django.contrib import messages
from .models import UserDetail

def owner_required(view_func):
    """
    Decorator untuk memastikan hanya Pemilik Kost atau Admin/Staff yang dapat mengakses.
    """
    @wraps(view_func)
    def _wrapped_view(request, *args, **kwargs):
        if not request.user.is_authenticated:
            messages.warning(request, 'Silakan masuk ke akun Anda terlebih dahulu.')
            return redirect('login')
        
        profile = getattr(request.user, 'profile', None)
        if not (request.user.is_staff or (profile and (profile.is_owner or profile.is_admin_role))):
            messages.error(request, 'Akses khusus pemilik kost. Akun Anda terdaftar sebagai mahasiswa / pencari.')
            return redirect('home')

        return view_func(request, *args, **kwargs)
    return _wrapped_view

def admin_required(view_func):
    """
    Decorator untuk memastikan hanya Admin / Pengelola Website yang dapat mengakses.
    """
    @wraps(view_func)
    def _wrapped_view(request, *args, **kwargs):
        if not request.user.is_authenticated:
            messages.warning(request, 'Silakan masuk ke akun Anda terlebih dahulu.')
            return redirect('login')

        profile = getattr(request.user, 'profile', None)
        if not (request.user.is_staff or (profile and profile.is_admin_role)):
            messages.error(request, 'Halaman ini hanya dapat diakses oleh Administrator U-Kost.')
            return redirect('home')

        return view_func(request, *args, **kwargs)
    return _wrapped_view

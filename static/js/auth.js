/* U-KOST | Skrip halaman Masuk & Daftar (dipakai login.html dan register.html) */
document.addEventListener('DOMContentLoaded', () => {
    const $ = (id) => document.getElementById(id);
    const toast = (msg, type) => { if (window.Toast && Toast.show) Toast.show(msg, type); };

    /* ---------- Halaman masuk ---------- */
    const form = $('loginForm');
    if (form) {
        const nim = $('nim');
        const pwd = $('password');

        // Tampilkan / sembunyikan kata sandi
        const toggleBtn = $('togglePassword');
        const eyeIcon = $('eyeIcon');
        if (toggleBtn && pwd && eyeIcon) {
            toggleBtn.addEventListener('click', () => {
                const hidden = pwd.type === 'password';
                pwd.type = hidden ? 'text' : 'password';
                eyeIcon.className = hidden ? 'far fa-eye-slash' : 'far fa-eye';
                toggleBtn.setAttribute('aria-label', hidden ? 'Sembunyikan kata sandi' : 'Tampilkan kata sandi');
            });
        }

        const forgot = $('btnForgot');
        if (forgot) forgot.addEventListener('click', () => toast('Hubungi helpdesk IT UKRIDA untuk memulihkan kata sandi', 'info'));

        // Google SSO (mock)
        const googleBtn = $('btnGoogleSSO');
        if (googleBtn) {
            googleBtn.addEventListener('click', () => {
                nim.value = '412022001';
                pwd.value = 'google_sso_verified';
                toast('Terautentikasi lewat Google Workspace UKRIDA', 'success');
                setTimeout(() => form.submit(), 600);
            });
        }

        // Akun demo
        const demoBtn = $('btnQuickDemo');
        if (demoBtn) {
            demoBtn.addEventListener('click', () => {
                nim.value = '412022001';
                pwd.value = 'demo1234';
                form.submit();
            });
        }

        // Modal bantuan
        const modal = $('helpModal');
        if (modal) {
            const open = () => { modal.classList.add('show'); $('btnOkHelpModal').focus(); };
            const close = () => { modal.classList.remove('show'); $('btnHelpModal').focus(); };
            $('btnHelpModal').addEventListener('click', open);
            $('btnCloseHelpModal').addEventListener('click', close);
            $('btnOkHelpModal').addEventListener('click', close);
            modal.addEventListener('click', (e) => { if (e.target === modal) close(); });
            document.addEventListener('keydown', (e) => {
                if (e.key === 'Escape' && modal.classList.contains('show')) close();
            });
        }
    }

    /* ---------- Halaman daftar ---------- */
    const tabs = document.querySelectorAll('.au-role[data-role]');
    if (tabs.length) {
        const studentSec = $('formSectionStudent');
        const ownerSec = $('formSectionOwner');

        const switchRole = (role) => {
            const owner = role === 'pemilik';
            studentSec.hidden = owner;
            ownerSec.hidden = !owner;
            tabs.forEach((t) => t.setAttribute('aria-selected', String(t.dataset.role === role)));
        };

        tabs.forEach((t) => t.addEventListener('click', () => switchRole(t.dataset.role)));
    }
});
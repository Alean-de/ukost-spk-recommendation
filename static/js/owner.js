/* U-KOST | Skrip area pemilik kost (dashboard, daftar listing, form) */
document.addEventListener('DOMContentLoaded', () => {

    /* Konfirmasi untuk tautan/tombol dengan data-confirm="pesan" */
    document.addEventListener('click', (e) => {
        const el = e.target.closest('[data-confirm]');
        if (el && !window.confirm(el.dataset.confirm)) e.preventDefault();
    });

    /* Pemilih lokasi di peta (halaman form) */
    const mapEl = document.getElementById('mapPicker');
    const latInput = document.getElementById('inputLat');
    const lngInput = document.getElementById('inputLng');
    if (!mapEl || !latInput || !lngInput || typeof L === 'undefined') return;

    const lat = parseFloat(latInput.value) || -6.1702;
    const lng = parseFloat(lngInput.value) || 106.7825;

    const map = L.map(mapEl).setView([lat, lng], 15);
    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
        maxZoom: 19,
        attribution: '&copy; OpenStreetMap'
    }).addTo(map);

    const marker = L.marker([lat, lng], { draggable: true }).addTo(map);
    marker.bindPopup('<strong>Lokasi kost</strong><br>Geser pin untuk menentukan titik.').openPopup();

    const setInputs = (pos) => {
        latInput.value = pos.lat.toFixed(6);
        lngInput.value = pos.lng.toFixed(6);
    };

    marker.on('dragend', () => setInputs(marker.getLatLng()));
    map.on('click', (e) => { marker.setLatLng(e.latlng); setInputs(e.latlng); });

    const syncFromInputs = () => {
        const la = parseFloat(latInput.value);
        const lo = parseFloat(lngInput.value);
        if (!isNaN(la) && !isNaN(lo)) {
            marker.setLatLng([la, lo]);
            map.panTo([la, lo]);
        }
    };
    latInput.addEventListener('change', syncFromInputs);
    lngInput.addEventListener('change', syncFromInputs);
});
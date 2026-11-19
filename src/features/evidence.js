/* Imported reference images are preserved byte-for-byte in reference-data.js. */

state.statsFilter ??= { days: 90, src: '', sector: '' };
const statBase = new Date('2026-11-09T00:00:00');

function grouped(rows, key) {
  const counts = {};
  rows.forEach((r) => (counts[r[key]] = (counts[r[key]] || 0) + 1));
  return Object.entries(counts).sort((a, b) => b[1] - a[1]);
}


document.addEventListener('DOMContentLoaded', () => {
  el('app').addEventListener('click', (e) => {
    const b = e.target.closest('[data-poster]');
    if (!b) return;
    let d = document.getElementById('siren-original-dialog');
    if (!d) {
      d = document.createElement('dialog');
      d.id = 'siren-original-dialog';
      d.className = 'poster-dialog';
      document.body.appendChild(d);
    }
    const s = referenceSirens[+b.dataset.poster];
    d.innerHTML = `<button class="button" style="position:sticky;top:0" data-close-poster>닫기</button><img src="${s.img}" alt="${safe(s.title)} 원본">`;
    d.onclick = (e) => {
      if (e.target.closest('[data-close-poster]')) d.close();
    };
    d.showModal();
  });
  el('app').addEventListener('change', (e) => {
    if (e.target.dataset.statsFilter) {
      state.statsFilter[e.target.dataset.statsFilter] =
        e.target.dataset.statsFilter === 'days' ? +e.target.value : e.target.value;
      render();
    }
  });
});

/* Copie de test du SI SIAO — comportements communs (modales, lignes cliquables, compteurs). */
(function () {
  function ouvrir(id) {
    var m = document.getElementById(id);
    if (m) { m.classList.add('ouvert'); document.body.style.overflow = 'hidden'; }
  }
  function fermer(m) { m.classList.remove('ouvert'); document.body.style.overflow = ''; }
  window.siaoOuvrir = ouvrir;
  window.siaoFermer = function (id) { var m = document.getElementById(id); if (m) fermer(m); };

  document.addEventListener('click', function (e) {
    var b = e.target.closest('[data-modal]');
    if (b && !b.disabled) { e.preventDefault(); ouvrir(b.getAttribute('data-modal')); return; }
    var c = e.target.closest('[data-close]');
    if (c && !c.disabled) { e.preventDefault(); fermer(c.closest('.siao-modal')); return; }
    var tr = e.target.closest('tr[data-href]');
    if (tr && !e.target.closest('a, button, input, select, label')) { window.location = tr.getAttribute('data-href'); }
  });
  document.addEventListener('keydown', function (e) {
    if (e.key === 'Escape') {
      document.querySelectorAll('.siao-modal.ouvert').forEach(function (m) {
        if (!m.querySelector('[data-close][disabled]')) fermer(m);
      });
    }
  });
  document.querySelectorAll('.siao-modal[data-open="1"]').forEach(function (m) { ouvrir(m.id); });

  // « N caractères restants »
  document.querySelectorAll('textarea[maxlength], input[data-compteur]').forEach(function (t) {
    var out = document.getElementById(t.id + '-compteur');
    if (!out) return;
    var maj = function () { out.textContent = (t.maxLength - t.value.length) + ' caractères restants'; };
    t.addEventListener('input', maj); maj();
  });

  // Confirmations
  document.querySelectorAll('form[data-confirm]').forEach(function (f) {
    f.addEventListener('submit', function (e) { if (!confirm(f.getAttribute('data-confirm'))) e.preventDefault(); });
  });
})();

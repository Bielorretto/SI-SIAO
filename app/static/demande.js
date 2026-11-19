/* Demande 115 : boutons du bloc Réponse, fenêtre d'orientation, renouvellements, adresse. */
(function () {
  var form = document.getElementById('form-demande');
  if (!form) return;
  var action = document.getElementById('action');
  var info = document.getElementById('action-info');
  var panneaux = form.querySelectorAll('[data-panneau]');

  function afficher(nom) {
    panneaux.forEach(function (p) { p.hidden = p.getAttribute('data-panneau') !== nom; });
    action.value = nom || '';
    info.hidden = true;
  }
  function message(txt) { info.textContent = txt; info.hidden = false; }

  // ----- Réponse identique pour tous les membres : verrouille les cases de sélection
  function majIdentique() {
    var oui = form.querySelector('#ri-o').checked;
    form.querySelectorAll('input.sel').forEach(function (c) {
      if (oui) c.checked = true;
      c.disabled = oui;
    });
  }
  form.querySelectorAll('input[name=reponse_identique]').forEach(function (r) { r.addEventListener('change', majIdentique); });
  majIdentique();

  // ----- Boutons d'action
  form.querySelectorAll('[data-action]').forEach(function (b) {
    b.addEventListener('click', function () {
      var a = b.getAttribute('data-action');
      if (a === 'orientation') { siaoOuvrir('modal-orientation'); chargerGdp(); return; }
      if (a === 'insertion') { alert("Le volet Insertion n'est pas reproduit dans cet environnement de test."); return; }
      if (a === 'delta') return;
      if (a === 'en_attente') { afficher(''); action.value = 'en_attente'; message('La demande sera mise en attente lorsque vous cliquerez sur « Enregistrer la demande ».'); return; }
      afficher(a);
    });
  });

  // ----- Motifs de refus filtrés selon le porteur (115 / Usager), d'après le référentiel Dihal
  form.querySelectorAll('[data-panneau=reponse_negative] tbody tr').forEach(function (tr) {
    var sel = tr.querySelector('select.motif');
    tr.querySelectorAll('.porteur input').forEach(function (r) {
      r.addEventListener('change', function () {
        sel.querySelectorAll('option[data-porteurs]').forEach(function (o) {
          var ok = o.getAttribute('data-porteurs').split(',').indexOf(r.value) >= 0;
          o.disabled = !ok; o.hidden = !ok;
          if (!ok && o.selected) sel.value = '';
        });
      });
    });
  });

  // ----- Réponse identique : la saisie de la première ligne est recopiée sur les autres
  form.querySelectorAll('[data-panneau]').forEach(function (p) {
    var lignes = p.querySelectorAll('tbody tr');
    if (lignes.length < 2) return;
    lignes[0].addEventListener('change', function (e) {
      if (!form.querySelector('#ri-o').checked) return;
      var src = e.target, nom = src.name || '';
      if (!nom || /^sel_/.test(nom)) return;
      lignes.forEach(function (tr, i) {
        if (i === 0) return;
        var autre = Array.prototype.find.call(tr.querySelectorAll('[name]'), function (x) {
            return x.name.replace(/_\d+$/, '') === nom.replace(/_\d+$/, '') && (src.type !== 'radio' || x.value === src.value);
          });
        if (!autre) return;
        if (src.type === 'radio' || src.type === 'checkbox') { autre.checked = src.checked; }
        else autre.value = src.value;
        autre.dispatchEvent(new Event('change', { bubbles: true }));
        autre.dispatchEvent(new Event('input', { bubbles: true }));
      });
    });
  });

  // ----- Ligne d'orientation : date de fin, prix, renouvellements
  function majLigne(tr) {
    var e = tr.querySelector('.o-entree'), n = tr.querySelector('.o-nuits');
    if (!e || !e.value) return;
    var d = new Date(e.value + 'T12:00:00');
    d.setDate(d.getDate() + Math.max(parseInt(n.value || '1', 10), 1));
    tr.querySelector('.o-fin').value = d.toISOString().slice(0, 10);
    var part = parseInt(tr.querySelector('.o-part').value || '0', 10);
    tr.querySelector('.o-prix').textContent = part * Math.max(parseInt(n.value || '1', 10), 1);
    var auto = tr.querySelector('.o-auto'), b = tr.querySelector('.b-auto');
    var nb = parseInt(auto.value || '0', 10);
    if (nb > 0) {
      var f = new Date(d); f.setDate(f.getDate() + nb * Math.max(parseInt(n.value || '1', 10), 1));
      b.title = 'Fin du renouvellement automatique : ' + f.toLocaleDateString('fr-FR');
    }
  }
  form.querySelectorAll('[data-panneau=orientation] tbody tr').forEach(function (tr) {
    tr.addEventListener('input', function () { majLigne(tr); });
    var bAuto = tr.querySelector('.b-auto'), auto = tr.querySelector('.o-auto');
    var bPerm = tr.querySelector('.b-perm'), perm = tr.querySelector('.o-perm');
    bAuto.addEventListener('click', function () {
      var on = bAuto.getAttribute('aria-pressed') !== 'true';
      bAuto.setAttribute('aria-pressed', on); auto.hidden = !on;
      if (on) { auto.value = auto.value && auto.value !== '0' ? auto.value : '1'; auto.focus();
        bPerm.setAttribute('aria-pressed', 'false'); perm.value = ''; }
      else auto.value = '0';
      majLigne(tr);
    });
    bPerm.addEventListener('click', function () {
      var on = bPerm.getAttribute('aria-pressed') !== 'true';
      bPerm.setAttribute('aria-pressed', on); perm.value = on ? '1' : '';
      if (on) { bAuto.setAttribute('aria-pressed', 'false'); auto.hidden = true; auto.value = '0'; }
    });
    majLigne(tr);
  });

  // ----- Fenêtre « Liste des groupes de places disponibles »
  var choisi = null, timer = null;
  var filtres = document.getElementById('filtres-gdp');
  var corps = document.getElementById('gdp-resultats');
  var btnOrienter = document.getElementById('btn-orienter');
  function esc(s) { var d = document.createElement('div'); d.textContent = s == null ? '' : s; return d.innerHTML; }
  window.chargerGdp = function () {
    var q = new URLSearchParams(new FormData(filtres)).toString();
    fetch('/orientation/groupes?' + q).then(function (r) { return r.json(); }).then(function (data) {
      document.getElementById('gdp-message').textContent = data.message || '';
      corps.innerHTML = '';
      (data.resultats || []).forEach(function (g) {
        var tr = document.createElement('tr');
        tr.innerHTML = '<td>' + esc(g.structure) + '</td><td>' + esc(g.groupe) + '</td><td>' + esc(g.adresse) +
          '</td><td>' + esc(g.categorie) + '</td><td>' + esc(g.libres) + '</td><td>' + esc(g.prix) +
          '</td><td>' + esc(g.nuitees) + '</td><td>' + esc(g.attente) + '</td>';
        if (g.orientable) {
          tr.style.cursor = 'pointer';
          tr.addEventListener('click', function () {
            choisi = g;
            corps.querySelectorAll('tr').forEach(function (x) { x.style.background = ''; });
            tr.style.background = '#e3e3fd';
            document.getElementById('gdp-selection').textContent = g.structure + ' — ' + g.groupe +
              ' (' + g.libres + ' place(s) libre(s))';
            btnOrienter.disabled = false; btnOrienter.classList.add('siao-btn--primary');
          });
        } else { tr.className = 'siao-gris-ligne'; tr.title = 'Aucune place libre'; }
        corps.appendChild(tr);
      });
      document.getElementById('gdp-total').textContent = 'Nombre total de résultats : ' + (data.total || 0);
    });
  };
  if (filtres) {
    filtres.addEventListener('input', function () { clearTimeout(timer); timer = setTimeout(chargerGdp, 250); });
    filtres.addEventListener('change', chargerGdp);
  }
  if (btnOrienter) btnOrienter.addEventListener('click', function () {
    if (!choisi) return;
    afficher('orientation');
    form.querySelectorAll('[data-panneau=orientation] tbody tr').forEach(function (tr) {
      var sel = tr.querySelector('input.sel');
      if (!sel.checked) return;
      tr.querySelector('.o-structure').textContent = choisi.structure;
      var cellule = tr.querySelector('.o-groupe'), h = cellule.querySelector('input');
      cellule.firstChild && cellule.firstChild.nodeType === 3 ? cellule.firstChild.textContent = choisi.groupe
        : cellule.insertBefore(document.createTextNode(choisi.groupe), h);
      h.value = choisi.id;
      tr.querySelector('.o-nuits').value = choisi.nuitees;
      tr.querySelector('.o-part').value = choisi.prix;
      majLigne(tr);
    });
    siaoFermer('modal-orientation');
  });

  // ----- Présence d'un animal
  function majAnimal() {
    var bloc = document.getElementById('bloc-animaux');
    if (bloc) bloc.hidden = !document.getElementById('ani-o').checked;
    form.querySelectorAll('[data-nb]').forEach(function (div) {
      div.hidden = !document.getElementById('animal_' + div.getAttribute('data-nb')).checked;
    });
  }
  form.addEventListener('change', function (e) { if (/^(animal|ani-)/.test(e.target.id || e.target.name || '')) majAnimal(); });

  // ----- Adresse : recherche automatique (Base Adresse Nationale) ou saisie manuelle
  var rech = document.getElementById('adr-recherche'), dl = document.getElementById('adr-suggestions');
  var cache = {};
  function majTypeAdresse() {
    var auto = document.getElementById('adr-auto');
    document.getElementById('bloc-recherche-adr').hidden = !(auto && auto.checked);
  }
  form.querySelectorAll('input[name=adresse_type]').forEach(function (r) { r.addEventListener('change', majTypeAdresse); });
  majTypeAdresse();
  if (rech && !rech.disabled) rech.addEventListener('input', function () {
    var v = rech.value.trim();
    if (cache[v]) {
      var p = cache[v];
      document.getElementById('adresse').value = p.name;
      document.getElementById('ville').value = p.city;
      document.getElementById('code_postal').value = p.postcode;
      return;
    }
    if (v.length < 4) return;
    clearTimeout(timer);
    timer = setTimeout(function () {
      fetch('https://api-adresse.data.gouv.fr/search/?limit=5&q=' + encodeURIComponent(v))
        .then(function (r) { return r.json(); })
        .then(function (data) {
          dl.innerHTML = '';
          (data.features || []).forEach(function (f) {
            cache[f.properties.label] = f.properties;
            var o = document.createElement('option'); o.value = f.properties.label; dl.appendChild(o);
          });
        }).catch(function () { /* service indisponible : saisie manuelle */ });
    }, 300);
  });

  // ----- À l'envoi : seuls les champs du panneau actif sont transmis
  form.addEventListener('submit', function (e) {
    var actif = action.value;
    panneaux.forEach(function (p) {
      p.querySelectorAll('input, select, textarea').forEach(function (i) {
        if (p.getAttribute('data-panneau') !== actif) i.disabled = true;
        else if (i.classList.contains('sel')) i.disabled = false;
      });
    });
    if (e.submitter && e.submitter.getAttribute('formaction')) return;
  });
})();

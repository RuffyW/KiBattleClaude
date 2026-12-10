/* Lernradar – gemeinsame Client-Funktionen */
(function () {
  const LR = window.LR || (window.LR = {});

  // ---------- Icons ----------
  LR.icons = function () { if (window.lucide) lucide.createIcons(); };

  // ---------- Toasts ----------
  LR.toast = function (text, art = 'ok', dauer = 3800) {
    const box = document.getElementById('toasts');
    if (!box) return;
    const el = document.createElement('div');
    el.className = 'toast' + (art === 'fehler' ? ' toast-fehler' : '');
    el.innerHTML = `<i data-lucide="${art === 'fehler' ? 'circle-alert' : 'circle-check'}" class="mt-0.5 h-4 w-4 shrink-0"></i><div></div>`;
    el.lastChild.textContent = text;
    box.appendChild(el);
    LR.icons();
    setTimeout(() => { el.style.transition = 'opacity .3s'; el.style.opacity = '0'; setTimeout(() => el.remove(), 300); }, dauer);
  };

  // ---------- API ----------
  LR.api = async function (url, daten) {
    let res;
    try {
      res = await fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(daten || {}) });
    } catch (e) {
      throw new Error('Keine Verbindung zum Server – bitte prüfen, ob Lernradar läuft.');
    }
    let json = {};
    try { json = await res.json(); } catch (e) { /* leer */ }
    if (!res.ok || json.fehler) throw new Error(json.fehler || `Fehler ${res.status}`);
    return json;
  };

  // ---------- Noten (identische Logik wie grading.py) ----------
  LR.prozent = (p, g) => (p === null || p === undefined || !g) ? null : Math.floor(p * 100 / g + 0.5 + 1e-9);
  LR.noteFuerProzent = (p, gr) => { for (let i = 0; i < 5; i++) if (p >= gr[i]) return i + 1; return 6; };
  LR.note = (punkte, gesamt, liste) => {
    const p = LR.prozent(punkte, gesamt);
    if (p === null) return null;
    return Math.min(...liste.map(gr => LR.noteFuerProzent(p, gr)));
  };
  LR.punkteFuerNote = (ziel, gesamt, liste, schritt = 0.5) => {
    let best = null;
    for (const gr of liste) {
      const g = gr[ziel - 1];
      let p = Math.ceil(((g - 0.5) * gesamt / 100) / schritt - 1e-9) * schritt;
      while (LR.prozent(p, gesamt) < g) p += schritt;
      while (p - schritt >= 0 && LR.prozent(p - schritt, gesamt) >= g) p -= schritt;
      best = best === null ? p : Math.min(best, p);
    }
    return Math.max(0, best);
  };
  LR.grenzfall = (punkte, gesamt, liste, schwelle = 2) => {
    if (punkte === null || punkte === undefined) return null;
    const n = LR.note(punkte, gesamt, liste);
    const info = { note: n, bis_besser: null, ueber_grenze: null };
    if (n > 1) {
      const fehlt = Math.round((LR.punkteFuerNote(n - 1, gesamt, liste) - punkte) * 100) / 100;
      if (fehlt > 0 && fehlt <= schwelle) info.bis_besser = { fehlt, note: n - 1 };
    }
    if (n < 6) {
      const puffer = Math.round((punkte - LR.punkteFuerNote(n, gesamt, liste)) * 100) / 100;
      if (puffer >= 0 && puffer < 1) info.ueber_grenze = { puffer, note: n };
    }
    return (info.bis_besser || info.ueber_grenze) ? info : null;
  };
  LR.zahl = (x, nk = 1) => (x === null || x === undefined || isNaN(x)) ? '–' :
    (Number.isInteger(x) ? String(x) : x.toFixed(nk).replace('.', ','));
  LR.noteBadge = (n) => n ? `<span class="note note-${n}">${n}</span>` : '<span class="note note-leer">–</span>';

  // ---------- Dark Mode & Charts ----------
  LR.istDunkel = () => document.documentElement.classList.contains('dark');
  LR.chartTheme = function () {
    if (!window.Chart) return;
    const dunkel = LR.istDunkel();
    Chart.defaults.font.family = 'Inter, ui-sans-serif, system-ui, sans-serif';
    Chart.defaults.font.size = 12;
    Chart.defaults.color = dunkel ? '#94a3b8' : '#64748b';
    Chart.defaults.borderColor = dunkel ? 'rgba(51,65,85,.6)' : 'rgba(226,232,240,.9)';
    Chart.defaults.plugins.tooltip.backgroundColor = dunkel ? '#1e293b' : '#0f172a';
    Chart.defaults.plugins.tooltip.padding = 10;
    Chart.defaults.plugins.tooltip.cornerRadius = 8;
    Chart.defaults.plugins.legend.labels.usePointStyle = true;
    Chart.defaults.plugins.legend.labels.boxWidth = 8;
  };
  LR.chartsAktualisieren = function () {
    if (!window.Chart) return;
    LR.chartTheme();
    Object.values(Chart.instances).forEach(c => {
      const sc = c.options.scales || {};
      Object.values(sc).forEach(s => {
        if (s.grid) s.grid.color = Chart.defaults.borderColor;
        if (s.ticks) s.ticks.color = Chart.defaults.color;
        if (s.pointLabels) s.pointLabels.color = Chart.defaults.color;
        if (s.angleLines) s.angleLines.color = Chart.defaults.borderColor;
      });
      if (c.options.plugins && c.options.plugins.legend && c.options.plugins.legend.labels) c.options.plugins.legend.labels.color = Chart.defaults.color;
      c.update('none');
    });
  };
  LR.toggleDark = function () {
    const an = document.documentElement.classList.toggle('dark');
    localStorage.setItem('lr-theme', an ? 'dark' : 'light');
    LR.chartsAktualisieren();
    document.dispatchEvent(new CustomEvent('lr:theme'));   // Seiten mit eigener Farblogik (Heatmap, Trend) reagieren
  };
  LR.chartTheme();

  // ---------- Sidebar (mobil) ----------
  LR.sidebar = function (offen) {
    document.getElementById('sidebar').classList.toggle('-translate-x-full', !offen);
    document.getElementById('sidebar-overlay').classList.toggle('hidden', !offen);
  };

  // ---------- Schnellsuche ----------
  const suche = document.getElementById('suche');
  const box = document.getElementById('suche-ergebnis');
  if (suche && box) {
    let timer, auswahl = -1;
    const ampelFarbe = { rot: 'bg-red-500', gelb: 'bg-amber-500', gruen: 'bg-emerald-500' };
    suche.addEventListener('input', () => {
      clearTimeout(timer);
      const q = suche.value.trim();
      if (q.length < 2) { box.classList.add('hidden'); return; }
      timer = setTimeout(async () => {
        box.innerHTML = '<div class="p-3"><div class="skeleton h-4 w-2/3"></div></div>';
        box.classList.remove('hidden');
        try {
          const r = await (await fetch('/api/suche?q=' + encodeURIComponent(q))).json();
          auswahl = -1;
          box.innerHTML = r.length ? r.map(t => `<a href="${t.url}" class="flex items-center gap-3 px-4 py-2.5 text-sm hover:bg-slate-50 dark:hover:bg-slate-700">
              <span class="h-2 w-2 rounded-full ${ampelFarbe[t.ampel]}"></span><span class="flex-1 font-medium"></span>
              <span class="text-xs text-slate-400">${t.klasse}</span></a>`).join('')
            : '<div class="px-4 py-3 text-sm text-slate-500">Keine Treffer</div>';
          box.querySelectorAll('a span.flex-1').forEach((el, i) => el.textContent = r[i].name);
        } catch (e) { box.innerHTML = '<div class="px-4 py-3 text-sm text-red-600">Suche fehlgeschlagen</div>'; }
      }, 180);
    });
    suche.addEventListener('keydown', (e) => {
      const links = [...box.querySelectorAll('a')];
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        e.preventDefault();
        auswahl = Math.max(0, Math.min(links.length - 1, auswahl + (e.key === 'ArrowDown' ? 1 : -1)));
        links.forEach((l, i) => l.classList.toggle('bg-slate-100', i === auswahl));
      } else if (e.key === 'Enter' && links.length) {
        e.preventDefault(); location.href = (links[auswahl] || links[0]).href;
      } else if (e.key === 'Escape') { box.classList.add('hidden'); suche.blur(); }
    });
    document.addEventListener('click', (e) => { if (!box.contains(e.target) && e.target !== suche) box.classList.add('hidden'); });
    document.addEventListener('keydown', (e) => {
      if (e.key === '/' && !['INPUT', 'TEXTAREA', 'SELECT'].includes(document.activeElement.tagName)) { e.preventDefault(); suche.focus(); }
    });
  }

  document.addEventListener('DOMContentLoaded', LR.icons);
  LR.icons();
})();

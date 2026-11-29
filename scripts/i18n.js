/* FinderDom — minimalne i18n (PL/EN) dla stron zagranicznych: /zagranica (/en), /en/property, /en/agency.
   Język: ?lang=en|pl → localStorage fd_lang → ścieżka /en → domyślnie pl. Teksty: data-i18n (textContent), data-i18n-ph (placeholder), data-i18n-html. */
window.FD_I18N = (function () {
  // Język wynika z adresu: ?lang=  →  /en…  →  pl. (29.11: localStorage NIE nadpisuje adresu — /zagranica zawsze po polsku,
  // /en po angielsku; fd_lang zapisujemy tylko po to, by /oferta wiedziała, dokąd przekierować oferty zagraniczne.)
  const p = new URLSearchParams(location.search);
  let lang = p.get('lang');
  if (lang !== 'en' && lang !== 'pl') lang = location.pathname === '/en' || location.pathname.startsWith('/en/') ? 'en' : 'pl';
  try { localStorage.setItem('fd_lang', lang); } catch (e) {}
  const dict = { pl: {}, en: {} };
  function t(key, vars) {
    let s = dict[lang][key]; if (s == null) s = dict.pl[key]; if (s == null) s = key;
    return vars ? s.replace(/\{(\w+)\}/g, (m, k) => (vars[k] == null ? m : vars[k])) : s;
  }
  function add(d) { for (const l in d) dict[l] = Object.assign(dict[l] || {}, d[l]); }
  function apply(root) {
    root = root || document;
    document.documentElement.lang = lang;
    // brak klucza w słowniku (np. PL = teksty wpisane w HTML) → zostawiamy treść z HTML
    const has = k => dict[lang][k] != null;
    root.querySelectorAll('[data-i18n]').forEach(el => { if (has(el.dataset.i18n)) el.textContent = t(el.dataset.i18n); });
    root.querySelectorAll('[data-i18n-ph]').forEach(el => { if (has(el.dataset.i18nPh)) el.placeholder = t(el.dataset.i18nPh); });
    root.querySelectorAll('[data-i18n-html]').forEach(el => { if (has(el.dataset.i18nHtml)) el.innerHTML = t(el.dataset.i18nHtml); });
    root.querySelectorAll('[data-i18n-title]').forEach(el => { if (has(el.dataset.i18nTitle)) el.title = t(el.dataset.i18nTitle); });
    if (lang === 'en') root.querySelectorAll('[data-href-en]').forEach(el => { el.href = el.dataset.hrefEn; });
  }
  function url(l) {
    const u = new URL(location.href); u.searchParams.delete('lang');
    if (u.pathname === '/zagranica' || u.pathname === '/en') { u.pathname = l === 'en' ? '/en' : '/zagranica'; }   // lista: czyste adresy PL/EN
    else u.searchParams.set('lang', l);
    return u.pathname + u.search;
  }
  function switcher(container) {
    const el = container || document.querySelector('.nav-links');
    if (!el) return;
    const w = document.createElement('span');
    w.id = 'langSwitch';
    w.style.cssText = 'display:inline-flex;border:1px solid rgba(255,255,255,.18);border-radius:8px;overflow:hidden;font-size:13px;margin-left:4px';
    w.innerHTML = [['pl', '🇵🇱 Polski'], ['en', '🇬🇧 English']].map(([l, txt]) =>
      `<a href="${url(l)}" data-lang="${l}" style="padding:6px 10px;text-decoration:none;font-weight:700;${l === lang ? 'background:#FFB800;color:#0B1836' : 'color:#c5d0e6'}">${txt}</a>`).join('');
    el.appendChild(w);
  }
  const fmt = {
    money(v, cur) { if (v == null) return '—'; const n = Math.round(v); return lang === 'en' ? ('PLN ' + n.toLocaleString('en-US')) : (n.toLocaleString('pl-PL') + ' zł'); },
    num(v) { return v == null ? '' : Number(v).toLocaleString(lang === 'en' ? 'en-US' : 'pl-PL'); },
  };
  return { lang, t, add, apply, switcher, url, fmt, isEn: lang === 'en' };
})();

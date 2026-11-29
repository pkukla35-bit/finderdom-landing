/* FinderDom — minimalne i18n (PL/EN) dla stron zagranicznych: /zagranica (/en), /en/property, /en/agency.
   Język: ?lang=en|pl → localStorage fd_lang → ścieżka /en → domyślnie pl. Teksty: data-i18n (textContent), data-i18n-ph (placeholder), data-i18n-html. */
window.FD_I18N = (function () {
  const p = new URLSearchParams(location.search);
  let lang = p.get('lang');
  if (lang !== 'en' && lang !== 'pl') lang = location.pathname === '/en' || location.pathname.startsWith('/en/') ? 'en' : null;
  try {
    if (lang) localStorage.setItem('fd_lang', lang); else lang = localStorage.getItem('fd_lang') || 'pl';
  } catch (e) { lang = lang || 'pl'; }
  const dict = { pl: {}, en: {} };
  function t(key, vars) {
    let s = dict[lang][key]; if (s == null) s = dict.pl[key]; if (s == null) s = key;
    return vars ? s.replace(/\{(\w+)\}/g, (m, k) => (vars[k] == null ? m : vars[k])) : s;
  }
  function add(d) { for (const l in d) dict[l] = Object.assign(dict[l] || {}, d[l]); }
  function apply(root) {
    root = root || document;
    document.documentElement.lang = lang;
    root.querySelectorAll('[data-i18n]').forEach(el => { el.textContent = t(el.dataset.i18n); });
    root.querySelectorAll('[data-i18n-ph]').forEach(el => { el.placeholder = t(el.dataset.i18nPh); });
    root.querySelectorAll('[data-i18n-html]').forEach(el => { el.innerHTML = t(el.dataset.i18nHtml); });
    root.querySelectorAll('[data-i18n-title]').forEach(el => { el.title = t(el.dataset.i18nTitle); });
    if (lang === 'en') root.querySelectorAll('[data-href-en]').forEach(el => { el.href = el.dataset.hrefEn; });
  }
  function url(l) { const u = new URL(location.href); u.searchParams.set('lang', l); return u.pathname + u.search; }
  function switcher(container) {
    const el = container || document.querySelector('.nav-links');
    if (!el) return;
    const a = document.createElement('a');
    a.id = 'langSwitch'; a.href = url(lang === 'en' ? 'pl' : 'en');
    a.textContent = lang === 'en' ? '🇵🇱 Polski' : '🇬🇧 English';
    a.style.cssText = 'border:1px solid rgba(255,255,255,.18);border-radius:8px;padding:6px 10px;font-size:13px';
    el.appendChild(a);
  }
  const fmt = {
    money(v, cur) { if (v == null) return '—'; const n = Math.round(v); return lang === 'en' ? ('PLN ' + n.toLocaleString('en-US')) : (n.toLocaleString('pl-PL') + ' zł'); },
    num(v) { return v == null ? '' : Number(v).toLocaleString(lang === 'en' ? 'en-US' : 'pl-PL'); },
  };
  return { lang, t, add, apply, switcher, url, fmt, isEn: lang === 'en' };
})();

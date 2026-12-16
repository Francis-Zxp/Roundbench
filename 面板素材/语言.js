/* 白宫 v4.1 · 界面语言（中文 / English / 한국어）——所有页面共用的核心；各部分的词条放在 面板素材/语言/ 里各自的文件：
     语言/面板.js（面板、设置、记录页）  语言/工作室.js（工作室、节奏轨道）  语言/数据视图.js（流向、星图、时间线、总览图）
   每个词条文件调用 I18N.add({zh:{…}, en:{…}, ko:{…}})，键名带前缀（panel.* / studio.* / dv.*），互不冲突。
   用法：
     I18N.t('panel.nav.studio')                       → "工作室" / "Studio" / "스튜디오"
     I18N.t('dv.count', {n: 3})                        → "3 次会商"（词条里写 {n}）
     I18N.lang / I18N.set('ko') / I18N.onChange(fn)
     I18N.num(1234) / I18N.date(d, {month:'short', day:'numeric'})
     I18N.detect(text) → 'ko' | 'zh' | 'en'          （按文字里的韩文/汉字比例判断：对话气泡据此设 lang，用对应的字体）
   语言保存在本机（localStorage: council.lang），并同步到 config.json 的 panel.lang（设置页负责保存）。
   <html lang> 跟着变：CSS 用 :lang(ko) / :lang(en) 切换字体栈。 */
(function () {
  'use strict';
  const LANGS = { zh: { name: '中文', locale: 'zh-CN' }, en: { name: 'English', locale: 'en-US' }, ko: { name: '한국어', locale: 'ko-KR' } };
  const dict = { zh: {}, en: {}, ko: {} };
  let lang = 'zh';
  try { const s = localStorage.getItem('council.lang'); if (LANGS[s]) lang = s; } catch (e) {}
  const listeners = new Set();
  const numbers = new Map(), dates = new Map();
  function formatter(cache, Type, options){
    const key = JSON.stringify(options);
    if (!cache.has(key)) cache.set(key, new Type(LANGS[lang].locale, options));
    return cache.get(key);
  }
  const fill = (s, vars) => (vars ? String(s).replace(/\{(\w+)\}/g, (m, k) => (vars[k] != null ? vars[k] : m)) : s);
  const api = {
    LANGS,
    get lang() { return lang; },
    get locale() { return LANGS[lang].locale; },
    add(d) { for (const k of Object.keys(dict)) if (d && d[k]) Object.assign(dict[k], d[k]); },
    /** 找不到当前语言的词条时退回中文，再退回键名（方便发现漏翻的词条） */
    t(key, vars) { const s = dict[lang][key] ?? dict.zh[key]; return s == null ? key : fill(s, vars); },
    has(key) { return key in dict.zh || key in dict[lang]; },
    set(l) {
      if (!LANGS[l] || l === lang) return;
      lang = l; numbers.clear(); dates.clear();
      try { localStorage.setItem('council.lang', l); } catch (e) {}
      document.documentElement.lang = LANGS[l].locale;
      listeners.forEach((fn) => { try { fn(l); } catch (e) {} });
    },
    onChange(fn) { listeners.add(fn); return () => listeners.delete(fn); },
    num(n, o) { try { return formatter(numbers, Intl.NumberFormat, o).format(n); } catch (e) { return String(n); } },
    date(d, o) { try { return formatter(dates, Intl.DateTimeFormat, o).format(d instanceof Date ? d : new Date(d)); } catch (e) { return String(d); } },
    detect(text) {
      const s = String(text || '').slice(0, 1200); let ko = 0, han = 0, lat = 0;
      for (const ch of s) { const c = ch.codePointAt(0); if (c >= 0xac00 && c <= 0xd7af || c >= 0x1100 && c <= 0x11ff || c >= 0x3130 && c <= 0x318f) ko++; else if (c >= 0x4e00 && c <= 0x9fff) han++; else if (/[a-z]/i.test(ch)) lat++; }
      if (ko > 8 && ko >= han * 0.6) return 'ko';
      if (han > 4) return 'zh';
      return lat > 20 ? 'en' : lang;
    },
  };
  document.documentElement.lang = LANGS[lang].locale;
  window.I18N = api;
})();

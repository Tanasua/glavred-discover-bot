// Скрін першого екрана статті так, як його бачить читач Discover на телефоні.
// Використання: node tools/screenshot.js <url> <out.png>
const { chromium } = require('playwright');

(async () => {
  const [url, out] = process.argv.slice(2);
  if (!url || !out) { console.error('usage: node tools/screenshot.js <url> <out.png>'); process.exit(2); }
  const browser = await chromium.launch();
  try {
    const page = await browser.newPage({
      viewport: { width: 412, height: 915 }, deviceScaleFactor: 1, isMobile: true, hasTouch: true,
      userAgent: 'Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Mobile Safari/537.36',
    });
    await page.goto(url, { waitUntil: 'domcontentloaded', timeout: 30000 });
    await page.waitForLoadState('load', { timeout: 10000 }).catch(() => {});
    await page.waitForTimeout(1500);
    // прокрутити так, щоб H1 був угорі екрана: шапка сайту й банери над статтею не потрібні
    await page.evaluate(() => {
      const h = document.querySelector('h1');
      if (h) window.scrollTo(0, Math.max(0, h.getBoundingClientRect().top + window.scrollY - 12));
    });
    // lazy-load: у <img> заглушка (gif), справжня адреса — у data-src/data-srcset. Підставляємо й чекаємо.
    await page.evaluate(async () => {
      const imgs = [...document.querySelectorAll('img')].filter(i => {
        const r = i.getBoundingClientRect();
        return r.bottom > 0 && r.top < window.innerHeight * 1.5;
      });
      for (const i of imgs) {
        const src = i.dataset.src || i.dataset.lazySrc || i.dataset.original;
        const set = i.dataset.srcset || i.dataset.lazySrcset;
        if (set) i.srcset = set;
        if (src && (!i.src || i.src.startsWith('data:') || /\.gif($|\?)/.test(i.src) || i.src !== src)) i.src = src;
        i.loading = 'eager';
        i.closest('picture')?.querySelectorAll('source[data-srcset]').forEach(s => { s.srcset = s.dataset.srcset; });
      }
      await Promise.all(imgs.map(i => i.complete && i.naturalWidth > 1 ? null :
        new Promise(res => { i.addEventListener('load', res, { once: true }); i.addEventListener('error', res, { once: true });
                             setTimeout(res, 8000); })));
    });
    // Свіжа стаття: мініатюра створюється на першому запиті, і сервер тоді редіректить на http:// —
    // браузер таку картинку на https-сторінці не показує. Повторюємо зламані картинки (вже згенеровані).
    for (let attempt = 1; attempt <= 2; attempt++) {
      const broken = await page.evaluate(async (attempt) => {
        const bad = [...document.querySelectorAll('img')].filter(i => {
          const r = i.getBoundingClientRect();
          return r.bottom > 0 && r.top < window.innerHeight && r.width > 100 && !(i.complete && i.naturalWidth > 1);
        });
        await new Promise(r => setTimeout(r, 1500));
        await Promise.all(bad.map(i => new Promise(res => {
          const cands = (i.getAttribute('srcset') || '').split(',').map(x => x.trim().split(/\s+/)[0]).filter(Boolean);
          const url = cands[cands.length > 1 ? 1 : 0] || i.dataset.src || i.src;   // 1200px, якщо є
          i.removeAttribute('srcset');
          i.addEventListener('load', res, { once: true }); i.addEventListener('error', res, { once: true });
          setTimeout(res, 8000);
          i.src = url + (url.includes('?') ? '&' : '?') + 'shot=' + attempt;
        })));
        return bad.length;
      }, attempt);
      if (!broken) break;
    }
    await page.waitForTimeout(500);
    await page.screenshot({ path: out });
    console.log(out);
  } finally {
    await browser.close();
  }
})().catch(e => { console.error(String(e)); process.exit(1); });

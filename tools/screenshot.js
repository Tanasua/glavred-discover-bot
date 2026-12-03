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
    await page.waitForTimeout(500);
    await page.screenshot({ path: out });
    console.log(out);
  } finally {
    await browser.close();
  }
})().catch(e => { console.error(String(e)); process.exit(1); });

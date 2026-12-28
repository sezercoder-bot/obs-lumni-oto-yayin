const KAYNAKLAR = new Set(['https://app.lumni.live', 'https://lumni.live']);
const ADRES = 'http://127.0.0.1:4796';
const ANAHTAR = 'lumni-okuyucu-a91f6137c0544c648b3acb8549e8ada5';

function odaAnahtari(adres) {
  const url = new URL(adres);
  return url.searchParams.get('room') || /^\/kanal\/([^/]+)\/?$/.exec(url.pathname)?.[1] || url.pathname;
}

async function tekDinleyiciMi(gonderen) {
  const oda = odaAnahtari(gonderen.url);
  if (gonderen.tab?.id === undefined) return true;
  const sekmeler = await chrome.tabs.query({url: ['https://app.lumni.live/*', 'https://lumni.live/*']});
  const ayniOda = sekmeler.filter(sekme => !sekme.discarded && sekme.url && odaAnahtari(sekme.url) === oda);
  const ilk = ayniOda.sort((a, b) => a.id - b.id)[0];
  return !ilk || ilk.id === gonderen.tab.id;
}

async function ekle() {
  const sekmeler = await chrome.tabs.query({url: ['https://app.lumni.live/*', 'https://lumni.live/*']});
  for (const sekme of sekmeler) {
    await chrome.scripting.executeScript({target: {tabId: sekme.id}, files: ['dinleyici.js']}).catch(() => {});
  }
}

chrome.runtime.onInstalled.addListener(() => { void ekle(); });
chrome.action.onClicked.addListener(async () => {
  const {okuyucuKapali = false} = await chrome.storage.local.get('okuyucuKapali');
  await chrome.storage.local.set({okuyucuKapali: !okuyucuKapali});
  if (okuyucuKapali) await ekle();
  await chrome.action.setBadgeText({text: okuyucuKapali ? 'AÇIK' : 'KAP'});
});

function katmanGecerli(olaylar) {
  if (!Array.isArray(olaylar) || olaylar.length > 15) return false;
  return olaylar.every(olay => {
    if (!olay || typeof olay !== 'object' || !['mesaj', 'giris', 'hediye'].includes(olay.tur)) return false;
    if (typeof olay.kisi !== 'string' || olay.kisi.length > 100 || typeof olay.ad !== 'string' || olay.ad.length > 100) return false;
    if (olay.tur === 'mesaj') return typeof olay.mesaj === 'string' && olay.mesaj.length <= 400 && typeof olay.kimlik === 'string' && /^\d{1,40}$/.test(olay.kimlik);
    if (olay.tur === 'giris') return typeof olay.mesaj === 'string' && olay.mesaj.length <= 100;
    return typeof olay.hediye === 'string' && olay.hediye.length <= 100 && Number.isSafeInteger(olay.adet) && olay.adet > 0;
  });
}

chrome.runtime.onMessage.addListener((ileti, gonderen, yanitla) => {
  if (!gonderen.url || !KAYNAKLAR.has(new URL(gonderen.url).origin)) return;
  if (!ileti || !['oku', 'katman', 'nabiz'].includes(ileti.tur)) return;
  if (ileti.oda !== undefined && (typeof ileti.oda !== 'string' || ileti.oda.length > 200)) return;
  if (ileti.kimlik !== undefined && (typeof ileti.kimlik !== 'string' || !/^\d{1,40}$/.test(ileti.kimlik))) return;
  if (ileti.tur === 'katman') {
    if (!katmanGecerli(ileti.olaylar) || (ileti.sifirla !== undefined && typeof ileti.sifirla !== 'boolean')) return;
  } else if (ileti.tur === 'oku') {
    if (typeof ileti.metin !== 'string' || !ileti.metin.trim() || ileti.metin.length > 500) return;
    if (ileti.olay && typeof ileti.olay === 'object' && ileti.olay.kimlik !== undefined && (typeof ileti.olay.kimlik !== 'string' || !/^\d{1,40}$/.test(ileti.olay.kimlik))) return;
  }
  (async () => {
    try {
      const {okuyucuKapali = false} = await chrome.storage.local.get('okuyucuKapali');
      if (okuyucuKapali || !await tekDinleyiciMi(gonderen)) {
        yanitla(false);
        return;
      }
      const govde = {oda: ileti.oda ?? odaAnahtari(gonderen.url), kimlik: ileti.kimlik, metin: ileti.metin, olay: ileti.olay, olaylar: ileti.olaylar, sifirla: ileti.sifirla, surum: ileti.surum};
      const yol = ileti.tur === 'nabiz' ? '/nabiz' : ileti.tur === 'katman' ? '/katman' : '/oku';
      const yanit = await fetch(ADRES + yol, {
        method: 'POST',
        headers: {'Content-Type': 'application/json', 'X-Lumni-Anahtar': ANAHTAR},
        body: JSON.stringify(govde),
        signal: AbortSignal.timeout(4000)
      });
      await chrome.action.setBadgeText({text: yanit.ok ? 'AÇIK' : 'HATA'});
      yanitla(yanit.ok);
    } catch {
      await chrome.action.setBadgeText({text: 'HATA'}).catch(() => {});
      yanitla(false);
    }
  })();
  return true;
});

(() => {
  if (globalThis.lumniSesDinleyici === 5) return;
  globalThis.lumniSesDinleyici = 5;

  const HAZIRLIK_SURESI_MS = 4500;
  const YERLESME_SURESI_MS = 1200;
  const TOPLU_MESAJ_ESIGI = 4;
  const MAX_HAZIRLIK_MS = 8000;
  const GORULEN_KIMLIK_SINIRI = 1000;
  const GIRIS_TEKRAR_MS = 10000;
  const normalize = metin => (metin || '').replace(/\s+/g, ' ').trim();
  const hediyeler = new Map();
  const gorulenGirisler = new Map();
  const gorulenKimlikler = new Set();
  let kok = null;
  let oda = null;
  let kapali = false;
  let satirlar = new WeakMap();
  let sonMesaj = 0n;
  let hazirlikBaslangici = 0;
  let hazirlikBitis = 0;
  let yerlesmeBitis = 0;
  let ilkVeriGoruldu = false;
  let katmanGonderildi = false;
  let sonKatmanOlaylari = [];
  let sonKimlikler = {};
  let kaydetZamani = null;
  let hazirlikZamani = null;
  let taraZamani = null;
  let nabizZamani = null;
  let gozlemci = null;
  let sonSatir = null;
  let baslangicHazir = false;
  let kapandi = false;

  function odaAnahtari(adres) {
    const url = new URL(adres);
    return url.searchParams.get('room') || /^\/kanal\/([^/]+)\/?$/.exec(url.pathname)?.[1] || url.pathname;
  }

  function kimlikEkle(kimlik) {
    const anahtar = String(kimlik);
    gorulenKimlikler.add(anahtar);
    while (gorulenKimlikler.size > GORULEN_KIMLIK_SINIRI) gorulenKimlikler.delete(gorulenKimlikler.values().next().value);
  }

  function kimlikKaydet(deger) {
    if (deger > sonMesaj) sonMesaj = deger;
    if (!oda) return;
    const eski = sonKimlikler[oda];
    if (eski && BigInt(eski) >= sonMesaj) return;
    delete sonKimlikler[oda];
    sonKimlikler[oda] = String(sonMesaj);
    // FIFO sırasını koruyup en fazla 50 oda tut.
    const sirali = Object.entries(sonKimlikler);
    while (sirali.length > 50) delete sonKimlikler[sirali.shift()[0]];
    clearTimeout(kaydetZamani);
    kaydetZamani = setTimeout(() => chrome.storage.local.set({sonKimlikler}).catch(() => {}), 300);
  }

  function anindaKaydet() {
    clearTimeout(kaydetZamani);
    kaydetZamani = null;
    if (oda && sonMesaj > 0n) {
      sonKimlikler[oda] = String(sonMesaj);
      chrome.storage.local.set({sonKimlikler}).catch(() => {});
    }
  }

  function renkOku(eleman) {
    const stil = getComputedStyle(eleman.querySelector('bdi') || eleman);
    const renk = stil.color.match(/^rgba?\(\s*(\d+),\s*(\d+),\s*(\d+)(?:,\s*[\d.]+)?\s*\)$/i);
    return renk ? '#' + renk.slice(1, 4).map(n => Number(n).toString(16).padStart(2, '0')).join('') : null;
  }

  function sesMetniniTemizle(metin) {
    const temiz = String(metin || '')
      .replace(/(?:https?:\/\/|www\.)[^\s<>]+/giu, 'bağlantı')
      .replace(/([\p{L}\p{N}])\1{3,}/gu, '$1$1$1')
      .replace(/(?:ha){4,}/giu, 'haha')
      .replace(/\s+/gu, ' ')
      .trim()
      .slice(0, 260);
    return /[\p{L}\p{N}]/u.test(temiz) ? temiz : '';
  }

  function oku(metin, olay) {
    const sesMetni = sesMetniniTemizle(metin);
    if (kapali || !sesMetni) return;
    chrome.runtime.sendMessage({tur: 'oku', metin: sesMetni.slice(0, 460), olay, oda, kimlik: olay.kimlik, surum: 3}).catch(() => {});
  }

  function katmanOlayi(olay) {
    if (olay.tur === 'mesaj') return {tur: 'mesaj', kimlik: String(olay.kimlik), kisi: olay.kisi, ad: olay.ad, renk: olay.renk, mesaj: olay.metin.slice(0, 400)};
    if (olay.tur === 'hediye') return {tur: 'hediye', kisi: olay.kisi, ad: olay.ad, renk: olay.renk, hediye: olay.hediye, adet: olay.adet};
    return {tur: 'giris', kisi: olay.kisi, ad: olay.ad, renk: olay.renk, mesaj: olay.metin};
  }

  function katmanaGonder(olaylar, sifirla = false) {
    if (!kapali) chrome.runtime.sendMessage({tur: 'katman', olaylar: olaylar.map(katmanOlayi), sifirla, oda, surum: 3}).catch(() => {});
  }

  function girisAnahtari(olay) { return normalize(olay.ad).toLocaleLowerCase('tr-TR'); }
  function girisHatirla(olay) {
    const anahtar = girisAnahtari(olay);
    gorulenGirisler.set(anahtar, Date.now());
    if (gorulenGirisler.size > 500) gorulenGirisler.delete(gorulenGirisler.keys().next().value);
  }
  function yeniGirisMi(olay) {
    const an = Date.now();
    const onceki = gorulenGirisler.get(girisAnahtari(olay));
    if (onceki !== undefined && an - onceki < GIRIS_TEKRAR_MS) return false;
    girisHatirla(olay);
    return true;
  }

  function satiriCoz(satir) {
    if (!satir.matches('[data-feed-channel="me"][data-feed-kisi]') || satir.hasAttribute('data-feed-me')) return null;
    const kisi = satir.getAttribute('data-feed-kisi');
    const adElemani = satir.querySelector('[data-person-name]');
    const ad = adElemani?.getAttribute('data-person-name');
    if (!ad) return null;
    const renk = renkOku(adElemani);
    if (satir.hasAttribute('data-olay-satiri')) {
      const metin = normalize(adElemani.nextElementSibling?.textContent);
      return metin === 'kanala geldi' ? {tur: 'giris', kisi, ad, renk, metin} : null;
    }
    const kimlikHam = satir.getAttribute('data-akis-olay');
    if (kimlikHam && /^\d+$/.test(kimlikHam)) {
      const govde = satir.querySelector('[data-feed-mention-tap]') || adElemani.nextElementSibling;
      const metin = normalize(govde?.textContent);
      if (metin && !govde?.matches('[data-testid="akis-medya"]')) return {tur: 'mesaj', kimlik: BigInt(kimlikHam), kisi, ad, renk, metin};
      return null;
    }
    if (!satir.hasAttribute('data-mesaj-menulu') || satir.hasAttribute('data-anket-olgu')) return null;
    const govde = normalize(adElemani.nextElementSibling?.textContent);
    const eslesme = govde.match(/^(?:(?:size|herkese) )?(.+?) (?:ikram etti|gönderdi|ısmarladı|hediye etti)(?: ×(\d+))?$/iu) || govde.match(/^kanala (.+?) geldi(?: ×(\d+))?$/iu);
    if (!eslesme) return null;
    const adet = eslesme[2] ? Number(eslesme[2]) : 1;
    return Number.isSafeInteger(adet) && adet > 0 ? {tur: 'hediye', kisi, ad, renk, hediye: normalize(eslesme[1]).toLocaleLowerCase('tr-TR'), adet} : null;
  }

  function canliGirisleriOku() {
    const girisler = [];
    for (const satir of document.querySelectorAll('[data-olay-yuvasi][data-dolu] [data-olay-satiri]')) {
      const olay = satiriCoz(satir);
      if (olay?.tur === 'giris' && yeniGirisMi(olay)) girisler.push(olay);
    }
    for (const serit of document.querySelectorAll('[data-testid="giris-seridi"]:not([data-cikiyor])')) {
      const adElemani = serit.querySelector('[data-giris-ad]');
      const ad = normalize(adElemani?.textContent);
      if (!ad) continue;
      const olay = {tur: 'giris', kisi: `giris:${ad}`, ad, renk: renkOku(adElemani), metin: 'kanala geldi'};
      if (yeniGirisMi(olay)) girisler.push(olay);
    }
    return girisler;
  }

  function hediyeyiZamanla(olay, adet) {
    const anahtar = `${olay.kisi}:${olay.hediye}`;
    const onceki = hediyeler.get(anahtar);
    if (onceki) clearTimeout(onceki.zaman);
    const toplam = (onceki?.toplam || 0) + adet;
    const zaman = setTimeout(() => {
      hediyeler.delete(anahtar);
      oku(`${olay.ad} ${toplam} ${olay.hediye} gönderdi. Teşekkürler, ${olay.ad}.`, {tur: 'hediye', kisi: olay.kisi, ad: olay.ad, renk: olay.renk, hediye: olay.hediye, adet: toplam});
    }, 5500);
    hediyeler.set(anahtar, {toplam, zaman});
  }

  function hazirMi() {
    const an = Date.now();
    return an >= hazirlikBitis && (!ilkVeriGoruldu || an >= yerlesmeBitis || an - hazirlikBaslangici >= MAX_HAZIRLIK_MS);
  }

  function hazirlikAlo() {
    if (kapandi || !kok || kapali || katmanGonderildi) return;
    if (!hazirMi()) {
      clearTimeout(hazirlikZamani);
      const hedef = Math.min(Math.max(hazirlikBitis, yerlesmeBitis), hazirlikBaslangici + MAX_HAZIRLIK_MS);
      hazirlikZamani = setTimeout(() => tara(), Math.max(0, hedef - Date.now()) + 5);
      return;
    }
    katmanGonderildi = true;
    katmanaGonder(sonKatmanOlaylari.slice(-7), true);
  }

  function hazirligiBaslat() {
    hazirlikBaslangici = Date.now();
    hazirlikBitis = hazirlikBaslangici + HAZIRLIK_SURESI_MS;
    yerlesmeBitis = 0;
    ilkVeriGoruldu = false;
    katmanGonderildi = false;
    sonKatmanOlaylari = [];
    clearTimeout(hazirlikZamani);
    hazirlikZamani = setTimeout(() => tara(), HAZIRLIK_SURESI_MS + 5);
  }

  function odaYukle(yeniOda) {
    oda = yeniOda;
    sonMesaj = 0n;
    satirlar = new WeakMap();
    gorulenKimlikler.clear();
    gorulenGirisler.clear();
    sonSatir = null;
    const sakli = sonKimlikler[oda];
    if (sakli && /^\d+$/.test(sakli)) sonMesaj = BigInt(sakli);
    hazirligiBaslat();
  }

  function tara() {
    if (kapandi || !baslangicHazir) return;
    const yeniOda = odaAnahtari(location.href);
    const yeniKok = document.querySelector('[data-akis-satirlari]');
    const yayinda = globalThis.__lumniArkaPlanModu === true || [...document.querySelectorAll('button')].some(e => [e.getAttribute('aria-label'), e.getAttribute('title'), e.textContent].some(metin => metin?.trim() === 'Yayını bitir'));
    if (!yeniKok || !yayinda || kapali) {
      kok = null;
      return;
    }
    if (oda !== yeniOda) odaYukle(yeniOda);
    if (kok !== yeniKok) {
      kok = yeniKok;
      sonSatir = null;
      satirlar = new WeakMap();
      hazirligiBaslat();
    }
    const liste = Array.from(yeniKok.children).filter(e => e.matches('[data-feed-channel="me"]'));
    const sonKonum = liste.indexOf(sonSatir);
    const hazir = hazirMi();
    const sonMesajBaslangic = sonMesaj;
    const yeniMesajlar = [];
    const gorunenler = [];
    for (let i = 0; i < liste.length; i++) {
      const satir = liste[i];
      const olay = satiriCoz(satir);
      if (!olay) continue;
      const onceki = satirlar.get(satir);
      satirlar.set(satir, olay);
      if (olay.tur === 'mesaj') {
        const kimlik = String(olay.kimlik);
        if (!hazir) {
          kimlikEkle(kimlik);
          kimlikKaydet(olay.kimlik);
          gorunenler.push(olay);
          continue;
        }
        if (!onceki && olay.kimlik > sonMesajBaslangic && !gorulenKimlikler.has(kimlik)) yeniMesajlar.push({olay, kimlik});
        if (olay.kimlik > sonMesaj) kimlikKaydet(olay.kimlik);
      } else if (!hazir) {
        gorunenler.push(olay);
        if (olay.tur === 'giris') girisHatirla(olay);
      } else if (olay.tur === 'giris') {
        const yeniSatir = sonSatir === null || sonKonum !== -1 && i > sonKonum;
        const sonlaraYakin = sonKonum !== -1 && i >= Math.max(0, sonKonum - 3);
        if (!onceki && (yeniSatir || sonlaraYakin) && yeniGirisMi(olay)) katmanaGonder([olay]);
      } else {
        const fark = onceki?.tur === 'hediye' && onceki.hediye === olay.hediye && onceki.kisi === olay.kisi ? olay.adet - onceki.adet : !onceki ? olay.adet : 0;
        if (fark > 0) hediyeyiZamanla(olay, fark);
      }
    }
    if (!hazir) {
      gorunenler.push(...canliGirisleriOku());
      if (gorunenler.length) {
        ilkVeriGoruldu = true;
        yerlesmeBitis = Math.min(Date.now() + YERLESME_SURESI_MS, hazirlikBaslangici + MAX_HAZIRLIK_MS);
        sonKatmanOlaylari = gorunenler.slice(-7);
      }
      hazirlikAlo();
    } else if (!katmanGonderildi) {
      hazirlikAlo();
    } else if (yeniMesajlar.length > TOPLU_MESAJ_ESIGI) {
      // Çoklu ekleme genellikle yukarı kaydırma veya geçmişin sonradan yüklenmesidir.
      for (const kayit of yeniMesajlar) {
        kimlikEkle(kayit.kimlik);
        kimlikKaydet(kayit.olay.kimlik);
      }
    } else {
      for (const {olay, kimlik} of yeniMesajlar) {
        if (gorulenKimlikler.has(kimlik)) continue;
        kimlikEkle(kimlik);
        oku(`${olay.ad} dedi ki, ${olay.metin}`, {tur: 'mesaj', kimlik, kisi: olay.kisi, ad: olay.ad, renk: olay.renk, mesaj: olay.metin.slice(0, 400)});
        kimlikKaydet(olay.kimlik);
      }
    }
    if (hazir && katmanGonderildi) {
      const yeniGirisler = canliGirisleriOku();
      if (yeniGirisler.length) katmanaGonder(yeniGirisler);
    }
    sonSatir = liste.at(-1) || null;
  }

  function nabiz() {
    if (kok && !kapali) chrome.runtime.sendMessage({tur: 'nabiz', oda, surum: 3}).catch(() => {});
  }

  async function baslat() {
    const veri = await chrome.storage.local.get(['okuyucuKapali', 'sonKimlikler']).catch(() => ({}));
    kapali = veri.okuyucuKapali === true;
    const hamKimlikler = veri.sonKimlikler && typeof veri.sonKimlikler === 'object' && !Array.isArray(veri.sonKimlikler) ? Object.entries(veri.sonKimlikler) : [];
    sonKimlikler = Object.fromEntries(hamKimlikler.filter(([anahtar, deger]) => typeof anahtar === 'string' && typeof deger === 'string' && /^\d+$/.test(deger)).slice(-50));
    odaYukle(odaAnahtari(location.href));
    baslangicHazir = true;
    tara();
    nabiz();
    nabizZamani = setInterval(nabiz, 15000);
    chrome.storage.onChanged.addListener(degisiklik => {
      if (degisiklik.okuyucuKapali) {
        kapali = degisiklik.okuyucuKapali.newValue === true;
        tara();
      }
      if (degisiklik.sonKimlikler?.newValue) sonKimlikler = degisiklik.sonKimlikler.newValue;
    });
  }

  function kapat() {
    if (kapandi) return;
    kapandi = true;
    gozlemci?.disconnect();
    clearInterval(nabizZamani);
    clearTimeout(hazirlikZamani);
    clearTimeout(taraZamani);
    clearTimeout(kaydetZamani);
    for (const hediye of hediyeler.values()) clearTimeout(hediye.zaman);
    hediyeler.clear();
    anindaKaydet();
  }

  gozlemci = new MutationObserver(() => {
    clearTimeout(taraZamani);
    taraZamani = setTimeout(tara, 160);
  });
  let basladi = false;
  function gozlemBaslat() {
    if (basladi || kapandi || !document.body) return;
    basladi = true;
    gozlemci.observe(document.body, {childList: true, subtree: true, characterData: true});
    void baslat();
  }
  if (document.body) gozlemBaslat();
  else {
    document.addEventListener('DOMContentLoaded', gozlemBaslat, {once: true});
    window.addEventListener('load', gozlemBaslat, {once: true});
  }
  window.addEventListener('pagehide', kapat, {once: true});
  window.addEventListener('beforeunload', kapat, {once: true});
})();

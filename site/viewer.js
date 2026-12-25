// 站內 PDF 檢視：手機或從主畫面開啟時使用，避免 PDF 佔掉整個畫面而回不來
let lib, el, doc, task, io, seq = 0, zoom = 1, file, bytes;
const base = new URL('vendor/pdfjs/', import.meta.url).href;

function shell() {
  if (el) return;
  el = document.createElement('div'); el.id = 'pv'; el.hidden = true;
  el.setAttribute('role', 'dialog'); el.setAttribute('aria-modal', 'true'); el.setAttribute('aria-label', 'PDF 檢視');
  el.innerHTML = '<div class="pvb"><button id="pvx">← 返回</button><span id="pvn" aria-live="polite"></span><button id="pvo" aria-label="縮小">−</button><button id="pvi" aria-label="放大">＋</button><button id="pvs" hidden>分享</button></div><div id="pvp" tabindex="0"></div>';
  document.body.append(el);
  el.querySelector('#pvx').onclick = () => history.back();
  el.querySelector('#pvo').onclick = () => rescale(Math.max(1, zoom / 1.35));
  el.querySelector('#pvi').onclick = () => rescale(Math.min(4, zoom * 1.35));
  el.querySelector('#pvs').onclick = () => navigator.share({ files: [file] }).catch(() => {});
  addEventListener('popstate', () => { if (!el.hidden) close(); });
  addEventListener('keydown', e => { if (e.key === 'Escape' && !el.hidden) history.back(); });
  let w = innerWidth; addEventListener('resize', () => { if (!el.hidden && innerWidth !== w) { w = innerWidth; rescale(zoom); } });
  el.querySelector('#pvp').addEventListener('scroll', count, { passive: true });
}
function close() {
  seq++; el.hidden = true; document.documentElement.classList.remove('pvopen');
  io?.disconnect(); task?.destroy(); task = doc = file = null; el.querySelector('#pvp').innerHTML = '';
}
const box = () => el.querySelector('#pvp');
function current() {
  const b = box(), y = b.scrollTop + b.clientHeight * .35; let n = 1;
  for (const p of b.children) { if (p.offsetTop > y) break; n = +p.dataset.n || n; }
  return n;
}
function count() { if (doc) el.querySelector('#pvn').textContent = `第 ${current()}／${doc.numPages} 頁`; }

export async function open(url, page, title) {
  shell(); const me = ++seq; zoom = 1;
  history.pushState({ pv: 1 }, '', location.href);
  el.hidden = false; document.documentElement.classList.add('pvopen');
  el.querySelector('#pvs').hidden = true; el.querySelector('#pvn').textContent = '載入中…'; box().innerHTML = ''; el.querySelector('#pvx').focus();
  try {
    if (!lib) { lib = await import('./vendor/pdfjs/pdf.min.mjs'); lib.GlobalWorkerOptions.workerSrc = base + 'pdf.worker.min.mjs'; }
    const r = await fetch(url); if (!r.ok) throw new Error(r.status);
    bytes = await r.arrayBuffer(); if (me !== seq) return;
    const f = new File([bytes.slice(0)], title.replace(/[\\/:*?"<>|]/g, ' ').trim().slice(0, 80) + '.pdf', { type: 'application/pdf' });
    task = lib.getDocument({ data: bytes, cMapUrl: base + 'cmaps/', cMapPacked: true, standardFontDataUrl: base + 'standard_fonts/', isEvalSupported: false });
    const d = await task.promise; if (me !== seq) return;
    doc = d; file = f; el.querySelector('#pvs').hidden = !navigator.canShare?.({ files: [f] });
    await layout(page);
  } catch (e) {
    if (me !== seq) return;
    el.querySelector('#pvn').textContent = ''; box().innerHTML = '<p class="pve">PDF 載入失敗，請確認網路後按「返回」再試一次。</p>';
  }
}
async function layout(page) {
  const me = seq, b = box(), v = (await doc.getPage(page > doc.numPages ? 1 : page)).getViewport({ scale: 1 });
  if (me !== seq) return;
  const w = Math.min(b.clientWidth - 12, 900) * zoom;
  io?.disconnect(); b.innerHTML = '';
  for (let n = 1; n <= doc.numPages; n++) {
    const p = document.createElement('div'); p.className = 'pvg'; p.dataset.n = n;
    p.style.width = w + 'px'; p.style.height = w * v.height / v.width + 'px'; b.append(p);
  }
  io = new IntersectionObserver(es => es.forEach(e => e.isIntersecting ? paint(e.target) : wipe(e.target)), { root: b, rootMargin: '600px 0px' });
  b.scrollTop = b.children[Math.min(page, doc.numPages) - 1].offsetTop - 6;
  [...b.children].forEach(p => io.observe(p)); count();
}
async function paint(p) {
  if (p.dataset.on) return; p.dataset.on = 1;
  const me = seq, pg = await doc.getPage(+p.dataset.n).catch(() => null);
  if (!pg || me !== seq || !p.dataset.on) return;
  const w = p.clientWidth, v0 = pg.getViewport({ scale: 1 });
  p.style.height = w * v0.height / v0.width + 'px';
  const px = Math.min(w * Math.min(devicePixelRatio || 1, 3) * (zoom > 1 ? 1 : 1.3), 2600), v = pg.getViewport({ scale: px / v0.width });
  const c = document.createElement('canvas'); c.width = v.width; c.height = v.height;
  try { p.rt = pg.render({ canvasContext: c.getContext('2d'), viewport: v }); await p.rt.promise; } catch { return; }
  if (p.dataset.on && p.isConnected) p.replaceChildren(c);
}
function wipe(p) { if (!p.dataset.on) return; delete p.dataset.on; p.rt?.cancel(); const c = p.querySelector('canvas'); if (c) c.width = c.height = 0; p.replaceChildren(); }
function rescale(z) { if (!doc) return; const n = current(); zoom = z; layout(n); }

// Service worker giải mã trang mặt bằng CIG ngay trong trình duyệt (bản riêng của vỏ web tiến độ:
// khoá lưu ở IndexedDB 'cig-khoa' để không đè khoá của web tiến độ cùng tên miền).
// Trên GitHub chỉ có trang.enc và anh/**/*.enc (AES-GCM 256, 12 byte đầu là IV). Khoá nằm trong IndexedDB của trình duyệt
// sau khi nhập đúng mật khẩu; bấm "Khoá lại" là xoá.
const DB = 'cig-khoa';
const STORE = 'k';
const LOAI = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8', '.jpg': 'image/jpeg', '.glb': 'model/gltf-binary' };
let khoa = null;

function moDb() {
  return new Promise((res, rej) => {
    const r = indexedDB.open(DB, 1);
    r.onupgradeneeded = () => r.result.createObjectStore(STORE);
    r.onsuccess = () => res(r.result);
    r.onerror = () => rej(r.error);
  });
}
async function dbLam(che, viec) {
  const db = await moDb();
  return new Promise((res, rej) => {
    const t = db.transaction(STORE, che);
    const q = viec(t.objectStore(STORE));
    t.oncomplete = () => res(q && q.result);
    t.onerror = () => rej(t.error);
  });
}
const luuKhoa = (raw) => dbLam('readwrite', (s) => s.put(raw, 'raw'));
const docKhoa = () => dbLam('readonly', (s) => s.get('raw')).catch(() => null);
const xoaKhoa = () => dbLam('readwrite', (s) => s.delete('raw')).catch(() => null);

async function layKhoa() {
  if (khoa) return khoa;
  const raw = await docKhoa();
  if (!raw) return null;
  khoa = await crypto.subtle.importKey('raw', raw, 'AES-GCM', false, ['decrypt']);
  return khoa;
}

self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', (e) => e.waitUntil(self.clients.claim()));

self.addEventListener('message', (e) => {
  const d = e.data || {};
  const tra = (m) => e.source && e.source.postMessage(m);
  if (d.loai === 'khoa') {
    e.waitUntil((async () => { await luuKhoa(d.raw); khoa = null; await layKhoa(); tra({ loai: 'san-sang' }); })());
  } else if (d.loai === 'khoa-lai') {
    e.waitUntil((async () => { khoa = null; await xoaKhoa(); tra({ loai: 'da-khoa' }); })());
  } else if (d.loai === 'hoi') {
    e.waitUntil((async () => tra({ loai: 'tra-loi', coKhoa: !!(await layKhoa()) }))());
  }
});

// Nút "Khoá lại" chèn vào trang sau khi giải mã
const NUT = `<button id="__khoa_lai" type="button" style="position:fixed;left:14px;bottom:14px;z-index:2147483647;
font:500 13px Inter,system-ui,sans-serif;padding:8px 14px;border:1px solid #0b0d0c;background:#f6f8f7;color:#0b0d0c;
border-radius:0;cursor:pointer">Khoá lại</button><script>(function(){var b=document.getElementById('__khoa_lai');
b.onclick=function(){navigator.serviceWorker.ready.then(function(r){navigator.serviceWorker.addEventListener('message',
function(e){if(e.data&&e.data.loai==='da-khoa')location.replace('./');});r.active.postMessage({loai:'khoa-lai'});});};})();</script>`;

self.addEventListener('fetch', (e) => {
  const u = new URL(e.request.url);
  if (u.origin !== location.origin) return;
  const goc = new URL(self.registration.scope).pathname;
  if (!u.pathname.startsWith(goc)) return;
  const rel = u.pathname.slice(goc.length);
  const laTrang = rel === 'trang.html';
  const laAnh = rel.startsWith('anh/') && /\.(jpg|js|glb)$/.test(rel); // glb: mô hình 3D (bao cà phê)
  if (!laTrang && !laAnh) return;
  e.respondWith((async () => {
    const veCua = () => (laTrang ? Response.redirect(self.registration.scope, 302) : new Response('', { status: 401 }));
    const k = await layKhoa();
    if (!k) return veCua();
    const f = await fetch(goc + (laTrang ? 'trang.enc' : rel + '.enc'), { cache: 'no-cache' });
    if (!f.ok) return new Response('', { status: f.status });
    const b = new Uint8Array(await f.arrayBuffer());
    let ro;
    try {
      ro = await crypto.subtle.decrypt({ name: 'AES-GCM', iv: b.slice(0, 12) }, k, b.slice(12));
    } catch {
      khoa = null; await xoaKhoa(); // mật khẩu đã đổi -> bắt nhập lại
      return veCua();
    }
    if (laTrang) {
      const html = new TextDecoder().decode(ro).replace('</body>', NUT + '</body>');
      return new Response(html, { headers: { 'Content-Type': LOAI['.html'], 'Cache-Control': 'no-store' } });
    }
    return new Response(ro, { headers: { 'Content-Type': LOAI[rel.slice(rel.lastIndexOf('.'))], 'Cache-Control': 'no-store' } });
  })());
});

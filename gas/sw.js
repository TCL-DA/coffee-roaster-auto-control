// Service worker giải mã trang tính lưu lượng gas ngay trong trình duyệt (bản riêng của vỏ web tiến độ:
// khoá lưu ở IndexedDB 'gas-khoa' để không đè khoá của các web khác cùng tên miền).
// Trên GitHub chỉ có trang.enc và anh/**/*.enc (AES-GCM 256, 12 byte đầu là IV). Khoá nằm trong IndexedDB của trình duyệt
// sau khi nhập đúng mật khẩu; bấm "Khoá lại" là xoá.
// Bảo mật 30/11: khoá cất dạng CryptoKey KHÔNG xuất được (extractable = false) -> mở công cụ nhà phát triển cũng không đọc ra
// được byte khoá; tự khoá lại sau HAN_MS (8 giờ) kể từ lúc nhập mật khẩu.
const DB = 'gas-khoa';
// Khoá xáo byte mô hình 3D — phải TRÙNG KHOA_XAO trong nguon/index.html
const KHOA_XAO = new Uint8Array([0x5a, 0x13, 0xc7, 0x8e, 0x21, 0xf4, 0x6b, 0x09, 0xd2, 0x77, 0x3e, 0xa1, 0x90, 0x4c, 0xe5, 0x18,
  0x67, 0xbb, 0x02, 0x9d, 0x3a, 0xc1, 0x56, 0xef, 0x84, 0x2b, 0x71, 0x0e, 0xd9, 0x45, 0xa8, 0x36]);
const STORE = 'k';
const HAN_MS = 8 * 3600 * 1000;   // tự khoá lại sau 8 giờ
const LOAI = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8', '.jpg': 'image/jpeg', '.glb': 'model/gltf-binary' };
let khoa = null, hetHan = 0;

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
const luuBan = (ban) => dbLam('readwrite', (s) => s.put(ban, 'raw'));
const nhapKhoa = (raw) => crypto.subtle.importKey('raw', raw, 'AES-GCM', false, ['decrypt']);   // không xuất được
const luuKhoa = async (raw) => luuBan({ k: await nhapKhoa(raw), t: Date.now() });
const docKhoa = () => dbLam('readonly', (s) => s.get('raw')).catch(() => null);
const xoaKhoa = () => dbLam('readwrite', (s) => s.delete('raw')).catch(() => null);

async function layKhoa() {
  if (khoa && Date.now() < hetHan) return khoa;
  khoa = null;
  let ban = await docKhoa();
  if (!ban) return null;
  if (ban instanceof ArrayBuffer || ArrayBuffer.isView(ban)) {   // bản cũ (byte thô): đổi sang CryptoKey không xuất được
    ban = { k: await nhapKhoa(ban), t: Date.now() }; await luuBan(ban);
  }
  if (!ban.k || !(Date.now() - ban.t < HAN_MS)) { await xoaKhoa(); return null; }   // quá 8 giờ -> bắt nhập lại
  khoa = ban.k; hetHan = ban.t + HAN_MS;
  return khoa;
}

self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', (e) => e.waitUntil(self.clients.claim()));

self.addEventListener('message', (e) => {
  const d = e.data || {};
  const tra = (m) => e.source && e.source.postMessage(m);
  // 07/12: lỗi (IndexedDB, importKey…) cũng phải trả lời, kèm 'loi' — im lặng là trang quay mãi "đang mở mô hình"
  const lam = (traLoi, viec) => e.waitUntil(viec().catch((err) => tra({ loai: traLoi, loi: String(err && err.message || err) })));
  if (d.loai === 'khoa') {
    lam('san-sang', async () => { await luuKhoa(d.raw); khoa = null; if (!(await layKhoa())) throw new Error('không cất được khoá'); tra({ loai: 'san-sang' }); });
  } else if (d.loai === 'khoa-lai') {
    lam('da-khoa', async () => { khoa = null; hetHan = 0; await xoaKhoa(); tra({ loai: 'da-khoa' }); });
  } else if (d.loai === 'hoi') {
    lam('tra-loi', async () => tra({ loai: 'tra-loi', coKhoa: !!(await layKhoa()) }));
  }
});

// Nút "Khoá lại" chèn vào trang sau khi giải mã
const NUT = `<button id="__khoa_lai" type="button" style="position:fixed;left:14px;bottom:14px;z-index:2147483647;
font:500 13px Inter,system-ui,sans-serif;padding:8px 14px;border:1px solid #0b0d0c;background:#f6f8f7;color:#0b0d0c;
border-radius:0;cursor:pointer">Khoá lại</button><script>(function(){var b=document.getElementById('__khoa_lai');
b.onclick=function(){navigator.serviceWorker.ready.then(function(r){navigator.serviceWorker.addEventListener('message',
function(e){if(e.data&&e.data.loai==='da-khoa')location.replace('./');});r.active.postMessage({loai:'khoa-lai'});});};
var con=__CON_MS__;if(con>0)setTimeout(function(){b.onclick();},Math.min(con,2147483000));
var cuoi=Date.now();['pointerdown','pointermove','keydown','wheel','touchstart'].forEach(function(t){addEventListener(t,function(){cuoi=Date.now();},{capture:true,passive:true});});
setInterval(function(){if(Date.now()-cuoi>__RANH_MS__)b.onclick();},30000);})();</script>`;
const RANH_MS = 60 * 60 * 1000;   // bỏ máy không thao tác 60 phút -> tự khoá lại

self.addEventListener('fetch', (e) => {
  const u = new URL(e.request.url);
  if (u.origin !== location.origin) return;
  const goc = new URL(self.registration.scope).pathname;
  if (!u.pathname.startsWith(goc)) return;
  const rel = u.pathname.slice(goc.length);
  const laTrang = rel === 'trang.html';
  const laAnh = rel.startsWith('anh/') && /\.(jpg|js|glb)$/.test(rel); // glb: mô hình 3D (bao cà phê)
  const laMoHinh = rel.endsWith('.glb');
  if (!laTrang && !laAnh) return;
  // Không cho nhúng trang vào iframe / object của trang khác (lấy nội dung qua khung)
  if (['iframe', 'frame', 'object', 'embed'].includes(e.request.destination)) {
    e.respondWith(new Response('', { status: 403 }));
    return;
  }
  // Mô hình 3D chỉ trả cho trang (fetch có header X-GAS-Tai); gõ thẳng đường dẫn / tải trực tiếp -> 403
  if (laMoHinh && e.request.headers.get('X-GAS-Tai') !== '1') {
    e.respondWith(new Response('', { status: 403 }));
    return;
  }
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
      // Trang (vd PA6) có '</body>' trong chuỗi JS (cửa sổ phụ) -> chèn nút vào thẻ </body> CUỐI CÙNG, không phải thẻ đầu
      const goc0 = new TextDecoder().decode(ro), vt = goc0.lastIndexOf('</body>');
      const nut = NUT.replace('__CON_MS__', String(Math.max(1000, hetHan - Date.now()))).replace('__RANH_MS__', String(RANH_MS));
      const html = vt < 0 ? goc0 + nut : goc0.slice(0, vt) + nut + goc0.slice(vt);
      return new Response(html, { headers: { 'Content-Type': LOAI['.html'], 'Cache-Control': 'no-store',
        'X-Frame-Options': 'DENY', 'Content-Security-Policy': "frame-ancestors 'none'", 'Referrer-Policy': 'no-referrer',
        'X-Robots-Tag': 'noindex, nofollow, noarchive, nosnippet, noimageindex, noai, noimageai' } });
    }
    if (laMoHinh) {
      // Xáo byte (XOR) trước khi đưa cho trang: lưu từ tab Network về sẽ không mở được. Khoá trùng KHOA_XAO trong trang.
      const x = new Uint8Array(ro);
      for (let i = 0; i < x.length; i++) x[i] ^= KHOA_XAO[i & 31];
      return new Response(x, { headers: { 'Content-Type': 'application/octet-stream', 'Cache-Control': 'no-store' } });
    }
    return new Response(ro, { headers: { 'Content-Type': LOAI[rel.slice(rel.lastIndexOf('.'))], 'Cache-Control': 'no-store' } });
  })());
});

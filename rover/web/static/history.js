// Trang Lịch sử: chỉ đọc qua HTTP, không mở WebSocket nên không thể gửi lệnh nào cho xe.
const $ = id => document.getElementById(id);
let current = null;   // id của lần lái đang mở

const clock = s => { s = Math.max(0, Math.floor(s)); return `${String(Math.floor(s / 60)).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`; };
// Giờ máy chủ gửi là giờ địa phương không kèm múi giờ, nên tách chữ ra chứ không qua Date để khỏi bị lệch giờ.
const dateText = iso => { const [d, t] = iso.split('T'), [y, m, day] = d.split('-'); return `${day}/${m}/${y} ${t}`; };
const duration = s => s.duration_s === null ? 'không có giờ kết thúc' : clock(s.duration_s);

function element(tag, text, className = '') {
  const e = document.createElement(tag);
  e.textContent = text; e.className = className;
  return e;
}

// Đọc dữ liệu; hỏng thì hiện câu báo lỗi kèm nút Thử lại đúng việc vừa hỏng, rồi trả null.
async function read(url, retry) {
  let text;
  try {
    const answer = await fetch(url, { cache: 'no-store' }), data = await answer.json();
    if (answer.ok) { $('error').hidden = true; return data; }
    text = data.error;
  } catch { text = 'Không kết nối được máy chủ'; }
  $('errtext').textContent = text; $('error').hidden = false; $('retry').onclick = retry;
  return null;
}

async function loadList() {
  const data = await read('/api/sessions', loadList);
  if (!data) return;
  if (!data.sessions.length) { $('list').replaceChildren(element('p', 'Chưa có lần lái nào.')); return; }
  $('list').replaceChildren(...data.sessions.map(s => {
    const b = element('button', '');
    b.dataset.id = s.id;
    b.append(element('b', `${s.operator} · ${s.vehicle}`), element('span', duration(s)),
             element('span', dateText(s.started_at), 'dim wide'), element('span', s.end_reason ?? '', 'dim wide'));
    b.onclick = () => openSession(s.id);
    return b;
  }));
  markCurrent();
}

function markCurrent() {
  for (const b of $('list').querySelectorAll('button')) b.toggleAttribute('aria-current', b.dataset.id === String(current));
}

async function openSession(id) {
  current = id; markCurrent();
  const data = await read(`/api/sessions/${encodeURIComponent(id)}`, () => openSession(id));
  if (!data || current !== id) return;   // đã bấm sang lần lái khác trong lúc chờ
  const s = data.session;
  $('hint').hidden = true; $('session').hidden = false;
  $('title').textContent = `${s.operator} lái ${s.vehicle}, ${dateText(s.started_at)}, ${duration(s)}`;
  $('log').replaceChildren(...data.events.map(([at, text]) => element('div', `${clock(at)}  ${text}`)));
  if (matchMedia('(max-width: 940px)').matches) $('detail').scrollIntoView({ behavior: 'smooth' });
}

$('refresh').onclick = loadList;
loadList();

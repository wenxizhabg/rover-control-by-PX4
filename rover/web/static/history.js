'use strict';

const notice = document.getElementById('notice');
const list = document.getElementById('sessions');
const detail = document.getElementById('detail');
let selected;

function node(tag, text) {
  const el = document.createElement(tag);
  el.textContent = text;
  return el;
}

async function read(path) {
  const response = await fetch(path, {cache:'no-store'});
  const data = await response.json();
  if (!response.ok) throw new Error(data.error);
  return data;
}

async function openSession(id) {
  selected = id;
  detail.replaceChildren(node('p', 'Đang tải phiên…'));
  try {
    const row = await read('/api/sessions/' + encodeURIComponent(id));
    if (selected !== id) return;
    const events = document.createElement('ul');
    for (const event of row.events) events.append(node('li', event.at + ' · ' + event.text));
    detail.replaceChildren(node('h2', row.operator + ' · ' + row.vehicle),
      node('p', row.started_at + ' → ' + row.ended_at),
      node('p', row.duration_s + ' giây · ' + (row.end_reason || 'Không có lý do')),
      events);
  } catch (error) {
    if (selected === id) detail.replaceChildren(node('p', error.message));
  }
}

async function load() {
  try {
    const data = await read('/api/sessions');
    notice.textContent = data.warning || (data.sessions.length ? '' : 'Chưa có phiên đã kết thúc.');
    for (const row of data.sessions) {
      const button = node('button', row.operator + ' · ' + row.vehicle + ' · ' + row.started_at);
      button.onclick = () => openSession(row.id);
      list.append(button);
    }
  } catch (error) {
    notice.textContent = error.message;
  }
}

load();

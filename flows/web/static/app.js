'use strict';
const $ = id => document.getElementById(id);
let strategies = [], snapshot = null, editing = null, refreshing = false;
const labels = {queued:'等待可用节点',running:'执行中',done:'完成',failed:'失败',expired:'已过期',cancelled:'已取消',pending:'待核验',verified:'已核验',rejected:'已剔除'};
const escapeHTML = value => String(value ?? '—').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
async function api(path, method='GET', body) {
  const headers = {'Content-Type':'application/json'};
  if ($('token').value) headers.Authorization = `Bearer ${$('token').value}`;
  const response = await fetch(path, {method, headers, body:body === undefined ? undefined:JSON.stringify(body)});
  const data = await response.json();
  if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : JSON.stringify(data.detail));
  return data;
}
function notify(error) { $('message').textContent = error.message || String(error); }
function renderQuotes() {
  const filter = $('quote-filter').value;
  $('quotes').innerHTML = snapshot.quotes.filter(q => filter === 'all' || q.status === filter).map(q => {
    const b = q.body;
    return `<tr><td>${escapeHTML(b.origin)} ↔ ${escapeHTML(b.destination)}<small>${escapeHTML(b.source)} · 行李 ${escapeHTML(b.baggage)}</small></td><td>${escapeHTML(b.outbound_date)}<br>${escapeHTML(b.return_date)}</td><td>${escapeHTML(b.currency)} ${escapeHTML(b.amount)}<small>整笔 / ${escapeHTML(b.adults)} 名成人</small></td><td>${escapeHTML(labels[q.status])}<small>${escapeHTML(q.reason)}</small></td><td>${escapeHTML(new Date(b.collected_at).toLocaleString())}</td></tr>`;
  }).join('') || '<tr><td colspan="5">暂无报价。公开接口调研中，自动采集尚未接通。</td></tr>';
}
async function refresh() {
  if (refreshing) return;
  refreshing = true;
  try {
    [strategies, snapshot] = await Promise.all([api('/api/strategies'),api('/api/status')]);
    $('message').textContent = '';
    $('collection-info').textContent = snapshot.collection.message;
    $('strategy-count').textContent = strategies.length;
    $('node-count').textContent = snapshot.nodes.filter(n => n.online).length;
    $('task-count').textContent = (snapshot.task_counts.queued || 0) + (snapshot.task_counts.running || 0);
    const month = new Date().toISOString().slice(0,7);
    $('usage-count').textContent = `${snapshot.usage.find(u=>u.month===month)?.requests || 0} / ${snapshot.budget}`;
    $('strategies').innerHTML = strategies.map(s=>`<article class="route"><span class="pill">${s.body.enabled?'监控中':'已暂停'}</span><p>${escapeHTML(s.body.name)}</p><strong>${escapeHTML(s.body.origins.join(' / '))} ↔ ${escapeHTML(s.body.destinations.join(' / '))}</strong><p>${escapeHTML(s.body.start_date)} — ${escapeHTML(s.body.end_date)} · 停留 ${s.body.min_stay}–${s.body.max_stay} 天<br>${s.body.stops===0?'直飞':'一次中转'} · 每 ${s.body.interval_minutes} 分钟查询</p><button data-action="edit" data-id="${s.id}">编辑</button><button data-action="run" data-id="${s.id}">立即查询</button><button data-action="toggle" data-id="${s.id}">${s.body.enabled?'暂停':'恢复'}</button></article>`).join('') || '<p class="muted">还没有策略。在右侧设置第一条往返航线。</p>';
    $('nodes').textContent = snapshot.nodes.map(n=>`${n.id} · ${n.online?'在线':'离线'} · 最后心跳 ${new Date(n.heartbeat*1000).toLocaleString()}${JSON.parse(n.channels).length?'':(snapshot.collection.state==='research'?' · 暂无自动采集适配器':' · 未配置渠道密钥')}`).join('；') || '尚无采集节点连接';
    $('tasks').innerHTML = snapshot.tasks.map(t=>`<tr><td>${escapeHTML(t.query.origin)} ↔ ${escapeHTML(t.query.destination)}<small>${escapeHTML(t.query.start_date)} — ${escapeHTML(t.query.end_date)} · 停留 ${escapeHTML(t.query.stay)} 天<br>${escapeHTML(t.id.slice(0,10))} · ${escapeHTML(t.query.channel)}</small></td><td>${escapeHTML(labels[t.state])}</td><td>${escapeHTML(t.node)}</td><td>${t.attempts}</td><td>${escapeHTML(t.error || t.waiting_reason || (t.completed ? new Date(t.completed*1000).toLocaleString() : '等待执行'))}</td><td>${['failed','expired'].includes(t.state)?`<button data-retry="${t.id}">重试</button>`:'—'}</td></tr>`).join('') || '<tr><td colspan="6">暂无任务</td></tr>';
    renderQuotes();
  } catch(error) { notify(error); } finally { refreshing = false; }
}
function resetForm() { editing = null; $('strategy-form').reset(); $('form-title').textContent='新增监控'; }
$('connect').onclick = refresh;
$('new').onclick = resetForm;
$('cancel').onclick = resetForm;
$('quote-filter').onchange = () => snapshot && renderQuotes();
$('strategies').onclick = async event => {
  const button = event.target.closest('button[data-action]');
  if (!button) return;
  const s = strategies.find(s=>s.id===button.dataset.id);
  try {
    if (button.dataset.action==='edit') {
      editing=s.id; $('form-title').textContent='编辑监控';
      for (const [key,value] of Object.entries(s.body)) {
        const input=$('strategy-form').elements.namedItem(key);
        if (!input) continue;
        if (input.type==='checkbox') input.checked=value;
        else input.value=Array.isArray(value)?value.join(', '):value;
      }
    } else if(button.dataset.action==='run') {
      const result = await api(`/api/strategies/${s.id}/run`,'POST',{});
      await refresh();
      if (result.message) $('message').textContent = result.message;
    } else {
      await api(`/api/strategies/${s.id}`,'PUT',{...s.body,enabled:!s.body.enabled}); await refresh();
    }
  } catch(error) { notify(error); }
};
$('tasks').onclick = async event => {
  const button = event.target.closest('button[data-retry]');
  if (!button) return;
  button.disabled = true;
  try { await api(`/api/tasks/${button.dataset.retry}/retry`, 'POST', {}); await refresh(); }
  catch(error) { notify(error); button.disabled = false; }
};
$('strategy-form').onsubmit = async event => {
  event.preventDefault();
  const form=event.target;
  const body=editing ? {...strategies.find(s=>s.id===editing).body} : {};
  for (const input of form.elements) {
    if (!input.name) continue;
    body[input.name]=input.type==='checkbox'?input.checked:input.value;
  }
  for (const key of ['origins','destinations','transfer_airports','airlines']) body[key]=body[key].split(/[,，\s]+/).filter(Boolean);
  for (const key of ['min_stay','max_stay','interval_minutes','top_n','stops','max_transfer_minutes']) body[key]=Number(body[key]);
  try { await api(editing?`/api/strategies/${editing}`:'/api/strategies',editing?'PUT':'POST',body); resetForm(); await refresh(); }
  catch(error) { notify(error); }
};
refresh(); setInterval(refresh,15000);

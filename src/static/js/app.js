/* ─── app.js — Core: WebSocket, API, routing, utilities ─── */

let ws = null;
let tasks = {};
let parseData = null;
let historyTimer = null;

/* ─── WebSocket ──────────────────────────────────────── */
function connectWs() {
  const proto = location.protocol === 'https:' ? 'wss:' : 'ws:';
  ws = new WebSocket(`${proto}//${location.host}/ws`);

  ws.onmessage = (e) => {
    const msg = JSON.parse(e.data);
    if (msg.type === 'init') {
      tasks = {};
      (msg.data.tasks || []).forEach(t => tasks[t.id] = t);
      renderTasks();
      updateQueueBadge();
    } else if (msg.type === 'task_added' || msg.type === 'task_update') {
      const t = msg.data;
      tasks[t.id] = t;
      renderTasks();
      updateQueueBadge();
    }
  };

  ws.onclose = () => setTimeout(connectWs, 2000);
  ws.onerror = () => ws.close();
  setInterval(() => { if (ws.readyState === 1) ws.send('ping'); }, 25000);
}

/* ─── API Helper ─────────────────────────────────────── */
async function api(url, opts = {}) {
  const isFormData = opts.body instanceof FormData;
  const fetchOpts = {
    ...opts,
    body: opts.body
      ? (isFormData ? opts.body : JSON.stringify(opts.body))
      : undefined,
  };
  if (!isFormData) {
    fetchOpts.headers = { 'Content-Type': 'application/json', ...(opts.headers || {}) };
  }
  const res = await fetch(url, fetchOpts);
  const ct = res.headers.get('content-type') || '';
  if (ct.includes('application/json')) {
    const data = await res.json();
    if (!res.ok && !data.error) data.error = `服务器错误 (${res.status})`;
    return data;
  }
  const text = await res.text();
  if (!res.ok) return { error: text || `服务器错误 (${res.status})` };
  return { result: text };
}

/* ─── Sidebar Navigation / Hash Routing ──────────────── */
function navigateTo(page) {
  // Update sidebar active state
  document.querySelectorAll('.nav-item').forEach(item => {
    item.classList.toggle('active', item.dataset.page === page);
  });
  // Show/hide pages
  document.querySelectorAll('.page').forEach(p => {
    p.classList.toggle('active', p.id === 'page-' + page);
  });
  // Update hash
  if (location.hash !== '#' + page) {
    history.replaceState(null, '', '#' + page);
  }
  // Trigger page load
  onPageLoad(page);
}

function onPageLoad(page) {
  if (page === 'history') loadHistory();
  if (page === 'queue') renderTasks();
  if (page === 'graph-browse') {
    if (!allGraphs.length) loadGraphs();
    loadGraphStats();
    loadGraphData();
  }
  if (page === 'settings') {
    loadSettingsPage();
    loadLicenseStatus();
  }
  if (page === 'reader') loadBookshelf();
  if (page === 'creation') { loadWhispers(); loadCategories(); loadRadarTopics(); }
  if (page === 'publish') { loadPublishAccounts(); loadPlatforms(); }
  if (page === 'analytics') loadAnalytics();
}

function getCurrentPage() {
  return (location.hash || '#download').replace('#', '') || 'download';
}

function updateQueueBadge() {
  const n = Object.values(tasks).filter(t => t.status === 'downloading' || t.status === 'pending').length;
  const badge = document.getElementById('queue-badge');
  if (badge) badge.textContent = n > 0 ? n : '';
}

/* ─── Inline Messages ────────────────────────────────── */
function showMsg(id, text, type = 'info') {
  const el = document.getElementById(id);
  if (!el) return;
  el.className = `inline-msg show inline-msg-${type}`;
  el.textContent = text;
}

function hideMsg(id) {
  const el = document.getElementById(id);
  if (el) el.className = 'inline-msg';
}

function autoHideMsg(id, type = 'info') {
  if (type === 'success') setTimeout(() => hideMsg(id), 5000);
}

/* ─── Utilities ──────────────────────────────────────── */
function esc(s) {
  const d = document.createElement('div');
  d.textContent = s || '';
  return d.innerHTML;
}

function statusText(s) {
  return { pending: '等待中', downloading: '下载中', completed: '已完成', failed: '失败', cancelled: '已取消' }[s] || s;
}

function formatDuration(sec) {
  if (!sec) return '';
  const h = Math.floor(sec / 3600);
  const m = Math.floor((sec % 3600) / 60);
  const s = sec % 60;
  return h > 0 ? `${h}:${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`
               : `${m}:${String(s).padStart(2, '0')}`;
}

function formatTime(ts) {
  if (!ts) return '-';
  const d = new Date(ts * 1000);
  return d.toLocaleString('zh-CN', { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' });
}

function truncate(s, n) { return s && s.length > n ? s.slice(0, n) + '...' : s; }

/* ─── Modal Helpers ──────────────────────────────────── */
function openModal(id) { document.getElementById(id).classList.add('show'); }
function closeModal(id) { document.getElementById(id).classList.remove('show'); }

/* ─── Copy Path ──────────────────────────────────────── */
function copyPath(btn, path) {
  navigator.clipboard.writeText(path).then(() => {
    btn.classList.add('copied');
    btn.textContent = '\u2713';
    setTimeout(() => { btn.classList.remove('copied'); btn.textContent = '\uD83D\uDCCB'; }, 1500);
  }).catch(() => {
    const ta = document.createElement('textarea');
    ta.value = path; document.body.appendChild(ta); ta.select();
    document.execCommand('copy'); document.body.removeChild(ta);
    btn.classList.add('copied');
    btn.textContent = '\u2713';
    setTimeout(() => { btn.classList.remove('copied'); btn.textContent = '\uD83D\uDCCB'; }, 1500);
  });
}

/* ─── Open Folder ────────────────────────────────────── */
async function openFolder(taskId) {
  const res = await api(`/api/tasks/${taskId}/folder`);
  if (res.error) showMsg('download-msg', res.error, 'error');
}

/* ─── Keyboard Shortcuts ─────────────────────────────── */
document.addEventListener('keydown', (e) => {
  if (e.key === 'Enter' && document.activeElement.id === 'url-input') {
    if (parseData) quickDownload();
    else parseUrl();
  }
  if (e.key === 'Escape') {
    closeModal('settings-modal');
    closeModal('log-modal');
    closeNodeDetail();
    ['graph-modal', 'graph-rel-modal', 'node-modal', 'edge-modal',
     'whisper-modal', 'draft-modal', 'post-modal'].forEach(id => closeModal(id));
  }
});

/* ─── Init ───────────────────────────────────────────── */
document.addEventListener('DOMContentLoaded', () => {
  // Sidebar click handlers
  document.querySelectorAll('.nav-item[data-page]').forEach(item => {
    if (!item.classList.contains('coming-soon')) {
      item.addEventListener('click', () => navigateTo(item.dataset.page));
    }
  });
  // Initial page from hash
  navigateTo(getCurrentPage());
  // WebSocket
  connectWs();
});

window.addEventListener('hashchange', () => navigateTo(getCurrentPage()));

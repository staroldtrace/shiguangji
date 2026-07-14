/* ─── download.js — Download module: parse, download, tasks, history ─── */

async function parseUrl() {
  const url = document.getElementById('url-input').value.trim();
  if (!url) { showMsg('download-msg', '请输入链接', 'error'); return; }

  const btn = document.getElementById('btn-parse');
  btn.disabled = true;
  btn.textContent = '解析中...';
  showMsg('download-msg', '正在解析...', 'info');

  try {
    const fetchCount = document.getElementById('fetch-count')?.value || 50;
    const data = await api('/api/parse', { method: 'POST', body: { url, fetch_count: parseInt(fetchCount) } });
    if (data.error) {
      showMsg('download-msg', data.error, 'error');
      return;
    }
    parseData = data;
    showParseResult(data);
    showMsg('download-msg', '解析成功：' + (data.title || ''), 'success');
    autoHideMsg('download-msg', 'success');
  } catch (e) {
    showMsg('download-msg', '解析请求失败: ' + e.message, 'error');
  } finally {
    btn.disabled = false;
    btn.textContent = '解析';
  }
}

async function quickDownload() {
  const url = document.getElementById('url-input').value.trim();
  if (!url) { showMsg('download-msg', '请输入链接', 'error'); return; }
  await startDownload(url, parseData);
}

async function startDownload(url, info = null) {
  const payload = {
    url,
    format: document.getElementById('format-select').value,
    embed_subtitles: document.getElementById('chk-subs').checked,
    embed_thumbnail: document.getElementById('chk-thumb').checked,
    playlist: document.getElementById('chk-playlist').checked,
    keyword_filter: document.getElementById('keyword-filter').value.trim(),
    download_dir: document.getElementById('custom-download-dir').value.trim(),
    title: info?.title || '',
    thumbnail: info?.thumbnail || '',
    duration: info?.duration || 0,
  };
  try {
    const res = await api('/api/download', { method: 'POST', body: payload });
    if (res.error) { showMsg('download-msg', res.error, 'error'); return; }
    showMsg('download-msg', '已加入下载队列', 'success');
    autoHideMsg('download-msg', 'success');
    navigateTo('queue');
  } catch (e) {
    showMsg('download-msg', '创建下载失败: ' + e.message, 'error');
  }
}

async function cancelTask(id) {
  await api(`/api/tasks/${id}`, { method: 'DELETE' });
}

async function removeTask(id) {
  await api(`/api/tasks/${id}/remove`, { method: 'POST' });
  delete tasks[id];
  renderTasks();
}

function redownload(url) {
  document.getElementById('url-input').value = url;
  navigateTo('download');
  showMsg('download-msg', '链接已填入，点击下载', 'info');
  autoHideMsg('download-msg', 'info');
}

/* ─── Parse Result ───────────────────────────────────── */
function showParseResult(data) {
  const el = document.getElementById('parse-result');
  el.classList.add('show');
  document.getElementById('parse-thumb').src = data.thumbnail || '';
  document.getElementById('parse-title').textContent = data.title || '未知';
  document.getElementById('parse-uploader').textContent =
    `${data.uploader || ''} ${data.duration ? '\u00b7 ' + formatDuration(data.duration) : ''}` +
    (data.is_playlist ? ` \u00b7 播放列表 (${data.playlist_count} 个视频)` : '');
  document.getElementById('parse-desc').textContent = data.description ? data.description.slice(0, 200) : '';

  const tags = document.getElementById('parse-tags');
  tags.innerHTML = '';
  if (data.subtitles?.length) {
    data.subtitles.forEach(s => tags.innerHTML += `<span class="tag">字幕: ${s}</span>`);
  }
  if (data.auto_subtitles?.length) {
    data.auto_subtitles.slice(0, 5).forEach(s => tags.innerHTML += `<span class="tag">自动字幕: ${s}</span>`);
  }

  const entriesEl = document.getElementById('parse-entries');
  if (data.is_playlist && data.entries && data.entries.length > 0) {
    entriesEl.innerHTML = `
      <div class="entries-toolbar">
        <label><input type="checkbox" id="select-all-entries" onchange="toggleAllEntries(this.checked)" checked> 全选</label>
        <input type="text" id="entry-filter" placeholder="过滤标题..." class="url-input" style="width:180px" oninput="filterEntries()">
        <span id="selected-count">${data.entries.length} 个已选</span>
        <button class="btn btn-primary btn-sm" onclick="batchDownloadSelected()">下载选中 (${data.entries.length})</button>
      </div>
      <div class="entries-list">
        ${data.entries.map((e, i) => `
          <label class="entry-item" data-title="${(e.title || '').toLowerCase()}">
            <input type="checkbox" class="entry-check" data-url="${e.webpage_url || ''}" data-title="${e.title || ''}" data-thumbnail="${e.thumbnail || ''}" data-duration="${e.duration || 0}" checked onchange="updateSelectedCount()">
            <span class="entry-idx">${i + 1}</span>
            <span class="entry-title">${e.title || '未知'}</span>
            <span class="entry-dur">${e.duration ? formatDuration(e.duration) : ''}</span>
          </label>
        `).join('')}
      </div>
    `;
    entriesEl.style.display = 'block';
  } else {
    entriesEl.style.display = 'none';
  }
}

/* ─── Render Tasks ───────────────────────────────────── */
function renderTasks() {
  const list = document.getElementById('task-list');
  const active = document.getElementById('active-tasks');
  if (!list) return;
  const arr = Object.values(tasks).sort((a, b) => b.created_at - a.created_at);

  if (arr.length === 0) {
    const empty = '<div class="empty"><div class="empty-icon">\uD83D\uDC25</div><p>暂无下载任务</p></div>';
    list.innerHTML = empty;
    if (active) active.innerHTML = '';
    return;
  }

  const html = arr.map(t => `
    <div class="task-card">
      ${t.thumbnail ? `<img class="task-thumb" src="${t.thumbnail}" alt="">` : '<div class="task-thumb"></div>'}
      <div class="task-info">
        <div class="task-title">${esc(t.title || t.filename || t.url)}</div>
        <div class="task-sub">
          <span class="task-status ${t.status}">${statusText(t.status)}</span>
          ${t.progress > 0 ? `<span>${t.progress.toFixed(1)}%</span>` : ''}
          ${t.speed ? `<span>${t.speed}</span>` : ''}
          ${t.eta ? `<span>ETA ${t.eta}</span>` : ''}
          ${t.error_msg ? `<span style="color:var(--red)">${esc(t.error_msg)}</span>` : ''}
        </div>
        <div class="progress-bar"><div class="progress-fill" style="width:${t.progress}%"></div></div>
        ${t.status === 'completed' && t.output_path ? `
          <div class="task-file-path">
            <span class="path-text" title="${esc(t.output_path)}">${esc(t.output_path)}</span>
            <button class="icon-btn-sm" onclick="copyPath(this, '${esc(t.output_path).replace(/'/g, "\\'")}')" title="复制路径">\uD83D\uDCCB</button>
            <button class="icon-btn-sm" onclick="openFolder('${t.id}')" title="打开文件夹">\uD83D\uDCC2</button>
          </div>` : ''}
      </div>
      <div class="task-actions">
        ${t.status === 'failed' ? `<button class="btn btn-ghost btn-sm" onclick="redownload('${esc(t.url)}')">\uD83D\uDD04 重试</button>` : ''}
        ${t.status === 'downloading' || t.status === 'pending'
          ? `<button class="btn btn-danger btn-sm" onclick="cancelTask('${t.id}')">取消</button>`
          : `<button class="btn btn-ghost btn-sm" onclick="removeTask('${t.id}')">移除</button>`}
      </div>
    </div>
  `).join('');

  list.innerHTML = html;

  // Active tasks in download page (top 3)
  if (active) {
    const downloading = arr.filter(t => t.status === 'downloading' || t.status === 'pending').slice(0, 3);
    if (downloading.length > 0) {
      active.innerHTML = '<h3 style="font-size:14px;margin-bottom:10px;color:var(--fg2)">活跃任务</h3>' +
        downloading.map(t => `
          <div class="task-card" style="margin-bottom:8px">
            <div class="task-info">
              <div class="task-title">${esc(t.title || t.url)}</div>
              <div class="task-sub">
                <span class="task-status ${t.status}">${statusText(t.status)}</span>
                ${t.progress > 0 ? `<span>${t.progress.toFixed(1)}%</span>` : ''}
                ${t.speed ? `<span>${t.speed}</span>` : ''}
              </div>
              <div class="progress-bar"><div class="progress-fill" style="width:${t.progress}%"></div></div>
            </div>
          </div>
        `).join('');
    } else {
      active.innerHTML = '';
    }
  }
}

/* ─── History ────────────────────────────────────────── */
async function loadHistory() {
  const searchEl = document.getElementById('history-search');
  const search = searchEl ? searchEl.value.trim() : '';
  const data = await api(`/api/history?limit=100&search=${encodeURIComponent(search)}`);
  const el = document.getElementById('history-content');
  if (!el) return;

  if (!data.length) {
    el.innerHTML = '<div class="empty"><div class="empty-icon">\uD83D\uDD57</div><p>暂无下载记录</p></div>';
    return;
  }

  el.innerHTML = `
    <table class="history-table">
      <thead><tr><th>标题</th><th>格式</th><th>状态</th><th>时间</th><th>操作</th></tr></thead>
      <tbody>
        ${data.map(h => `
          <tr>
            <td title="${esc(h.url)}">${esc(h.title || h.url)}</td>
            <td>${esc(h.format_note || h.ext || '-')}</td>
            <td><span class="task-status ${h.status || 'completed'}">${statusText(h.status || 'completed')}</span></td>
            <td style="color:var(--fg3);font-size:12px">${formatTime(h.created_at)}</td>
            <td>
              <button class="btn btn-ghost btn-sm" onclick="redownload('${esc(h.url)}')">重下</button>
              <button class="btn btn-ghost btn-sm" onclick="deleteHistory(${h.id})">删除</button>
            </td>
          </tr>
        `).join('')}
      </tbody>
    </table>
  `;
}

async function deleteHistory(id) {
  await api(`/api/history/${id}`, { method: 'DELETE' });
  loadHistory();
}

function debounceLoadHistory() {
  clearTimeout(historyTimer);
  historyTimer = setTimeout(loadHistory, 400);
}

/* ─── Entry Checkbox Helpers ─────────────────────────── */
function toggleAllEntries(checked) {
  document.querySelectorAll('.entry-check').forEach(cb => {
    if (!cb.closest('.entry-item')?.style.display || cb.closest('.entry-item').style.display !== 'none') {
      cb.checked = checked;
    }
  });
  updateSelectedCount();
}

function filterEntries() {
  const q = document.getElementById('entry-filter').value.toLowerCase();
  document.querySelectorAll('.entry-item').forEach(el => {
    const title = el.dataset.title || '';
    el.style.display = title.includes(q) ? '' : 'none';
  });
  updateSelectedCount();
}

function updateSelectedCount() {
  const checks = document.querySelectorAll('.entry-check:checked');
  const el = document.getElementById('selected-count');
  if (el) el.textContent = `${checks.length} 个已选`;
  const btn = document.querySelector('.entries-toolbar .btn-primary');
  if (btn) btn.textContent = `下载选中 (${checks.length})`;
}

async function batchDownloadSelected() {
  const checks = document.querySelectorAll('.entry-check:checked');
  if (!checks.length) { showMsg('download-msg', '请至少选择一个视频', 'error'); return; }

  const urls = Array.from(checks).map(cb => ({
    url: cb.dataset.url,
    title: cb.dataset.title,
    thumbnail: cb.dataset.thumbnail,
    duration: parseInt(cb.dataset.duration) || 0,
  }));

  const payload = {
    urls,
    format: document.getElementById('format-select').value,
    embed_subtitles: document.getElementById('chk-subs').checked,
    embed_thumbnail: document.getElementById('chk-thumb').checked,
    keyword_filter: document.getElementById('keyword-filter').value.trim(),
    download_dir: document.getElementById('custom-download-dir').value.trim(),
  };

  showMsg('download-msg', `正在创建 ${urls.length} 个下载任务...`, 'info');
  try {
    const res = await api('/api/download-batch', { method: 'POST', body: payload });
    if (res.error) { showMsg('download-msg', res.error, 'error'); return; }
    showMsg('download-msg', `已创建 ${res.count} 个下载任务`, 'success');
    autoHideMsg('download-msg', 'success');
    navigateTo('queue');
  } catch (e) {
    showMsg('download-msg', '批量下载失败: ' + e.message, 'error');
  }
}

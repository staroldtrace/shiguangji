/* ─── publish.js — Publish module: accounts, posts, tasks, history ─── */

let allAccountsCache = [];
let allPostsCache = [];
let allTasksCache = [];
let platformsCache = [];
let editingPostId = null;

/* ─── Platform Info ───────────────────────────────────── */

async function loadPlatforms() {
  try {
    const data = await api('/api/publish/platforms');
    platformsCache = Array.isArray(data) ? data : (data.platforms || []);
  } catch (e) {
    console.error('加载平台信息失败', e);
  }
}

/* ─── Accounts ────────────────────────────────────────── */

async function loadPublishAccounts() {
  const el = document.getElementById('account-list');
  if (!el) return;

  try {
    const data = await api('/api/publish/accounts');
    allAccountsCache = Array.isArray(data) ? data : (data.accounts || []);

    if (!allAccountsCache.length && !platformsCache.length) {
      el.innerHTML = '<div class="empty"><div class="empty-icon">🔗</div><p>暂无绑定账号</p></div>';
      return;
    }

    // Group accounts by platform
    const grouped = {};
    platformsCache.forEach(p => { grouped[p.id || p.name] = { platform: p, accounts: [] }; });
    allAccountsCache.forEach(acc => {
      const key = acc.platform || acc.platform_id;
      if (!grouped[key]) grouped[key] = { platform: { id: key, name: key }, accounts: [] };
      grouped[key].accounts.push(acc);
    });

    const statusBadge = (s) => {
      const cls = { connected: 'completed', expired: 'failed', disconnected: 'cancelled' }[s] || 'pending';
      const txt = { connected: '已连接', expired: '已过期', disconnected: '未连接' }[s] || s || '未知';
      return `<span class="task-status ${cls}">${txt}</span>`;
    };

    el.innerHTML = Object.entries(grouped).map(([key, group]) => `
      <div class="platform-section">
        <div class="platform-header">
          <span class="platform-name">${esc(group.platform.display_name || group.platform.name || key)}</span>
          <button class="btn btn-ghost btn-sm" onclick="addAccount('${esc(key)}')">+ 添加账号</button>
        </div>
        <div class="account-list">
          ${group.accounts.length ? group.accounts.map(acc => `
            <div class="task-card">
              <div class="task-info">
                <div class="task-title">${esc(acc.name || acc.account_name || '未命名')}</div>
                <div class="task-sub">
                  ${statusBadge(acc.status)}
                  <span style="color:var(--fg3);font-size:12px">${formatTime(acc.updated_at || acc.created_at)}</span>
                </div>
              </div>
              <div class="task-actions">
                ${acc.status !== 'connected' ? `<button class="btn btn-primary btn-sm" onclick="loginAccount('${esc(acc.id)}')">登录</button>` : ''}
                <button class="btn btn-ghost btn-sm" onclick="checkAccount('${esc(acc.id)}')">检测</button>
                <button class="btn btn-danger btn-sm" onclick="removeAccount('${esc(acc.id)}')">移除</button>
              </div>
            </div>
          `).join('') : '<div style="padding:12px;color:var(--fg3);font-size:13px">暂无账号，点击"添加账号"</div>'}
        </div>
      </div>
    `).join('');
  } catch (e) {
    el.innerHTML = '<div class="empty"><p>加载账号失败: ' + esc(e.message) + '</p></div>';
  }
}

async function addAccount(platform) {
  const name = prompt('请输入账号名称:');
  if (!name || !name.trim()) return;

  try {
    const res = await api('/api/publish/accounts', {
      method: 'POST',
      body: { platform, name: name.trim() },
    });
    if (res.error) { showMsg('publish-msg', res.error, 'error'); return; }
    showMsg('publish-msg', '账号已添加', 'success');
    loadPublishAccounts();
  } catch (e) {
    showMsg('publish-msg', '添加账号失败: ' + e.message, 'error');
  }
}

async function loginAccount(accountId) {
  showMsg('publish-msg', '正在登录，请等待（扫码登录可能需要较长时间）...', 'info');

  const btn = event?.target;
  if (btn) { btn.disabled = true; btn.textContent = '登录中...'; }

  try {
    const res = await api(`/api/publish/accounts/${accountId}/login`, { method: 'POST' });
    if (res.error) { showMsg('publish-msg', res.error, 'error'); return; }

    const status = res.status || (res.ok ? 'connected' : 'failed');
    if (status === 'connected') {
      showMsg('publish-msg', '登录成功', 'success');
    } else {
      showMsg('publish-msg', '登录结果: ' + status, 'info');
    }
    loadPublishAccounts();
  } catch (e) {
    showMsg('publish-msg', '登录失败: ' + e.message, 'error');
  } finally {
    if (btn) { btn.disabled = false; btn.textContent = '登录'; }
  }
}

async function checkAccount(accountId) {
  const btn = event?.target;
  if (btn) { btn.disabled = true; btn.textContent = '检测中...'; }

  try {
    const res = await api(`/api/publish/accounts/${accountId}/check`);
    if (res.error) { showMsg('publish-msg', res.error, 'error'); return; }

    if (res.valid || res.status === 'connected') {
      showMsg('publish-msg', '账号状态正常', 'success');
    } else {
      showMsg('publish-msg', '账号状态异常: ' + (res.message || res.status || '未知'), 'error');
    }
    loadPublishAccounts();
  } catch (e) {
    showMsg('publish-msg', '检测失败: ' + e.message, 'error');
  } finally {
    if (btn) { btn.disabled = false; btn.textContent = '检测'; }
  }
}

async function removeAccount(accountId) {
  const acc = allAccountsCache.find(a => a.id === accountId);
  if (!confirm(`确定移除账号「${acc?.name || accountId}」？`)) return;

  try {
    const res = await api(`/api/publish/accounts/${accountId}`, { method: 'DELETE' });
    if (res.error) { showMsg('publish-msg', res.error, 'error'); return; }
    showMsg('publish-msg', '账号已移除', 'success');
    loadPublishAccounts();
  } catch (e) {
    showMsg('publish-msg', '移除失败: ' + e.message, 'error');
  }
}

/* ─── Posts ───────────────────────────────────────────── */

async function loadPublishPosts() {
  const list = document.getElementById('post-list');
  if (!list) return;

  try {
    const data = await api('/api/publish/posts');
    allPostsCache = Array.isArray(data) ? data : (data.items || []);

    if (!allPostsCache.length) {
      list.innerHTML = '<div class="empty"><div class="empty-icon">📄</div><p>暂无发布内容</p></div>';
      return;
    }

    list.innerHTML = allPostsCache.map(p => `
      <div class="task-card">
        <div class="task-info">
          <div class="task-title">${esc(p.title || '无标题')}</div>
          <div class="task-sub">
            <span style="color:var(--fg3)">${esc(truncate(p.content || '', 80))}</span>
            ${(p.tags || []).slice(0, 3).map(t => `<span class="tag">${esc(t)}</span>`).join('')}
            <span style="color:var(--fg3);font-size:12px">${formatTime(p.created_at)}</span>
          </div>
        </div>
        <div class="task-actions">
          <button class="btn btn-ghost btn-sm" onclick="showPostEditor('${esc(p.id)}')">编辑</button>
          <button class="btn btn-danger btn-sm" onclick="deletePost('${esc(p.id)}')">删除</button>
        </div>
      </div>
    `).join('');
  } catch (e) {
    list.innerHTML = '<div class="empty"><p>加载发布内容失败: ' + esc(e.message) + '</p></div>';
  }
}

async function showPostEditor(postId) {
  editingPostId = postId || null;
  hideMsg('post-modal-msg');

  // Load connected accounts for platform checkboxes
  try {
    const accData = await api('/api/publish/accounts');
    const accounts = Array.isArray(accData) ? accData : (accData.accounts || []);
    const accList = document.getElementById('publish-account-select');
    if (accList) {
      const connected = accounts.filter(a => a.status === 'connected');
      if (connected.length) {
        accList.innerHTML = connected.map(a => `
          <label class="entry-item">
            <input type="checkbox" class="publish-account-check" value="${esc(a.id)}">
            <span class="entry-title">${esc(a.name || a.platform)} <span class="tag">${esc(a.platform)}</span></span>
          </label>
        `).join('');
      } else {
        accList.innerHTML = '<div style="color:var(--fg3);font-size:13px">暂无已连接的账号，请先在"账号管理"中添加并登录</div>';
      }
    }
  } catch (e) { /* ignore */ }

  if (editingPostId) {
    try {
      const p = await api(`/api/publish/posts/${editingPostId}`);
      if (p.error) { showMsg('post-modal-msg', p.error, 'error'); return; }
      document.getElementById('post-modal-title').textContent = '编辑发布内容';
      document.getElementById('post-modal-save').textContent = '保存';
      document.getElementById('post-title').value = p.title || '';
      document.getElementById('post-content').value = p.content || '';
      document.getElementById('post-tags').value = (p.tags || []).join(', ');

      // Check selected accounts
      if (p.account_ids) {
        document.querySelectorAll('.publish-account-check').forEach(cb => {
          cb.checked = p.account_ids.includes(cb.value);
        });
      }
    } catch (e) {
      showMsg('post-modal-msg', '加载内容失败: ' + e.message, 'error');
    }
  } else {
    document.getElementById('post-modal-title').textContent = '新建发布内容';
    document.getElementById('post-modal-save').textContent = '创建';
    document.getElementById('post-title').value = '';
    document.getElementById('post-content').value = '';
    document.getElementById('post-tags').value = '';
  }

  // Clear file input and preview
  const fileInput = document.getElementById('post-media');
  if (fileInput) fileInput.value = '';
  const preview = document.getElementById('media-preview');
  if (preview) preview.innerHTML = '';

  openModal('post-modal');
}

function showPostEditorFromDraft(draftId) {
  editingPostId = null;
  hideMsg('post-modal-msg');

  // Load draft data into post editor
  api(`/api/creation/drafts/${draftId}`).then(d => {
    if (d.error) { showMsg('post-modal-msg', d.error, 'error'); return; }

    // Load connected accounts
    api('/api/publish/accounts').then(accData => {
      const accounts = Array.isArray(accData) ? accData : (accData.accounts || []);
      const accList = document.getElementById('publish-account-select');
      if (accList) {
        const connected = accounts.filter(a => a.status === 'connected');
        accList.innerHTML = connected.length
          ? connected.map(a => `
              <label class="entry-item">
                <input type="checkbox" class="publish-account-check" value="${esc(a.id)}">
                <span class="entry-title">${esc(a.name || a.platform)} <span class="tag">${esc(a.platform)}</span></span>
              </label>
            `).join('')
          : '<div style="color:var(--fg3);font-size:13px">暂无已连接的账号</div>';
      }

      document.getElementById('post-modal-title').textContent = '从草稿发布';
      document.getElementById('post-modal-save').textContent = '创建';
      document.getElementById('post-title').value = d.title || '';
      document.getElementById('post-content').value = d.copy || d.content || '';
      document.getElementById('post-tags').value = (d.tags || []).join(', ');

      const fileInput = document.getElementById('post-media');
      if (fileInput) fileInput.value = '';
      const preview = document.getElementById('media-preview');
      if (preview) {
        preview.innerHTML = (d.image_urls || []).map(url =>
          `<img src="${esc(url)}" alt="预览" style="max-width:120px;border-radius:4px;margin:4px">`
        ).join('');
      }

      openModal('post-modal');
    }).catch(() => openModal('post-modal'));
  }).catch(e => {
    showMsg('publish-msg', '加载草稿失败: ' + e.message, 'error');
  });
}

async function savePost() {
  const title = document.getElementById('post-title').value.trim();
  const content = document.getElementById('post-content').value.trim();
  if (!content) { showMsg('post-modal-msg', '内容不能为空', 'error'); return; }

  const accountIds = Array.from(document.querySelectorAll('.publish-account-check:checked')).map(cb => cb.value);

  const body = {
    title,
    content,
    tags: document.getElementById('post-tags').value.split(',').map(t => t.trim()).filter(Boolean),
    account_ids: accountIds,
  };

  // Handle file upload if present
  const fileInput = document.getElementById('post-media');
  if (fileInput && fileInput.files.length) {
    const formData = new FormData();
    formData.append('title', title);
    formData.append('content', content);
    formData.append('tags', JSON.stringify(body.tags));
    formData.append('account_ids', JSON.stringify(accountIds));
    for (const file of fileInput.files) {
      formData.append('media', file);
    }
    try {
      const res = await fetch('/api/publish/posts', { method: 'POST', body: formData });
      const data = await res.json();
      if (data.error) { showMsg('post-modal-msg', data.error, 'error'); return; }
      showMsg('post-modal-msg', '内容已创建', 'success');
      editingPostId = data.id || null;
      await loadPublishPosts();
      setTimeout(() => closeModal('post-modal'), 800);
      return;
    } catch (e) {
      showMsg('post-modal-msg', '上传失败: ' + e.message, 'error');
      return;
    }
  }

  try {
    if (editingPostId) {
      const res = await api(`/api/publish/posts/${editingPostId}`, { method: 'PUT', body });
      if (res.error) { showMsg('post-modal-msg', res.error, 'error'); return; }
      showMsg('post-modal-msg', '内容已更新', 'success');
    } else {
      const res = await api('/api/publish/posts', { method: 'POST', body });
      if (res.error) { showMsg('post-modal-msg', res.error, 'error'); return; }
      editingPostId = res.id || null;
      showMsg('post-modal-msg', '内容已创建', 'success');
    }
    await loadPublishPosts();
    setTimeout(() => closeModal('post-modal'), 800);
  } catch (e) {
    showMsg('post-modal-msg', '操作失败: ' + e.message, 'error');
  }
}

async function deletePost(id) {
  if (!confirm('确定删除这条发布内容？')) return;
  try {
    const res = await api(`/api/publish/posts/${id}`, { method: 'DELETE' });
    if (res.error) { showMsg('publish-msg', res.error, 'error'); return; }
    showMsg('publish-msg', '内容已删除', 'success');
    loadPublishPosts();
  } catch (e) {
    showMsg('publish-msg', '删除失败: ' + e.message, 'error');
  }
}

/* ─── Publish Actions ─────────────────────────────────── */

async function publishNow() {
  if (!editingPostId) { showMsg('post-modal-msg', '请先保存内容', 'error'); return; }

  const accountIds = Array.from(document.querySelectorAll('.publish-account-check:checked')).map(cb => cb.value);
  if (!accountIds.length) { showMsg('post-modal-msg', '请至少选择一个发布账号', 'error'); return; }

  const btn = document.getElementById('btn-publish-now');
  if (btn) { btn.disabled = true; btn.textContent = '发布中...'; }
  showMsg('post-modal-msg', '正在发布...', 'info');

  try {
    const res = await api('/api/publish/publish', {
      method: 'POST',
      body: { post_id: editingPostId, account_ids: accountIds },
    });
    if (res.error) { showMsg('post-modal-msg', res.error, 'error'); return; }

    showMsg('post-modal-msg', '发布任务已创建', 'success');
    await loadPublishTasks();
    setTimeout(() => closeModal('post-modal'), 800);
  } catch (e) {
    showMsg('post-modal-msg', '发布失败: ' + e.message, 'error');
  } finally {
    if (btn) { btn.disabled = false; btn.textContent = '立即发布'; }
  }
}

async function schedulePublish() {
  if (!editingPostId) { showMsg('post-modal-msg', '请先保存内容', 'error'); return; }

  const accountIds = Array.from(document.querySelectorAll('.publish-account-check:checked')).map(cb => cb.value);
  if (!accountIds.length) { showMsg('post-modal-msg', '请至少选择一个发布账号', 'error'); return; }

  const scheduleEl = document.getElementById('publish-schedule-time');
  const scheduledAt = scheduleEl ? scheduleEl.value : '';
  if (!scheduledAt) { showMsg('post-modal-msg', '请选择发布时间', 'error'); return; }

  const btn = document.getElementById('btn-schedule-publish');
  if (btn) { btn.disabled = true; btn.textContent = '设置中...'; }

  try {
    const res = await api('/api/publish/schedule', {
      method: 'POST',
      body: {
        post_id: editingPostId,
        account_ids: accountIds,
        scheduled_at: new Date(scheduledAt).toISOString(),
      },
    });
    if (res.error) { showMsg('post-modal-msg', res.error, 'error'); return; }

    showMsg('post-modal-msg', '已设置定时发布: ' + scheduledAt, 'success');
    await loadPublishTasks();
    setTimeout(() => closeModal('post-modal'), 800);
  } catch (e) {
    showMsg('post-modal-msg', '设置定时发布失败: ' + e.message, 'error');
  } finally {
    if (btn) { btn.disabled = false; btn.textContent = '定时发布'; }
  }
}

/* ─── Tasks ───────────────────────────────────────────── */

async function loadPublishTasks() {
  const list = document.getElementById('task-list');
  if (!list) return;

  try {
    const data = await api('/api/publish/tasks');
    allTasksCache = Array.isArray(data) ? data : (data.items || []);

    if (!allTasksCache.length) {
      list.innerHTML = '<div class="empty"><div class="empty-icon">⏳</div><p>暂无发布任务</p></div>';
      return;
    }

    const statusBadge = (s) => {
      const cls = {
        pending: 'pending',
        running: 'downloading',
        success: 'completed',
        failed: 'failed',
        scheduled: 'pending',
      }[s] || 'pending';
      const txt = {
        pending: '等待中',
        running: '执行中',
        success: '成功',
        failed: '失败',
        scheduled: '已排期',
      }[s] || s || '未知';
      return `<span class="task-status ${cls}">${txt}</span>`;
    };

    list.innerHTML = allTasksCache.map(t => `
      <div class="task-card">
        <div class="task-info">
          <div class="task-title">${esc(t.post_title || t.title || '无标题')}</div>
          <div class="task-sub">
            ${statusBadge(t.status)}
            ${t.platform ? `<span class="tag">${esc(t.platform)}</span>` : ''}
            ${t.account_name ? `<span style="color:var(--fg3)">${esc(t.account_name)}</span>` : ''}
            <span style="color:var(--fg3);font-size:12px">${formatTime(t.created_at || t.scheduled_at)}</span>
            ${t.error_msg ? `<span style="color:var(--red)">${esc(t.error_msg)}</span>` : ''}
          </div>
        </div>
        <div class="task-actions">
          ${(t.status === 'pending' || t.status === 'scheduled') ? `<button class="btn btn-danger btn-sm" onclick="cancelPublishTask('${esc(t.id)}')">取消</button>` : ''}
        </div>
      </div>
    `).join('');
  } catch (e) {
    list.innerHTML = '<div class="empty"><p>加载任务失败: ' + esc(e.message) + '</p></div>';
  }
}

async function cancelPublishTask(taskId) {
  if (!confirm('确定取消这个发布任务？')) return;

  try {
    const res = await api(`/api/publish/tasks/${taskId}`, { method: 'DELETE' });
    if (res.error) { showMsg('publish-msg', res.error, 'error'); return; }
    showMsg('publish-msg', '任务已取消', 'success');
    loadPublishTasks();
  } catch (e) {
    showMsg('publish-msg', '取消失败: ' + e.message, 'error');
  }
}

/* ─── Publish History ─────────────────────────────────── */

async function loadPublishHistory() {
  const el = document.getElementById('publish-history-list');
  if (!el) return;

  try {
    const data = await api('/api/publish/history');
    const history = Array.isArray(data) ? data : (data.items || []);

    if (!history.length) {
      el.innerHTML = '<div class="empty"><div class="empty-icon">📜</div><p>暂无发布历史</p></div>';
      return;
    }

    el.innerHTML = `
      <table class="history-table">
        <thead>
          <tr>
            <th>标题</th>
            <th>平台</th>
            <th>账号</th>
            <th>状态</th>
            <th>时间</th>
            <th>备注</th>
          </tr>
        </thead>
        <tbody>
          ${history.map(h => {
            const statusCls = { success: 'completed', failed: 'failed', cancelled: 'cancelled' }[h.status] || 'pending';
            const statusTxt = { success: '成功', failed: '失败', cancelled: '已取消' }[h.status] || h.status || '未知';
            return `
              <tr>
                <td>${esc(h.post_title || h.title || '-')}</td>
                <td>${esc(h.platform || '-')}</td>
                <td>${esc(h.account_name || '-')}</td>
                <td><span class="task-status ${statusCls}">${statusTxt}</span></td>
                <td style="color:var(--fg3);font-size:12px">${formatTime(h.published_at || h.created_at)}</td>
                <td>${esc(h.error_msg || h.message || '-')}</td>
              </tr>
            `;
          }).join('')}
        </tbody>
      </table>
    `;
  } catch (e) {
    el.innerHTML = '<div class="empty"><p>加载历史失败: ' + esc(e.message) + '</p></div>';
  }
}

/* ─── Tab Switching ───────────────────────────────────── */

function switchPublishTab(tab) {
  const tabs = ['accounts', 'content', 'history'];
  tabs.forEach(t => {
    const panel = document.getElementById('publish-' + t);
    if (panel) panel.style.display = (t === tab) ? 'block' : 'none';

    const btn = document.getElementById('publish-tab-btn-' + t);
    if (btn) btn.classList.toggle('active', t === tab);
  });

  // Load data for the active tab
  if (tab === 'accounts') {
    loadPlatforms();
    loadPublishAccounts();
  } else if (tab === 'content') {
    loadPublishPosts();
    loadPublishTasks();
  } else if (tab === 'history') {
    loadPublishHistory();
  }
}

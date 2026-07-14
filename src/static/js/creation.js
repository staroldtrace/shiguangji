/* ─── creation.js — Creation module: whispers, drafts, templates, AI ─── */

let currentWhisperCategory = '';
let currentWhisperStatus = '';
let currentWhisperSearch = '';
let editingWhisperId = null;
let editingDraftId = null;
let allWhispersCache = [];
let allTemplatesCache = [];

/* ─── Whisper (Inspiration) ───────────────────────────── */

async function loadWhispers() {
  const list = document.getElementById('whisper-list');
  if (!list) return;

  const params = new URLSearchParams();
  if (currentWhisperCategory) params.set('category', currentWhisperCategory);
  if (currentWhisperStatus) params.set('status', currentWhisperStatus);
  if (currentWhisperSearch) params.set('search', currentWhisperSearch);

  try {
    const data = await api(`/api/creation/whispers?${params}`);
    allWhispersCache = Array.isArray(data) ? data : (data.items || []);

    if (!allWhispersCache.length) {
      list.innerHTML = '<div class="empty"><div class="empty-icon">💡</div><p>暂无灵感记录</p></div>';
      return;
    }

    list.innerHTML = allWhispersCache.map(w => `
      <div class="task-card">
        <div class="task-info">
          <div class="task-title">${esc(truncate(w.content || '', 100))}</div>
          <div class="task-sub">
            ${w.category ? `<span class="tag">${esc(w.category)}</span>` : ''}
            ${w.mood ? `<span style="color:var(--fg3)">${esc(w.mood)}</span>` : ''}
            ${(w.tags || []).slice(0, 3).map(t => `<span class="tag">${esc(t)}</span>`).join('')}
            <span style="color:var(--fg3);font-size:12px">${formatTime(w.created_at)}</span>
          </div>
        </div>
        <div class="task-actions">
          <button class="btn btn-ghost btn-sm" onclick="showWhisperEditor('${esc(w.id)}')">编辑</button>
          <button class="btn btn-primary btn-sm" onclick="showDraftEditor(null, '${esc(w.id)}')">生成草稿</button>
          <button class="btn btn-danger btn-sm" onclick="deleteWhisper('${esc(w.id)}')">删除</button>
        </div>
      </div>
    `).join('');
  } catch (e) {
    list.innerHTML = '<div class="empty"><p>加载灵感失败: ' + esc(e.message) + '</p></div>';
  }
}

function showWhisperEditor(whisperId) {
  editingWhisperId = whisperId || null;
  hideMsg('whisper-modal-msg');

  if (editingWhisperId) {
    const w = allWhispersCache.find(x => x.id === editingWhisperId);
    document.getElementById('whisper-modal-title').textContent = '编辑灵感';
    document.getElementById('whisper-modal-save').textContent = '保存';
    document.getElementById('whisper-content').value = w?.content || '';
    document.getElementById('whisper-category').value = w?.category || '';
    document.getElementById('whisper-mood').value = w?.mood || '';
    document.getElementById('whisper-tags').value = (w?.tags || []).join(', ');
  } else {
    document.getElementById('whisper-modal-title').textContent = '新建灵感';
    document.getElementById('whisper-modal-save').textContent = '创建';
    document.getElementById('whisper-content').value = '';
    document.getElementById('whisper-category').value = '';
    document.getElementById('whisper-mood').value = '';
    document.getElementById('whisper-tags').value = '';
  }

  openModal('whisper-modal');
}

async function saveWhisper() {
  const content = document.getElementById('whisper-content').value.trim();
  if (!content) { showMsg('whisper-modal-msg', '内容不能为空', 'error'); return; }

  const body = {
    content,
    category: document.getElementById('whisper-category').value.trim(),
    mood: document.getElementById('whisper-mood').value.trim(),
    tags: document.getElementById('whisper-tags').value.split(',').map(t => t.trim()).filter(Boolean),
  };

  try {
    if (editingWhisperId) {
      const res = await api(`/api/creation/whispers/${editingWhisperId}`, { method: 'PUT', body });
      if (res.error) { showMsg('whisper-modal-msg', res.error, 'error'); return; }
      showMsg('whisper-modal-msg', '灵感已更新', 'success');
    } else {
      const res = await api('/api/creation/whispers', { method: 'POST', body });
      if (res.error) { showMsg('whisper-modal-msg', res.error, 'error'); return; }
      showMsg('whisper-modal-msg', '灵感已创建', 'success');
    }
    await loadWhispers();
    setTimeout(() => closeModal('whisper-modal'), 800);
  } catch (e) {
    showMsg('whisper-modal-msg', '操作失败: ' + e.message, 'error');
  }
}

async function deleteWhisper(id) {
  if (!confirm('确定删除这条灵感？')) return;
  try {
    const res = await api(`/api/creation/whispers/${id}`, { method: 'DELETE' });
    if (res.error) { showMsg('creation-msg', res.error, 'error'); return; }
    showMsg('creation-msg', '灵感已删除', 'success');
    loadWhispers();
  } catch (e) {
    showMsg('creation-msg', '删除失败: ' + e.message, 'error');
  }
}

/* ─── Categories ──────────────────────────────────────── */

async function loadCategories() {
  const el = document.getElementById('category-filter');
  if (!el) return;

  try {
    const data = await api('/api/creation/categories');
    const cats = Array.isArray(data) ? data : (data.categories || []);

    el.innerHTML = `<button class="btn btn-sm ${!currentWhisperCategory ? 'btn-primary' : 'btn-ghost'}"
      onclick="filterByCategory('')">全部</button>` +
      cats.map(c => {
        const name = typeof c === 'string' ? c : c.name;
        const active = currentWhisperCategory === name ? 'btn-primary' : 'btn-ghost';
        return `<button class="btn btn-sm ${active}" onclick="filterByCategory('${esc(name)}')">${esc(name)}</button>`;
      }).join('');
  } catch (e) {
    console.error('加载分类失败', e);
  }
}

function filterByCategory(category) {
  currentWhisperCategory = category || '';
  loadCategories();
  loadWhispers();
}

function searchWhispers() {
  const searchEl = document.getElementById('whisper-search');
  currentWhisperSearch = searchEl ? searchEl.value.trim() : '';
  loadWhispers();
}

/* ─── Drafts ──────────────────────────────────────────── */

async function loadDrafts() {
  const list = document.getElementById('draft-list');
  if (!list) return;

  try {
    const data = await api('/api/creation/drafts');
    const drafts = Array.isArray(data) ? data : (data.items || []);

    if (!drafts.length) {
      list.innerHTML = '<div class="empty"><div class="empty-icon">📝</div><p>暂无草稿</p></div>';
      return;
    }

    list.innerHTML = drafts.map(d => `
      <div class="task-card">
        <div class="task-info">
          <div class="task-title">${esc(d.title || '无标题')}</div>
          <div class="task-sub">
            ${d.style ? `<span class="tag">${esc(d.style)}</span>` : ''}
            <span class="task-status ${d.status || 'draft'}">${esc(d.status || 'draft')}</span>
            <span style="color:var(--fg3);font-size:12px">${formatTime(d.created_at)}</span>
          </div>
        </div>
        <div class="task-actions">
          <button class="btn btn-ghost btn-sm" onclick="showDraftEditor('${esc(d.id)}')">编辑</button>
          <button class="btn btn-primary btn-sm" onclick="generateText('${esc(d.id)}')">生成文本</button>
          <button class="btn btn-primary btn-sm" onclick="generateImage('${esc(d.id)}')">生成图片</button>
          <button class="btn btn-ghost btn-sm" onclick="showPostEditorFromDraft('${esc(d.id)}')">发布</button>
          <button class="btn btn-danger btn-sm" onclick="deleteDraft('${esc(d.id)}')">删除</button>
        </div>
      </div>
    `).join('');
  } catch (e) {
    list.innerHTML = '<div class="empty"><p>加载草稿失败: ' + esc(e.message) + '</p></div>';
  }
}

async function showDraftEditor(draftId, preselectWhisperId) {
  editingDraftId = draftId || null;
  hideMsg('draft-modal-msg');

  // Load whisper checkboxes
  try {
    const whisperData = await api('/api/creation/whispers');
    const whispers = Array.isArray(whisperData) ? whisperData : (whisperData.items || []);
    const whisperList = document.getElementById('whisper-ids-select');
    if (whisperList) {
      whisperList.innerHTML = whispers.map(w => `
        <label class="entry-item">
          <input type="checkbox" class="whisper-check" value="${esc(w.id)}"
            ${preselectWhisperId === w.id ? 'checked' : ''}>
          <span class="entry-title">${esc(truncate(w.content || '', 60))}</span>
        </label>
      `).join('');
    }
  } catch (e) { /* ignore */ }

  // Load template style cards
  try {
    const tmplData = await api('/api/creation/templates');
    allTemplatesCache = Array.isArray(tmplData) ? tmplData : (tmplData.items || []);
    const styleList = document.getElementById('style-select');
    if (styleList) {
      styleList.innerHTML = allTemplatesCache.map(t => `
        <div class="template-card-sm" onclick="selectStyle('${esc(t.id)}', this)" data-id="${esc(t.id)}">
          <div class="template-name">${esc(t.name)}</div>
          <div class="template-desc" style="font-size:11px;color:var(--fg3)">${esc(truncate(t.description || '', 40))}</div>
        </div>
      `).join('');
    }
  } catch (e) { /* ignore */ }

  if (editingDraftId) {
    try {
      const d = await api(`/api/creation/drafts/${editingDraftId}`);
      if (d.error) { showMsg('draft-modal-msg', d.error, 'error'); return; }
      document.getElementById('draft-modal-title').textContent = '编辑草稿';
      document.getElementById('draft-modal-save').textContent = '保存';
      document.getElementById('draft-title').value = d.title || '';
      document.getElementById('draft-prompt').value = d.prompt || '';
      document.getElementById('draft-copy').value = d.copy || '';
      document.getElementById('draft-tags').value = (d.tags || []).join(', ');
      document.getElementById('draft-platforms').value = (d.platforms || []).join(', ');

      // Check whisper checkboxes
      if (d.whisper_ids) {
        document.querySelectorAll('.whisper-check').forEach(cb => {
          cb.checked = d.whisper_ids.includes(cb.value);
        });
      }
      // Select style
      if (d.style) {
        const styleCard = document.querySelector(`[data-id="${d.style}"]`);
        if (styleCard) selectStyle(d.style, styleCard);
      }
    } catch (e) {
      showMsg('draft-modal-msg', '加载草稿失败: ' + e.message, 'error');
    }
  } else {
    document.getElementById('draft-modal-title').textContent = '新建草稿';
    document.getElementById('draft-modal-save').textContent = '创建';
    document.getElementById('draft-title').value = '';
    document.getElementById('draft-prompt').value = '';
    document.getElementById('draft-copy').value = '';
    document.getElementById('draft-tags').value = '';
    document.getElementById('draft-platforms').value = '';
  }

  openModal('draft-modal');
}

function selectStyle(styleId, el) {
  document.querySelectorAll('#style-select .template-card-sm').forEach(c => c.classList.remove('selected'));
  if (el) el.classList.add('selected');
  document.getElementById('draft-style-value').value = styleId;
}

async function saveDraft() {
  const title = document.getElementById('draft-title').value.trim();
  const prompt = document.getElementById('draft-prompt').value.trim();
  const copy = document.getElementById('draft-copy').value.trim();
  const styleEl = document.getElementById('draft-style-value');
  const style = styleEl ? styleEl.value : '';

  const whisperIds = Array.from(document.querySelectorAll('.whisper-check:checked')).map(cb => cb.value);

  const body = {
    title,
    prompt,
    copy,
    style,
    whisper_ids: whisperIds,
    tags: document.getElementById('draft-tags').value.split(',').map(t => t.trim()).filter(Boolean),
    platforms: document.getElementById('draft-platforms').value.split(',').map(t => t.trim()).filter(Boolean),
  };

  try {
    if (editingDraftId) {
      const res = await api(`/api/creation/drafts/${editingDraftId}`, { method: 'PUT', body });
      if (res.error) { showMsg('draft-modal-msg', res.error, 'error'); return; }
      showMsg('draft-modal-msg', '草稿已更新', 'success');
    } else {
      const res = await api('/api/creation/drafts', { method: 'POST', body });
      if (res.error) { showMsg('draft-modal-msg', res.error, 'error'); return; }
      editingDraftId = res.id || null;
      showMsg('draft-modal-msg', '草稿已创建', 'success');
    }
    await loadDrafts();
    setTimeout(() => closeModal('draft-modal'), 800);
  } catch (e) {
    showMsg('draft-modal-msg', '操作失败: ' + e.message, 'error');
  }
}

async function deleteDraft(id) {
  if (!confirm('确定删除这个草稿？')) return;
  try {
    const res = await api(`/api/creation/drafts/${id}`, { method: 'DELETE' });
    if (res.error) { showMsg('creation-msg', res.error, 'error'); return; }
    showMsg('creation-msg', '草稿已删除', 'success');
    loadDrafts();
  } catch (e) {
    showMsg('creation-msg', '删除失败: ' + e.message, 'error');
  }
}

async function generateDraftFromWhispers() {
  const whisperIds = Array.from(document.querySelectorAll('.whisper-check:checked')).map(cb => cb.value);
  if (!whisperIds.length) { showMsg('draft-modal-msg', '请至少选择一条灵感', 'error'); return; }

  const styleEl = document.getElementById('draft-style-value');
  const style = styleEl ? styleEl.value : '';
  if (!style) { showMsg('draft-modal-msg', '请选择一个风格模板', 'error'); return; }

  const btn = document.getElementById('btn-generate-draft');
  if (btn) { btn.disabled = true; btn.textContent = '生成中...'; }
  showMsg('draft-modal-msg', '正在从灵感生成草稿...', 'info');

  try {
    const res = await api('/api/creation/drafts', {
      method: 'POST',
      body: { whisper_ids: whisperIds, style, title: '' },
    });
    if (res.error) { showMsg('draft-modal-msg', res.error, 'error'); return; }

    document.getElementById('draft-prompt').value = res.prompt || '';
    document.getElementById('draft-title').value = res.title || document.getElementById('draft-title').value;
    editingDraftId = res.id || editingDraftId;
    showMsg('draft-modal-msg', '草稿已生成，可继续编辑', 'success');
  } catch (e) {
    showMsg('draft-modal-msg', '生成失败: ' + e.message, 'error');
  } finally {
    if (btn) { btn.disabled = false; btn.textContent = '从灵感生成'; }
  }
}

/* ─── AI Generation ───────────────────────────────────── */

async function generateText(draftId) {
  const promptEl = document.getElementById('draft-prompt');
  const prompt = promptEl ? promptEl.value.trim() : '';
  if (!prompt) { showMsg('draft-modal-msg', '请先填写提示词', 'error'); return; }

  const btn = document.getElementById('btn-generate-text');
  if (btn) { btn.disabled = true; btn.textContent = '生成中...'; }
  showMsg('draft-modal-msg', '正在生成文本...', 'info');

  try {
    const res = await api('/api/creation/ai/generate-text', {
      method: 'POST',
      body: { prompt, draft_id: draftId || editingDraftId },
    });
    if (res.error) { showMsg('draft-modal-msg', res.error, 'error'); return; }

    const copyEl = document.getElementById('draft-copy');
    if (copyEl) copyEl.value = res.text || res.content || '';

    const usageEl = document.getElementById('ai-usage-info');
    if (usageEl && res.usage) {
      usageEl.textContent = `Tokens: ${res.usage.total_tokens || '-'} | 费用: ¥${res.usage.cost || '0'}`;
    }

    showMsg('draft-modal-msg', '文本已生成', 'success');
  } catch (e) {
    showMsg('draft-modal-msg', '生成失败: ' + e.message, 'error');
  } finally {
    if (btn) { btn.disabled = false; btn.textContent = '生成文本'; }
  }
}

async function generateImage(draftId) {
  const promptEl = document.getElementById('image-prompt');
  const prompt = promptEl ? promptEl.value.trim() : '';
  if (!prompt) { showMsg('draft-modal-msg', '请填写图片描述', 'error'); return; }

  const btn = document.getElementById('btn-generate-image');
  if (btn) { btn.disabled = true; btn.textContent = '生成中...'; }
  showMsg('draft-modal-msg', '正在生成图片，请耐心等待...', 'info');

  try {
    const res = await api('/api/creation/ai/generate-image', {
      method: 'POST',
      body: { prompt, draft_id: draftId || editingDraftId },
    });
    if (res.error) { showMsg('draft-modal-msg', res.error, 'error'); return; }

    const previewEl = document.getElementById('image-preview');
    if (previewEl && res.image_url) {
      previewEl.innerHTML = `<img src="${esc(res.image_url)}" alt="生成图片" style="max-width:100%;border-radius:8px">`;
    }

    const usageEl = document.getElementById('ai-usage-info');
    if (usageEl && res.usage) {
      usageEl.textContent = `Tokens: ${res.usage.total_tokens || '-'} | 费用: ¥${res.usage.cost || '0'}`;
    }

    showMsg('draft-modal-msg', '图片已生成', 'success');
  } catch (e) {
    showMsg('draft-modal-msg', '图片生成失败: ' + e.message, 'error');
  } finally {
    if (btn) { btn.disabled = false; btn.textContent = '生成图片'; }
  }
}

/* ─── Templates ───────────────────────────────────────── */

async function loadTemplates() {
  const list = document.getElementById('template-list');
  if (!list) return;

  try {
    const data = await api('/api/creation/templates');
    const templates = Array.isArray(data) ? data : (data.items || []);
    allTemplatesCache = templates;

    if (!templates.length) {
      list.innerHTML = '<div class="empty"><div class="empty-icon">📋</div><p>暂无模板</p></div>';
      return;
    }

    list.innerHTML = templates.map(t => `
      <div class="task-card">
        <div class="task-info">
          <div class="task-title">
            ${esc(t.name)}
            ${t.is_builtin ? '<span class="tag" style="color:var(--accent)">内置</span>' : ''}
          </div>
          <div class="task-sub">
            <span style="color:var(--fg3)">${esc(truncate(t.description || '', 80))}</span>
            ${(t.tags || []).map(tg => `<span class="tag">${esc(tg)}</span>`).join('')}
          </div>
        </div>
        <div class="task-actions">
          <button class="btn btn-ghost btn-sm" onclick="showTemplateDetail('${esc(t.id)}')">详情</button>
        </div>
      </div>
    `).join('');
  } catch (e) {
    list.innerHTML = '<div class="empty"><p>加载模板失败: ' + esc(e.message) + '</p></div>';
  }
}

async function showTemplateDetail(id) {
  try {
    const t = await api(`/api/creation/templates/${id}`);
    if (t.error) { showMsg('creation-msg', t.error, 'error'); return; }

    const body = document.getElementById('template-detail-body');
    if (body) {
      body.innerHTML = `
        <h3>${esc(t.name)} ${t.is_builtin ? '<span class="tag">内置</span>' : ''}</h3>
        <p style="color:var(--fg2);margin:8px 0">${esc(t.description || '')}</p>
        ${(t.tags || []).length ? '<div style="margin:8px 0">' + t.tags.map(tg => `<span class="tag">${esc(tg)}</span>`).join(' ') + '</div>' : ''}
        <div style="margin-top:12px">
          <div class="detail-label">提示词模板</div>
          <pre style="background:var(--bg2);padding:12px;border-radius:8px;white-space:pre-wrap;font-size:12px;max-height:300px;overflow:auto">${esc(t.prompt_template || t.prompt || '')}</pre>
        </div>
      `;
    }
    openModal('template-detail-modal');
  } catch (e) {
    showMsg('creation-msg', '加载模板详情失败: ' + e.message, 'error');
  }
}

/* ─── AI Usage ────────────────────────────────────────── */

async function loadAiUsage() {
  const el = document.getElementById('ai-usage-summary');
  if (!el) return;

  try {
    const data = await api('/api/creation/ai/usage');
    if (data.error) { el.textContent = data.error; return; }

    el.innerHTML = `
      <div class="detail-row">
        <span class="detail-label">总调用次数</span>
        <span class="count">${data.total_calls || 0}</span>
      </div>
      <div class="detail-row">
        <span class="detail-label">总 Token 数</span>
        <span class="count">${data.total_tokens || 0}</span>
      </div>
      <div class="detail-row">
        <span class="detail-label">总费用</span>
        <span class="count">¥${data.total_cost || '0.00'}</span>
      </div>
    `;
  } catch (e) {
    el.innerHTML = '<span style="color:var(--fg3)">加载用量信息失败</span>';
  }
}

/* ─── Tab Switching ───────────────────────────────────── */

function switchCreationTab(tab) {
  const tabs = ['whispers', 'drafts', 'templates'];
  tabs.forEach(t => {
    const panel = document.getElementById('creation-' + t);
    if (panel) panel.style.display = (t === tab) ? 'block' : 'none';

    const btn = document.getElementById('tab-btn-' + t);
    if (btn) btn.classList.toggle('active', t === tab);
  });

  // Load data for the active tab
  if (tab === 'whispers') {
    loadCategories();
    loadWhispers();
  } else if (tab === 'drafts') {
    loadDrafts();
  } else if (tab === 'templates') {
    loadTemplates();
  }
}

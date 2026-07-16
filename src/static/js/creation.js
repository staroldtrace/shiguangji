/* ─── creation.js — Creation module: whispers, drafts, templates, AI ─── */

let currentWhisperCategory = '';
let currentWhisperStatus = '';
let currentWhisperSearch = '';
let editingWhisperId = null;
let editingDraftId = null;
let allWhispersCache = [];
let allTemplatesCache = [];
let currentDraftAnalysis = null;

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
      list.innerHTML = '<div class="empty"><div class="empty-icon">\uD83D\uDCA1</div><p>暂无灵感记录</p></div>';
      return;
    }

    list.innerHTML = allWhispersCache.map(w => `
      <div class="task-card">
        <div class="task-info">
          <div class="task-title">${esc(truncate(w.content || '', 100))}</div>
          <div class="task-sub">
            ${w.category ? `<span class="tag">${esc(w.category)}</span>` : ''}
            ${w.mood ? `<span class="tag" style="color:var(--accent)">${esc(w.mood)}</span>` : ''}
            ${(w.tags || []).slice(0, 3).map(t => `<span class="tag">${esc(t)}</span>`).join('')}
            <span style="color:var(--fg3);font-size:12px">${formatTime(w.created_at)}</span>
          </div>
        </div>
        <div class="task-actions">
          <button class="btn btn-ghost btn-sm" onclick="analyzeWhisper('${esc(w.id)}')">分析</button>
          <button class="btn btn-ghost btn-sm" onclick="showWhisperEditor('${esc(w.id)}')">编辑</button>
          <button class="btn btn-primary btn-sm" onclick="quickGenerateFromWhisper('${esc(w.id)}')">一键生成</button>
          <button class="btn btn-danger btn-sm" onclick="deleteWhisper('${esc(w.id)}')">删除</button>
        </div>
      </div>
    `).join('');
  } catch (e) {
    list.innerHTML = '<div class="empty"><p>加载灵感失败: ' + esc(e.message) + '</p></div>';
  }
}

async function analyzeWhisper(whisperId) {
  const w = allWhispersCache.find(x => x.id == whisperId);
  if (!w) return;
  try {
    const result = await api('/api/creation/analyze', { method: 'POST', body: { content: w.content } });
    if (result.error) { showMsg('whisper-msg', result.error, 'error'); return; }
    const msg = `情绪: ${result.mood} | 主题: ${(result.themes || []).join(', ')} | 美学: ${result.aesthetic} | 推荐风格: ${result.recommended_style}`;
    showMsg('creation-msg', msg, 'success');
  } catch (e) {
    showMsg('creation-msg', '分析失败: ' + e.message, 'error');
  }
}

function showWhisperEditor(whisperId) {
  editingWhisperId = whisperId || null;
  hideMsg('whisper-modal-msg');

  if (editingWhisperId) {
    const w = allWhispersCache.find(x => x.id == editingWhisperId);
    document.getElementById('whisper-modal-title').textContent = '编辑灵感';
    document.getElementById('whisper-content').value = w?.content || '';
    document.getElementById('whisper-category').value = w?.category || '';
    document.getElementById('whisper-mood').value = w?.mood || '';
    document.getElementById('whisper-tags').value = (w?.tags || []).join(', ');
  } else {
    document.getElementById('whisper-modal-title').textContent = '记录灵感';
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
    await api(`/api/creation/whispers/${id}`, { method: 'DELETE' });
    showMsg('creation-msg', '灵感已删除', 'success');
    loadWhispers();
  } catch (e) {
    showMsg('creation-msg', '删除失败: ' + e.message, 'error');
  }
}

/* ─── Quick Generate from single whisper ─────────────── */

async function quickGenerateFromWhisper(whisperId) {
  showMsg('creation-msg', '正在一键生成...', 'info');
  try {
    const res = await api('/api/creation/drafts/generate', {
      method: 'POST',
      body: { whisper_ids: [whisperId], auto_generate: true },
    });
    if (res.error) { showMsg('creation-msg', res.error, 'error'); return; }

    const analysis = res.analysis || {};
    const msg = `生成完成! 情绪:${analysis.mood} 主题:${(analysis.themes||[]).join(',')} 风格:${res.style||''}` +
      (res.generated_text ? ' | 文案已生成' : '') +
      (res.image_url ? ' | 配图已生成' : '');
    showMsg('creation-msg', msg, 'success');
    switchCreationTab('drafts');
  } catch (e) {
    showMsg('creation-msg', '生成失败: ' + e.message, 'error');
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
        const count = typeof c === 'object' ? c.count : '';
        const active = currentWhisperCategory === name ? 'btn-primary' : 'btn-ghost';
        return `<button class="btn btn-sm ${active}" onclick="filterByCategory('${esc(name)}')">${esc(name)}${count ? ` (${count})` : ''}</button>`;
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
      list.innerHTML = '<div class="empty"><div class="empty-icon">\uD83D\uDCDD</div><p>暂无草稿</p></div>';
      return;
    }

    list.innerHTML = drafts.map(d => `
      <div class="task-card">
        <div class="task-info">
          <div class="task-title">${esc(d.title || '无标题')}</div>
          <div class="task-sub">
            ${d.style ? `<span class="tag" style="color:var(--accent)">${esc(d.style)}</span>` : ''}
            ${d.platform ? `<span class="tag">${esc(d.platform)}</span>` : ''}
            <span class="task-status ${d.status || 'pending'}">${esc(d.status || 'pending')}</span>
            ${d.copy ? '<span style="color:var(--green);font-size:11px">文案已生成</span>' : ''}
            ${(d.image_urls || []).length ? '<span style="color:var(--green);font-size:11px">有配图</span>' : ''}
            <span style="color:var(--fg3);font-size:12px">${formatTime(d.created_at)}</span>
          </div>
        </div>
        <div class="task-actions">
          <button class="btn btn-ghost btn-sm" onclick="showDraftEditor('${esc(d.id)}')">编辑</button>
          <button class="btn btn-primary btn-sm" onclick="showPostEditorFromDraft('${esc(d.id)}')">发布</button>
          <button class="btn btn-danger btn-sm" onclick="deleteDraft('${esc(d.id)}')">删除</button>
        </div>
      </div>
    `).join('');
  } catch (e) {
    list.innerHTML = '<div class="empty"><p>加载草稿失败: ' + esc(e.message) + '</p></div>';
  }
}

async function showDraftEditor(draftId) {
  editingDraftId = draftId || null;
  currentDraftAnalysis = null;
  hideMsg('draft-modal-msg');

  // Load whisper checkboxes
  const whisperSelect = document.getElementById('draft-whisper-select');
  try {
    const whisperData = await api('/api/creation/whispers');
    const whispers = Array.isArray(whisperData) ? whisperData : (whisperData.items || []);
    if (whisperSelect) {
      whisperSelect.innerHTML = whispers.map(w => `
        <label style="display:flex;align-items:center;gap:4px;padding:2px 0;font-size:13px">
          <input type="checkbox" class="whisper-check" value="${esc(w.id)}">
          <span>${esc(truncate(w.content || '', 50))}</span>
        </label>
      `).join('');
    }
  } catch (e) { /* ignore */ }

  // Load style template cards
  const styleSelect = document.getElementById('draft-style-select');
  try {
    const tmplData = await api('/api/creation/templates');
    allTemplatesCache = Array.isArray(tmplData) ? tmplData : (tmplData.items || []);
    if (styleSelect) {
      styleSelect.innerHTML = allTemplatesCache.map(t => `
        <div class="template-card-sm" onclick="selectStyle('${esc(t.name)}', this)" data-name="${esc(t.name)}"
             style="cursor:pointer;padding:6px 10px;border:1px solid var(--border);border-radius:6px;font-size:12px;min-width:80px;text-align:center">
          <div style="font-weight:600">${esc(t.name)}</div>
          <div style="font-size:10px;color:var(--fg3);margin-top:2px">${esc(truncate(t.description || '', 30))}</div>
        </div>
      `).join('');
    }
  } catch (e) { /* ignore */ }

  // Platform selector
  const platformRow = document.getElementById('draft-platform-row');
  if (platformRow && !platformRow.innerHTML) {
    platformRow.innerHTML = `
      <label>目标平台</label>
      <div style="display:flex;gap:6px;flex-wrap:wrap">
        ${['xiaohongshu','douyin','kuaishou','bilibili','tencent','baijiahao'].map(p =>
          `<label style="font-size:12px;display:flex;align-items:center;gap:3px">
            <input type="radio" name="draft-platform" value="${p}"> ${p}
          </label>`
        ).join('')}
        <label style="font-size:12px;display:flex;align-items:center;gap:3px">
          <input type="radio" name="draft-platform" value="" checked> 不限
        </label>
      </div>
    `;
  }

  // Hidden field for selected style
  let styleHidden = document.getElementById('draft-style-value');
  if (!styleHidden) {
    styleHidden = document.createElement('input');
    styleHidden.type = 'hidden';
    styleHidden.id = 'draft-style-value';
    document.getElementById('draft-modal').querySelector('.modal').appendChild(styleHidden);
  }

  if (editingDraftId) {
    try {
      const d = await api(`/api/creation/drafts/${editingDraftId}`);
      if (d.error) { showMsg('draft-modal-msg', d.error, 'error'); return; }
      document.getElementById('draft-modal-title').textContent = '编辑草稿';
      document.getElementById('draft-title').value = d.title || '';
      document.getElementById('draft-prompt').value = d.prompt || '';
      document.getElementById('draft-copy').value = d.copy || '';
      document.getElementById('draft-tags').value = (d.tags || []).join(', ');

      // Image preview
      const imgPreview = document.getElementById('draft-image-preview');
      if (imgPreview) {
        const urls = d.image_urls || [];
        imgPreview.innerHTML = urls.map(u => `<img src="${esc(u)}" style="max-width:120px;border-radius:6px">`).join('');
      }

      // Check whisper checkboxes
      if (d.whisper_ids && d.whisper_ids.length) {
        const idSet = new Set(d.whisper_ids.map(String));
        document.querySelectorAll('.whisper-check').forEach(cb => {
          cb.checked = idSet.has(cb.value);
        });
      }

      // Select style
      if (d.style) {
        styleHidden.value = d.style;
        const card = document.querySelector(`[data-name="${d.style}"]`);
        if (card) card.classList.add('selected');
      }

      // Select platform
      if (d.platform) {
        const radio = document.querySelector(`input[name="draft-platform"][value="${d.platform}"]`);
        if (radio) radio.checked = true;
      }
    } catch (e) {
      showMsg('draft-modal-msg', '加载草稿失败: ' + e.message, 'error');
    }
  } else {
    document.getElementById('draft-modal-title').textContent = '新建草稿';
    document.getElementById('draft-title').value = '';
    document.getElementById('draft-prompt').value = '';
    document.getElementById('draft-copy').value = '';
    document.getElementById('draft-tags').value = '';
    styleHidden.value = '';
    if (document.getElementById('draft-image-preview')) {
      document.getElementById('draft-image-preview').innerHTML = '';
    }
  }

  openModal('draft-modal');
}

function selectStyle(styleName, el) {
  document.querySelectorAll('#draft-style-select .template-card-sm').forEach(c => c.classList.remove('selected'));
  if (el) el.classList.add('selected');
  const hidden = document.getElementById('draft-style-value');
  if (hidden) hidden.value = styleName;
}

async function saveDraft() {
  const title = document.getElementById('draft-title').value.trim();
  const prompt = document.getElementById('draft-prompt').value.trim();
  const copy = document.getElementById('draft-copy').value.trim();
  const styleEl = document.getElementById('draft-style-value');
  const style = styleEl ? styleEl.value : '';
  const platformRadio = document.querySelector('input[name="draft-platform"]:checked');
  const platform = platformRadio ? platformRadio.value : '';

  const whisperIds = Array.from(document.querySelectorAll('.whisper-check:checked')).map(cb => cb.value);

  const body = {
    title,
    prompt,
    copy,
    style,
    platform,
    whisper_ids: whisperIds,
    tags: document.getElementById('draft-tags').value.split(',').map(t => t.trim()).filter(Boolean),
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

async function generateDraftPipeline() {
  const whisperIds = Array.from(document.querySelectorAll('.whisper-check:checked')).map(cb => cb.value);
  if (!whisperIds.length) { showMsg('draft-modal-msg', '请至少选择一条灵感', 'error'); return; }

  const styleEl = document.getElementById('draft-style-value');
  const style = styleEl ? styleEl.value : '';
  const platformRadio = document.querySelector('input[name="draft-platform"]:checked');
  const platform = platformRadio ? platformRadio.value : '';

  showMsg('draft-modal-msg', '正在一键生成（分析 → 匹配模板 → AI文案 → 配图）...', 'info');

  try {
    const res = await api('/api/creation/drafts/generate', {
      method: 'POST',
      body: { whisper_ids: whisperIds, style, platform, auto_generate: true },
    });
    if (res.error) { showMsg('draft-modal-msg', res.error, 'error'); return; }

    currentDraftAnalysis = res.analysis;
    editingDraftId = res.id || editingDraftId;

    // Fill in the form with generated content
    document.getElementById('draft-title').value = res.title || '';
    document.getElementById('draft-prompt').value = res.prompt || '';
    document.getElementById('draft-copy').value = res.copy || res.generated_text || '';
    document.getElementById('draft-tags').value = (res.tags || []).join(', ');

    // Show image
    if (res.image_url) {
      const imgPreview = document.getElementById('draft-image-preview');
      if (imgPreview) {
        imgPreview.innerHTML = `<img src="${esc(res.image_url)}" style="max-width:200px;border-radius:8px">`;
      }
    }

    // Show analysis
    const analysis = res.analysis || {};
    const analysisMsg = `情绪:${analysis.mood} | 主题:${(analysis.themes||[]).join(',')} | 美学:${analysis.aesthetic} | 风格:${res.style||''}`;
    showMsg('draft-modal-msg', `生成完成! ${analysisMsg}`, 'success');
  } catch (e) {
    showMsg('draft-modal-msg', '生成失败: ' + e.message, 'error');
  }
}

async function deleteDraft(id) {
  if (!confirm('确定删除这个草稿？')) return;
  try {
    await api(`/api/creation/drafts/${id}`, { method: 'DELETE' });
    showMsg('draft-msg', '草稿已删除', 'success');
    loadDrafts();
  } catch (e) {
    showMsg('draft-msg', '删除失败: ' + e.message, 'error');
  }
}

/* ─── Cross-module: Draft → Publish ───────────────────── */

function showPostEditorFromDraft(draftId) {
  // Navigate to publish page with draft context
  if (typeof navigateTo === 'function') {
    navigateTo('publish');
  }
  // Store draft ID for publish page to pick up
  window._pendingPublishDraftId = draftId;
  showMsg('publish-msg', `草稿 #${draftId} 已载入，请在发布页选择账号后发布`, 'info');
}

/* ─── AI Generation (inline in draft editor) ──────────── */

async function generateText() {
  const promptEl = document.getElementById('draft-prompt');
  const prompt = promptEl ? promptEl.value.trim() : '';
  if (!prompt) { showMsg('draft-modal-msg', '请先填写提示词', 'error'); return; }

  showMsg('draft-modal-msg', '正在生成文本...', 'info');

  try {
    const res = await api('/api/creation/ai/generate-text', {
      method: 'POST',
      body: { prompt, draft_id: editingDraftId },
    });
    if (res.error) { showMsg('draft-modal-msg', res.error, 'error'); return; }

    const copyEl = document.getElementById('draft-copy');
    if (copyEl) copyEl.value = res.text || '';
    showMsg('draft-modal-msg', '文本已生成', 'success');
  } catch (e) {
    showMsg('draft-modal-msg', '生成失败: ' + e.message, 'error');
  }
}

async function generateImage() {
  const promptEl = document.getElementById('draft-image-prompt');
  const prompt = promptEl ? promptEl.value.trim() : '';
  if (!prompt) { showMsg('draft-modal-msg', '请填写图片描述', 'error'); return; }

  showMsg('draft-modal-msg', '正在生成图片，请耐心等待...', 'info');

  try {
    const res = await api('/api/creation/ai/generate-image', {
      method: 'POST',
      body: { prompt, draft_id: editingDraftId },
    });
    if (res.error) { showMsg('draft-modal-msg', res.error, 'error'); return; }

    const previewEl = document.getElementById('draft-image-preview');
    if (previewEl && res.image_url) {
      previewEl.innerHTML += `<img src="${esc(res.image_url)}" style="max-width:200px;border-radius:8px">`;
    }
    showMsg('draft-modal-msg', '图片已生成', 'success');
  } catch (e) {
    showMsg('draft-modal-msg', '图片生成失败: ' + e.message, 'error');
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
      list.innerHTML = '<div class="empty"><div class="empty-icon">\uD83D\uDCCB</div><p>暂无模板</p></div>';
      return;
    }

    list.innerHTML = templates.map(t => {
      const pa = t.platform_adaptation || {};
      const platforms = Object.keys(pa);
      return `
      <div class="task-card" style="cursor:pointer" onclick="showTemplateDetail('${esc(t.id)}')">
        <div class="task-info">
          <div class="task-title">
            ${esc(t.name)}
            ${t.is_builtin ? '<span class="tag" style="color:var(--accent)">内置</span>' : ''}
          </div>
          <div class="task-sub">
            <span style="color:var(--fg2)">${esc(truncate(t.description || '', 80))}</span>
            ${(t.tags || []).map(tg => `<span class="tag">${esc(tg)}</span>`).join('')}
          </div>
          ${platforms.length ? `<div style="margin-top:6px;font-size:11px;color:var(--fg3)">适配平台: ${platforms.join(', ')}</div>` : ''}
        </div>
      </div>`;
    }).join('');
  } catch (e) {
    list.innerHTML = '<div class="empty"><p>加载模板失败: ' + esc(e.message) + '</p></div>';
  }
}

async function showTemplateDetail(id) {
  try {
    const t = await api(`/api/creation/templates/${id}`);
    if (t.error) { showMsg('creation-msg', t.error, 'error'); return; }

    const pa = t.platform_adaptation || {};
    const paHtml = Object.entries(pa).map(([k, v]) =>
      `<div style="margin:4px 0"><span class="tag">${esc(k)}</span> ${esc(v)}</div>`
    ).join('');

    // Show as inline panel (not floating toast)
    const panel = document.getElementById('template-detail-panel');
    if (panel) {
      panel.innerHTML = `
        <h3 style="margin:0 0 8px 0">${esc(t.name)} ${t.is_builtin ? '<span class="tag">内置</span>' : ''}</h3>
        <p style="color:var(--fg2);margin:0 0 8px 0">${esc(t.description || '')}</p>
        ${(t.tags || []).length ? '<div style="margin:8px 0">' + t.tags.map(tg => `<span class="tag">${esc(tg)}</span>`).join(' ') + '</div>' : ''}
        <div style="margin-top:8px">
          <div style="font-weight:600;font-size:13px;margin-bottom:4px">文案提示词</div>
          <pre style="background:var(--bg2);padding:10px;border-radius:8px;white-space:pre-wrap;font-size:12px;max-height:200px;overflow:auto;margin:0">${esc(t.copy_prompt || t.prompt_template || '')}</pre>
        </div>
        <div style="margin-top:8px">
          <div style="font-weight:600;font-size:13px;margin-bottom:4px">配图提示词</div>
          <pre style="background:var(--bg2);padding:10px;border-radius:8px;white-space:pre-wrap;font-size:12px;margin:0">${esc(t.image_prompt || '')}</pre>
        </div>
        ${paHtml ? `<div style="margin-top:8px"><div style="font-weight:600;font-size:13px;margin-bottom:4px">平台适配</div>${paHtml}</div>` : ''}
        <button class="btn btn-ghost btn-sm" style="margin-top:8px" onclick="document.getElementById('template-detail-panel').innerHTML=''">关闭</button>
      `;
      panel.style.display = 'block';
    }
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
    el.innerHTML = `调用 ${data.total_calls || 0} 次 | Token ${data.total_tokens || 0} | \u00A5${data.total_cost || '0.00'}`;
  } catch (e) {
    el.innerHTML = '<span style="color:var(--fg3)">加载失败</span>';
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

  if (tab === 'whispers') {
    loadCategories();
    loadWhispers();
  } else if (tab === 'drafts') {
    loadDrafts();
  } else if (tab === 'templates') {
    loadTemplates();
  }
}

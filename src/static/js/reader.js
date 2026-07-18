/* reader.js — Smart Reader (智读) frontend */

// ── Global state ──
let currentBookId = null;
let currentBook = null;
let currentRendition = null;
let annotations = [];
let readingSessionStart = null;

// Chat state
let chatMessages = [];
let currentConversationId = null;
let conversations = [];

// Parse state
let parseTemplates = [];
let parseResults = [];

// Vocab state
let vocabList = [];
let vocabShowMeaning = false;

// Comments state
let comments = [];


// ═══════════════════════════════════════════════════════
// Bookshelf
// ═══════════════════════════════════════════════════════

async function loadBookshelf() {
  const grid = document.getElementById('bookshelf-grid');
  if (!grid) return;
  grid.innerHTML = '<div class="text-center py-3" style="color:var(--fg3)">加载中...</div>';
  try {
    const books = await api('/api/reader/books');
    if (!books || books.length === 0) {
      grid.innerHTML = '<div class="empty"><div class="empty-icon">&#128214;</div><p>书架空空如也，导入你的第一本 EPUB 吧</p></div>';
      return;
    }
    grid.innerHTML = books.map(b => `
      <div class="card" onclick="openBook(${b.id})" style="cursor:pointer;position:relative">
        <div style="height:160px;overflow:hidden;background:var(--bg2);display:flex;align-items:center;justify-content:center;border-radius:var(--radius) var(--radius) 0 0">
          ${b.cover_path ? `<img src="/api/reader/books/${b.id}/cover" style="width:100%;height:100%;object-fit:cover" alt="cover" onerror="this.parentElement.innerHTML='&#128214;'">` : '<span style="font-size:48px">&#128214;</span>'}
        </div>
        <div style="padding:8px">
          <div style="font-weight:600;font-size:13px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(b.title || '未知书名')}</div>
          <div style="font-size:11px;color:var(--fg3)">${esc(b.author || '')}</div>
          <div style="height:3px;background:var(--bg2);border-radius:2px;margin-top:6px">
            <div style="height:100%;background:var(--primary);border-radius:2px;width:${Math.round((b.progress || 0) * 100)}%"></div>
          </div>
        </div>
        <button class="btn btn-ghost btn-sm" style="position:absolute;top:4px;right:4px;font-size:14px;padding:2px 6px" onclick="event.stopPropagation();deleteBook(${b.id})">&times;</button>
      </div>
    `).join('');
  } catch (e) {
    grid.innerHTML = '<div class="text-center py-3" style="color:var(--danger)">加载书架失败</div>';
  }
  loadReadingStats();
}

function importBook() {
  const input = document.getElementById('book-file-input');
  if (!input || !input.files[0]) return;
  const file = input.files[0];
  const fd = new FormData();
  fd.append('file', file);
  showMsg('reader-msg', '正在导入书籍...', 'info');

  fetch('/api/reader/books/import', { method: 'POST', body: fd })
    .then(r => r.json())
    .then(async data => {
      if (data.ok !== false && data.book_id) {
        showMsg('reader-msg', `导入成功，正在进行 AI 解析...`, 'info');
        try {
          const parseRes = await api(`/api/reader/books/${data.book_id}/parse`, {
            method: 'POST',
            body: { template_id: 1 }
          });
          if (parseRes.ok) {
            showMsg('reader-msg', `《${data.title}》导入并解析完成`, 'success');
            autoHideMsg('reader-msg', 'success');
          } else {
            showMsg('reader-msg', `《${data.title}》导入成功，但 AI 解析失败：${parseRes.error || '请检查 AI 设置'}`, 'warning');
          }
        } catch (e) {
          showMsg('reader-msg', `《${data.title}》导入成功，但 AI 解析失败`, 'warning');
        }
      } else {
        showMsg('reader-msg', `导入失败：${data.error || '未知错误'}`, 'error');
      }
      loadBookshelf();
    })
    .catch(() => showMsg('reader-msg', '导入请求失败', 'error'));
}

async function deleteBook(bookId) {
  if (!confirm('确定要删除这本书吗？所有标注、评论、对话数据将一并删除。')) return;
  try {
    await api(`/api/reader/books/${bookId}`, { method: 'DELETE' });
    loadBookshelf();
  } catch (e) { alert('删除失败'); }
}


// ═══════════════════════════════════════════════════════
// Open / Close Reader
// ═══════════════════════════════════════════════════════

async function openBook(bookId) {
  currentBookId = bookId;
  chatMessages = [];
  currentConversationId = null;
  conversations = [];
  vocabList = [];
  comments = [];
  parseResults = [];

  document.getElementById('bookshelf-view').style.display = 'none';
  document.getElementById('reader-view').style.display = 'flex';
  readingSessionStart = Date.now();

  try {
    const info = await api(`/api/reader/books/${bookId}`);
    currentBook = info;
    const titleEl = document.getElementById('reader-book-title');
    if (titleEl) titleEl.textContent = info.title || '';
  } catch (e) {}

  showMsg('reader-msg', '正在加载书籍...', 'info');
  try {
    const resp = await fetch(`/api/reader/books/${bookId}/content`);
    const blob = await resp.blob();
    const blobUrl = URL.createObjectURL(blob);

    const epubBook = ePub(blobUrl);
    await epubBook.ready;
    currentBook.epub = epubBook;
    currentRendition = epubBook.renderTo('epub-viewer', {
      width: '100%', height: '100%', spread: 'none'
    });
    await currentRendition.display();
    hideMsg('reader-msg');

    epubBook.locations.generate(1024).then(() => {
      currentRendition.on('relocated', (location) => {
        if (epubBook.locations._locations.length > 0) {
          const pct = epubBook.locations.percentageFromCfi(location.start.cfi);
          const progressText = document.getElementById('reader-progress-text');
          if (progressText) progressText.textContent = Math.round(pct * 100) + '%';
          api(`/api/reader/books/${currentBookId}`, {
            method: 'PUT', body: JSON.stringify({ progress: pct, current_cfi: location.start.cfi })
          }).catch(() => {});
        }
      });
    });

    currentRendition.on('selected', () => {});

    await Promise.all([loadAnnotations(), loadChapters(), loadConversations(), loadParseTemplates(), loadParseResults(), loadVocab(), loadComments()]);
  } catch (e) {
    showMsg('reader-msg', '加载书籍失败: ' + e.message, 'error');
  }
}

function closeReader() {
  if (readingSessionStart && currentBookId) {
    const duration = Math.floor((Date.now() - readingSessionStart) / 1000);
    if (duration > 5) {
      api(`/api/reader/books/${currentBookId}/sessions`, {
        method: 'POST', body: JSON.stringify({ duration_seconds: duration })
      }).catch(() => {});
    }
  }
  if (currentRendition) { currentRendition.destroy(); currentRendition = null; }
  if (currentBook && currentBook.epub) { currentBook.epub.destroy(); }
  currentBook = null;
  currentBookId = null;
  readingSessionStart = null;

  document.getElementById('reader-view').style.display = 'none';
  document.getElementById('bookshelf-view').style.display = '';
  loadBookshelf();
}

function prevPage() { if (currentRendition) currentRendition.prev(); }
function nextPage() { if (currentRendition) currentRendition.next(); }

function onChapterChange() {
  const sel = document.getElementById('chapter-select');
  if (sel && currentRendition && sel.value) currentRendition.display(sel.value);
}

async function loadChapters() {
  const sel = document.getElementById('chapter-select');
  if (!sel || !currentBook || !currentBook.epub) return;
  try {
    const nav = await currentBook.epub.loaded.navigation;
    sel.innerHTML = nav.toc.map(ch =>
      `<option value="${esc(ch.href)}">${esc(ch.label.trim())}</option>`
    ).join('');
  } catch (e) {}
}


// ═══════════════════════════════════════════════════════
// Tab switching
// ═══════════════════════════════════════════════════════

function switchReaderTab(tab) {
  const tabs = ['annotations', 'parse', 'chat', 'vocab', 'comments'];
  tabs.forEach(t => {
    const btn = document.getElementById('rtab-' + t);
    const panel = document.getElementById('tab-' + t);
    if (btn) btn.classList.toggle('active', t === tab);
    if (panel) panel.classList.toggle('active', t === tab);
  });
}


// ═══════════════════════════════════════════════════════
// Annotations
// ═══════════════════════════════════════════════════════

async function loadAnnotations() {
  if (!currentBookId) return;
  try {
    annotations = await api(`/api/reader/books/${currentBookId}/annotations`) || [];
    renderAnnotations();
    applyHighlights();
  } catch (e) { annotations = []; }
}

function renderAnnotations() {
  const list = document.getElementById('annotation-list');
  if (!list) return;
  if (!annotations.length) {
    list.innerHTML = '<p style="font-size:12px;color:var(--fg3);text-align:center;padding:16px">选中文字后点击上方按钮添加标注</p>';
    return;
  }
  const typeLabels = { highlight: '高亮', bookmark: '书签', note: '笔记' };
  list.innerHTML = annotations.map(a => `
    <div class="card" onclick="jumpToAnnotation(${a.id})" style="cursor:pointer;border-left:3px solid ${esc(a.color || '#fdcb6e')};margin-bottom:6px;padding:8px">
      <div style="font-size:12px;line-height:1.4;margin-bottom:4px">${esc((a.content || '').substring(0, 120))}</div>
      <div style="display:flex;justify-content:space-between;align-items:center">
        <span style="font-size:11px;color:var(--fg3)">${typeLabels[a.type] || a.type}</span>
        <button class="btn btn-ghost btn-sm" style="font-size:12px;padding:0 4px;color:var(--danger)" onclick="event.stopPropagation();deleteAnnotation(${a.id})">&times;</button>
      </div>
    </div>
  `).join('');
}

function applyHighlights() {
  if (!currentRendition || !annotations.length) return;
  annotations.forEach(a => {
    try {
      if (a.cfi_range) currentRendition.annotations.highlight(a.cfi_range, {}, () => jumpToAnnotation(a.id), '', { 'stroke': a.color || '#fdcb6e' });
    } catch (e) {}
  });
}

async function addAnnotation(type) {
  if (!currentRendition || !currentBookId) return;
  const range = currentRendition.getRange();
  if (!range) { alert('请先选中文字'); return; }
  const cfiRange = range.startCfi || '';
  const content = range.toString() || '';
  const color = type === 'highlight' ? '#fdcb6e' : type === 'note' ? '#74b9ff' : '#fdcb6e';
  try {
    await api(`/api/reader/books/${currentBookId}/annotations`, {
      method: 'POST', body: JSON.stringify({ cfi_range: cfiRange, content, type, color })
    });
    loadAnnotations();
  } catch (e) { alert('添加标注失败'); }
}

async function deleteAnnotation(annId) {
  try {
    await api(`/api/reader/annotations/${annId}`, { method: 'DELETE' });
    loadAnnotations();
  } catch (e) {}
}

function jumpToAnnotation(annId) {
  const ann = annotations.find(a => a.id === annId);
  if (ann && currentRendition && ann.cfi_range) {
    try { currentRendition.display(ann.cfi_range); } catch (e) {}
  }
}


// ═══════════════════════════════════════════════════════
// AI Parse
// ═══════════════════════════════════════════════════════

async function loadParseTemplates() {
  try {
    parseTemplates = await api('/api/reader/parse-templates') || [];
    const sel = document.getElementById('parse-template-select');
    if (sel) {
      sel.innerHTML = parseTemplates.map(t =>
        `<option value="${t.id}">${esc(t.name)} — ${esc(t.description || '')}</option>`
      ).join('');
    }
  } catch (e) { parseTemplates = []; }
}

async function loadParseResults() {
  if (!currentBookId) return;
  try {
    parseResults = await api(`/api/reader/books/${currentBookId}/parse-results`) || [];
    renderParseResults();
  } catch (e) { parseResults = []; }
}

function renderParseResults() {
  const list = document.getElementById('parse-results-list');
  if (!list) return;
  if (!parseResults.length) {
    list.innerHTML = '<p style="font-size:12px;color:var(--fg3);text-align:center;padding:16px">选择模板后点击"开始 AI 解析"</p>';
    return;
  }
  list.innerHTML = parseResults.map(r => `
    <div class="card" style="margin-bottom:8px;padding:8px">
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px">
        <span style="font-weight:600;font-size:12px">${esc(r.template_name || '解析')}</span>
        <button class="btn btn-ghost btn-sm" style="font-size:12px;padding:0 4px;color:var(--danger)" onclick="deleteParseResult(${r.id})">&times;</button>
      </div>
      <div style="font-size:12px;line-height:1.6;max-height:300px;overflow-y:auto;white-space:pre-wrap">${esc(r.result_text || '')}</div>
    </div>
  `).join('');
}

async function parseBookWithTemplate() {
  if (!currentBookId) return;
  const sel = document.getElementById('parse-template-select');
  if (!sel || !sel.value) { alert('请选择解析模板'); return; }
  const templateId = parseInt(sel.value);

  showMsg('reader-msg', 'AI 解析中，请稍候（可能需要30秒）...', 'info');
  try {
    const res = await api(`/api/reader/books/${currentBookId}/parse`, {
      method: 'POST', body: JSON.stringify({ template_id: templateId })
    });
    hideMsg('reader-msg');
    if (res.ok) {
      showMsg('reader-msg', `解析完成：${res.template_name}`, 'success');
      await loadParseResults();
    } else {
      showMsg('reader-msg', `解析失败：${res.error}`, 'error');
    }
  } catch (e) {
    hideMsg('reader-msg');
    showMsg('reader-msg', '解析失败: ' + e.message, 'error');
  }
}

async function deleteParseResult(resultId) {
  try {
    await api(`/api/reader/parse-results/${resultId}`, { method: 'DELETE' });
    loadParseResults();
  } catch (e) {}
}


// ═══════════════════════════════════════════════════════
// AI Chat (with conversation history)
// ═══════════════════════════════════════════════════════

async function loadConversations() {
  if (!currentBookId) return;
  try {
    conversations = await api(`/api/reader/books/${currentBookId}/conversations`) || [];
    renderConversationSelect();
    if (conversations.length > 0) {
      await loadConversationMessages(conversations[0].id);
    } else {
      chatMessages = [];
      renderChatMessages();
    }
  } catch (e) { conversations = []; }
}

function renderConversationSelect() {
  const sel = document.getElementById('chat-conv-select');
  if (!sel) return;
  if (conversations.length === 0) {
    sel.innerHTML = '<option value="">新建对话...</option>';
    return;
  }
  sel.innerHTML = conversations.map(c => {
    const t = new Date(c.created_at * 1000).toLocaleString('zh-CN', { month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit' });
    return `<option value="${c.id}">${esc(c.title || t)}</option>`;
  }).join('');
}

async function onConversationChange() {
  const sel = document.getElementById('chat-conv-select');
  if (!sel || !sel.value) return;
  await loadConversationMessages(parseInt(sel.value));
}

async function loadConversationMessages(convId) {
  currentConversationId = convId;
  try {
    const conv = await api(`/api/reader/conversations/${convId}`);
    if (conv && conv.messages) {
      chatMessages = conv.messages.map(m => ({
        role: m.role === 'user' ? 'user' : 'ai',
        text: m.content
      }));
    } else {
      chatMessages = [];
    }
  } catch (e) { chatMessages = []; }
  renderChatMessages();
}

function newConversation() {
  currentConversationId = null;
  chatMessages = [];
  renderChatMessages();
  const sel = document.getElementById('chat-conv-select');
  if (sel) sel.value = '';
}

async function deleteConversation() {
  if (!currentConversationId) return;
  if (!confirm('确定删除此对话？')) return;
  try {
    await api(`/api/reader/conversations/${currentConversationId}`, { method: 'DELETE' });
    currentConversationId = null;
    chatMessages = [];
    renderChatMessages();
    loadConversations();
  } catch (e) {}
}

async function sendChatMessage() {
  const input = document.getElementById('chat-input');
  if (!input || !currentBookId) return;
  const question = input.value.trim();
  if (!question) return;
  input.value = '';

  chatMessages.push({ role: 'user', text: question });
  renderChatMessages();
  const box = document.getElementById('chat-messages');
  if (box) box.scrollTop = box.scrollHeight;

  try {
    const res = await api(`/api/reader/books/${currentBookId}/chat`, {
      method: 'POST',
      body: JSON.stringify({ question, conversation_id: currentConversationId })
    });
    chatMessages.push({ role: 'ai', text: res.answer || '...' });
    if (res.conversation_id && !currentConversationId) {
      currentConversationId = res.conversation_id;
      loadConversations();
    }
  } catch (e) {
    chatMessages.push({ role: 'ai', text: '请求失败，请重试。' });
  }
  renderChatMessages();
  if (box) box.scrollTop = box.scrollHeight;
}

function renderChatMessages() {
  const box = document.getElementById('chat-messages');
  if (!box) return;
  if (!chatMessages.length) {
    box.innerHTML = '<p style="font-size:12px;color:var(--fg3);text-align:center;padding:16px">问我关于这本书的任何问题</p>';
    return;
  }
  box.innerHTML = chatMessages.map(m => {
    if (m.role === 'user') {
      return `<div style="text-align:right;margin-bottom:8px"><span style="display:inline-block;background:var(--primary);color:#fff;padding:6px 10px;border-radius:12px 12px 2px 12px;font-size:12px;max-width:85%;text-align:left">${esc(m.text)}</span></div>`;
    }
    return `<div style="text-align:left;margin-bottom:8px"><span style="display:inline-block;background:var(--bg2);padding:6px 10px;border-radius:12px 12px 12px 2px;font-size:12px;max-width:85%;white-space:pre-wrap">${esc(m.text)}</span></div>`;
  }).join('');
}


// ═══════════════════════════════════════════════════════
// Vocab (难词标注)
// ═══════════════════════════════════════════════════════

async function loadVocab() {
  if (!currentBookId) return;
  try {
    vocabList = await api(`/api/reader/books/${currentBookId}/vocab`) || [];
    renderVocab();
  } catch (e) { vocabList = []; }
}

async function scanVocab() {
  if (!currentBookId) return;
  const sel = document.getElementById('vocab-level-select');
  const level = sel ? sel.value : 'cet6';

  showMsg('reader-msg', '正在扫描难词...', 'info');
  try {
    const res = await api(`/api/reader/books/${currentBookId}/scan-vocab`, {
      method: 'POST', body: JSON.stringify({ level })
    });
    hideMsg('reader-msg');
    if (res.ok) {
      showMsg('reader-msg', `扫描完成：匹配 ${res.total_matched} 个词`, 'success');
      vocabList = res.vocab || [];
      renderVocab();
    }
  } catch (e) {
    hideMsg('reader-msg');
    showMsg('reader-msg', '扫描失败', 'error');
  }
}

function renderVocab() {
  const list = document.getElementById('vocab-list');
  const countEl = document.getElementById('vocab-count');
  if (!list) return;
  if (countEl) countEl.textContent = vocabList.length ? `共 ${vocabList.length} 个难词` : '';

  if (!vocabList.length) {
    list.innerHTML = '<p style="font-size:12px;color:var(--fg3);text-align:center;padding:16px">选择难度后点击"扫描"</p>';
    return;
  }
  list.innerHTML = vocabList.map(v => `
    <div class="vocab-item" style="padding:6px 0;border-bottom:1px solid var(--border);display:flex;justify-content:space-between;align-items:center">
      <div>
        <span style="font-weight:600;font-size:13px">${esc(v.word)}</span>
        <span style="font-size:11px;color:var(--fg3);margin-left:4px">${esc(v.phonetic || '')}</span>
        <div class="vocab-meaning" style="font-size:11px;color:var(--fg2);margin-top:2px;${vocabShowMeaning ? '' : 'display:none'}">${esc(v.meaning || '')}</div>
      </div>
      <div style="display:flex;align-items:center;gap:4px">
        <span style="font-size:10px;color:var(--fg3)">${v.level || ''}</span>
        <button class="btn btn-ghost btn-sm" style="font-size:12px;padding:0 4px;color:var(--danger)" onclick="deleteVocab(${v.id})">&times;</button>
      </div>
    </div>
  `).join('');
}

function toggleVocabDisplay() {
  vocabShowMeaning = !vocabShowMeaning;
  const btn = document.getElementById('vocab-toggle-btn');
  if (btn) btn.textContent = vocabShowMeaning ? '收起释义' : '展开释义';
  document.querySelectorAll('.vocab-meaning').forEach(el => {
    el.style.display = vocabShowMeaning ? '' : 'none';
  });
}

async function deleteVocab(vocabId) {
  try {
    await api(`/api/reader/vocab/${vocabId}`, { method: 'DELETE' });
    vocabList = vocabList.filter(v => v.id !== vocabId);
    renderVocab();
  } catch (e) {}
}


// ═══════════════════════════════════════════════════════
// Comments (评论)
// ═══════════════════════════════════════════════════════

async function loadComments() {
  if (!currentBookId) return;
  try {
    comments = await api(`/api/reader/books/${currentBookId}/comments`) || [];
    renderComments();
  } catch (e) { comments = []; }
}

async function addComment() {
  if (!currentBookId) return;
  const input = document.getElementById('comment-input');
  const chapterInput = document.getElementById('comment-chapter-input');
  const content = input ? input.value.trim() : '';
  if (!content) { alert('请输入评论内容'); return; }

  try {
    await api(`/api/reader/books/${currentBookId}/comments`, {
      method: 'POST',
      body: JSON.stringify({ content, chapter: chapterInput ? chapterInput.value : '' })
    });
    if (input) input.value = '';
    if (chapterInput) chapterInput.value = '';
    loadComments();
  } catch (e) { alert('评论发布失败'); }
}

function renderComments() {
  const list = document.getElementById('comments-list');
  if (!list) return;
  if (!comments.length) {
    list.innerHTML = '<p style="font-size:12px;color:var(--fg3);text-align:center;padding:16px">暂无评论</p>';
    return;
  }
  // Build tree: top-level comments + nested replies
  const topLevel = comments.filter(c => !c.parent_id);
  const replies = comments.filter(c => c.parent_id);

  list.innerHTML = topLevel.map(c => {
    const cReplies = replies.filter(r => r.parent_id === c.id);
    const time = new Date(c.created_at * 1000).toLocaleString('zh-CN', { month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit' });
    return `
      <div class="card" style="margin-bottom:8px;padding:8px">
        <div style="font-size:12px;line-height:1.5">${esc(c.content)}</div>
        <div style="display:flex;justify-content:space-between;align-items:center;margin-top:4px">
          <span style="font-size:10px;color:var(--fg3)">${time}${c.chapter ? ' · ' + esc(c.chapter) : ''}</span>
          <div style="display:flex;gap:4px">
            <button class="btn btn-ghost btn-sm" style="font-size:11px;padding:0 4px" onclick="replyToComment(${c.id})">回复</button>
            <button class="btn btn-ghost btn-sm" style="font-size:12px;padding:0 4px;color:var(--danger)" onclick="deleteComment(${c.id})">&times;</button>
          </div>
        </div>
        ${cReplies.map(r => `
          <div style="margin-left:16px;margin-top:6px;padding:6px;background:var(--bg2);border-radius:var(--radius)">
            <div style="font-size:12px;line-height:1.4">${esc(r.content)}</div>
            <div style="display:flex;justify-content:space-between;align-items:center;margin-top:2px">
              <span style="font-size:10px;color:var(--fg3)">${new Date(r.created_at * 1000).toLocaleString('zh-CN', {month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit'})}</span>
              <button class="btn btn-ghost btn-sm" style="font-size:12px;padding:0 4px;color:var(--danger)" onclick="deleteComment(${r.id})">&times;</button>
            </div>
          </div>
        `).join('')}
      </div>
    `;
  }).join('');
}

async function replyToComment(parentId) {
  const content = prompt('回复内容：');
  if (!content || !content.trim()) return;
  try {
    await api(`/api/reader/books/${currentBookId}/comments`, {
      method: 'POST', body: JSON.stringify({ content: content.trim(), parent_id: parentId })
    });
    loadComments();
  } catch (e) { alert('回复失败'); }
}

async function deleteComment(commentId) {
  if (!confirm('确定删除此评论？')) return;
  try {
    await api(`/api/reader/comments/${commentId}`, { method: 'DELETE' });
    loadComments();
  } catch (e) {}
}


// ═══════════════════════════════════════════════════════
// Export / Import
// ═══════════════════════════════════════════════════════

async function exportBookData() {
  if (!currentBookId) return;
  try {
    const data = await api(`/api/reader/books/${currentBookId}/export`);
    const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `智读数据_${(data.book && data.book.title) || 'book'}.json`;
    a.click();
    URL.revokeObjectURL(url);
    showMsg('reader-msg', '导出成功', 'success');
  } catch (e) {
    showMsg('reader-msg', '导出失败', 'error');
  }
}

function importBookData() {
  const input = document.getElementById('import-data-input');
  if (!input || !input.files[0]) return;
  const file = input.files[0];
  const reader = new FileReader();
  reader.onload = async (e) => {
    try {
      const data = JSON.parse(e.target.result);
      if (!data.version) { alert('无效的导出文件格式'); return; }
      showMsg('reader-msg', '正在导入数据...', 'info');
      const res = await api(`/api/reader/books/${currentBookId}/import-data`, {
        method: 'POST', body: JSON.stringify(data)
      });
      hideMsg('reader-msg');
      if (res.ok) {
        showMsg('reader-msg', '数据导入成功！', 'success');
        await Promise.all([loadAnnotations(), loadConversations(), loadParseResults(), loadVocab(), loadComments()]);
      } else {
        showMsg('reader-msg', `导入失败：${res.error}`, 'error');
      }
    } catch (err) {
      hideMsg('reader-msg');
      showMsg('reader-msg', '导入失败：JSON 解析错误', 'error');
    }
  };
  reader.readAsText(file);
  input.value = '';
}


// ═══════════════════════════════════════════════════════
// Reading Stats
// ═══════════════════════════════════════════════════════

async function loadReadingStats() {
  const el = document.getElementById('reading-stats-bar');
  if (!el) return;
  try {
    const stats = await api('/api/reader/stats');
    const totalMin = Math.round((stats.total_time || 0) / 60);
    el.innerHTML = `总阅读 ${totalMin} 分钟 · 日均 ${stats.daily_avg || 0} 分钟 · 连续 ${stats.streak || 0} 天`;
  } catch (e) {
    el.innerHTML = '';
  }
}


// ═══════════════════════════════════════════════════════
// Utilities
// ═══════════════════════════════════════════════════════

function esc(s) {
  if (!s) return '';
  return String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
}

// Init
document.addEventListener('DOMContentLoaded', () => {
  window.addEventListener('beforeunload', () => {
    if (readingSessionStart && currentBookId) {
      const duration = Math.floor((Date.now() - readingSessionStart) / 1000);
      if (duration > 5) {
        navigator.sendBeacon(`/api/reader/books/${currentBookId}/sessions`, JSON.stringify({ duration_seconds: duration }));
      }
    }
  });
});

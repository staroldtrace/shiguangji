/* reader.js — Reader module frontend (时光机) */

// Global state
let currentBookId = null;
let currentBook = null;
let currentRendition = null;
let chatMessages = [];
let readingSessionStart = null;
let annotations = [];

// ============ Bookshelf ============

async function loadBookshelf() {
  const grid = document.getElementById('bookshelf-grid');
  if (!grid) return;
  grid.innerHTML = '<div class="text-center py-5"><div class="spinner-border text-primary"></div></div>';
  try {
    const books = await api('/api/reader/books');
    if (!books || books.length === 0) {
      grid.innerHTML = '<div class="text-center py-5 text-muted"><i class="bi bi-book" style="font-size:3rem"></i><p>书架空空如也，快去导入一本书吧！</p></div>';
      return;
    }
    grid.innerHTML = books.map(b => `
      <div class="col" onclick="openBook(${b.id})" style="cursor:pointer">
        <div class="card h-100 shadow-sm">
          <div class="card-img-top bg-light d-flex align-items-center justify-content-center" style="height:200px;overflow:hidden">
            ${b.cover_url ? `<img src="${esc(b.cover_url)}" class="w-100 h-100" style="object-fit:cover" alt="cover">` : `<i class="bi bi-book text-muted" style="font-size:3rem"></i>`}
          </div>
          <div class="card-body p-2">
            <h6 class="card-title mb-1 text-truncate">${esc(b.title || '未知书名')}</h6>
            <small class="text-muted">${esc(b.author || '未知作者')}</small>
            <div class="progress mt-2" style="height:4px">
              <div class="progress-bar" style="width:${Math.round((b.progress || 0) * 100)}%"></div>
            </div>
          </div>
          <div class="card-footer p-2 text-end">
            <button class="btn btn-sm btn-outline-danger" onclick="event.stopPropagation();deleteBook(${b.id})"><i class="bi bi-trash"></i></button>
          </div>
        </div>
      </div>
    `).join('');
  } catch (e) {
    grid.innerHTML = '<div class="text-center py-5 text-danger">加载书架失败</div>';
  }
}

function importBook() {
  const input = document.getElementById('book-file-input');
  if (!input) return;
  input.value = '';
  input.onchange = async () => {
    const file = input.files[0];
    if (!file) return;
    const fd = new FormData();
    fd.append('file', file);
    showMsg('bookshelf-msg', '正在导入...', 'info');
    try {
      await api('/api/reader/books/import', { method: 'POST', body: fd });
      hideMsg('bookshelf-msg');
      showMsg('bookshelf-msg', '导入成功！', 'success');
      loadBookshelf();
    } catch (e) {
      showMsg('bookshelf-msg', '导入失败', 'danger');
    }
  };
  input.click();
}

async function deleteBook(bookId) {
  if (!confirm('确定要删除这本书吗？')) return;
  try {
    await api(`/api/reader/books/${bookId}`, { method: 'DELETE' });
    loadBookshelf();
  } catch (e) {
    alert('删除失败');
  }
}

async function openBook(bookId) {
  currentBookId = bookId;
  document.getElementById('bookshelf-view')?.classList.add('d-none');
  document.getElementById('reader-view')?.classList.remove('d-none');
  readingSessionStart = Date.now();

  // Load book info for title
  try {
    const info = await api(`/api/reader/books/${bookId}`);
    const titleEl = document.getElementById('reader-title');
    if (titleEl) titleEl.textContent = info.title || '';
  } catch (e) {}

  // Load book content as blob
  showMsg('reader-msg', '正在加载书籍...', 'info');
  try {
    const resp = await fetch(`/api/reader/books/${bookId}/content`, {
      headers: { 'Authorization': 'Bearer ' + (localStorage.getItem('token') || '') }
    });
    const blob = await resp.blob();
    const blobUrl = URL.createObjectURL(blob);

    currentBook = ePub(blobUrl);
    await currentBook.ready;
    currentRendition = currentBook.renderTo('epub-viewer', {
      width: '100%',
      height: '100%',
      spread: 'none'
    });
    await currentRendition.display();
    hideMsg('reader-msg');

    // Generate locations for progress
    currentBook.locations.generate(1024).then(() => {
      currentRendition.on('relocated', (location) => {
        if (currentBook.locations) {
          const progress = currentBook.locations.percentageFromCfi(location.start.cfi);
          updateProgressUI(progress);
        }
      });
    });

    // Text selection for annotations
    currentRendition.on('selected', (cfiRange) => {
      // Show annotation toolbar or auto-popup
    });

    // Load annotations, chapters, stats in parallel
    await Promise.all([loadAnnotations(), loadChapters()]);
  } catch (e) {
    showMsg('reader-msg', '加载书籍失败', 'danger');
  }
}

function closeReader() {
  // Track session
  if (readingSessionStart && currentBookId) {
    const duration = Math.floor((Date.now() - readingSessionStart) / 1000);
    if (duration > 5) {
      api(`/api/reader/books/${currentBookId}/sessions`, {
        method: 'POST',
        body: JSON.stringify({ duration })
      }).catch(() => {});
    }
  }

  // Cleanup epub
  if (currentRendition) { currentRendition.destroy(); currentRendition = null; }
  if (currentBook) { currentBook.destroy(); currentBook = null; }

  currentBookId = null;
  readingSessionStart = null;
  document.getElementById('reader-view')?.classList.add('d-none');
  document.getElementById('bookshelf-view')?.classList.remove('d-none');
  loadBookshelf();
}

function prevPage() {
  if (currentRendition) currentRendition.prev();
}

function nextPage() {
  if (currentRendition) currentRendition.next();
}

function onChapterChange() {
  const sel = document.getElementById('chapter-select');
  if (!sel || !currentRendition) return;
  const cfi = sel.value;
  if (cfi) currentRendition.display(cfi);
}

function onProgressChange() {
  if (!currentBookId || !currentBook) return;
  const slider = document.getElementById('progress-slider');
  if (!slider) return;
  const pct = parseFloat(slider.value) / 100;
  if (currentBook.locations) {
    const cfi = currentBook.locations.cfiFromPercentage(pct);
    if (currentRendition) currentRendition.display(cfi);
  }
}

async function loadChapters() {
  const sel = document.getElementById('chapter-select');
  if (!sel || !currentBook) return;
  try {
    const nav = await currentBook.loaded.navigation;
    sel.innerHTML = nav.toc.map((ch, i) =>
      `<option value="${esc(ch.href)}">${esc(ch.label.trim())}</option>`
    ).join('');
  } catch (e) {}
}

function updateProgressUI(progress) {
  const bar = document.getElementById('reading-progress-bar');
  const pctText = document.getElementById('reading-pct-text');
  const pct = Math.round(progress * 100);
  if (bar) bar.style.width = pct + '%';
  if (pctText) pctText.textContent = pct + '%';
  // Save progress to backend
  if (currentBookId) {
    api(`/api/reader/books/${currentBookId}`, {
      method: 'PUT',
      body: JSON.stringify({ progress })
    }).catch(() => {});
  }
}

// ============ Annotations ============

async function loadAnnotations() {
  if (!currentBookId) return;
  const list = document.getElementById('annotation-list');
  if (!list) return;
  try {
    annotations = await api(`/api/reader/books/${currentBookId}/annotations`) || [];
    renderAnnotations();
    applyHighlights();
  } catch (e) {
    annotations = [];
  }
}

function renderAnnotations() {
  const list = document.getElementById('annotation-list');
  if (!list) return;
  if (annotations.length === 0) {
    list.innerHTML = '<p class="text-muted small">暂无标注</p>';
    return;
  }
  list.innerHTML = annotations.map(a => `
    <div class="card mb-2" onclick="jumpToAnnotation(${a.id})" style="cursor:pointer;border-left:4px solid ${esc(a.color || '#ffc107')}">
      <div class="card-body p-2">
        <p class="mb-1 small">${esc(truncate(a.content || '', 100))}</p>
        <div class="d-flex justify-content-between">
          <small class="text-muted">${esc(a.type || 'highlight')}</small>
          <button class="btn btn-sm p-0 text-danger" onclick="event.stopPropagation();deleteAnnotation(${a.id})"><i class="bi bi-x"></i></button>
        </div>
      </div>
    </div>
  `).join('');
}

function applyHighlights() {
  if (!currentRendition || !annotations.length) return;
  annotations.forEach(a => {
    try {
      currentRendition.annotations.highlight(a.cfi_range, {}, (e) => {
        jumpToAnnotation(a.id);
      }, '', { 'stroke': a.color || '#ffc107' });
    } catch (e) {}
  });
}

async function addAnnotation(type) {
  if (!currentRendition || !currentBookId) return;
  const range = currentRendition.getRange();
  if (!range) { alert('请先选择文字'); return; }
  const cfiRange = range.startCfi || range.cfi;
  const content = range.toString() || '';
  const color = type === 'highlight' ? '#ffc107' : type === 'note' ? '#0dcaf0' : '#ffc107';
  try {
    await api(`/api/reader/books/${currentBookId}/annotations`, {
      method: 'POST',
      body: JSON.stringify({ cfi_range: cfiRange, content, type, color })
    });
    loadAnnotations();
  } catch (e) {
    alert('添加标注失败');
  }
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
    currentRendition.display(ann.cfi_range);
  }
}

// ============ AI Chat ============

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
      body: JSON.stringify({ question })
    });
    chatMessages.push({ role: 'ai', text: res.answer || res.message || '...' });
  } catch (e) {
    chatMessages.push({ role: 'ai', text: '请求失败，请重试。' });
  }
  renderChatMessages();
  if (box) box.scrollTop = box.scrollHeight;
}

function renderChatMessages() {
  const box = document.getElementById('chat-messages');
  if (!box) return;
  box.innerHTML = chatMessages.map(m => {
    if (m.role === 'user') {
      return `<div class="d-flex justify-content-end mb-2"><div class="bg-primary text-white rounded p-2 px-3" style="max-width:80%">${esc(m.text)}</div></div>`;
    }
    return `<div class="d-flex justify-content-start mb-2"><div class="bg-white border rounded p-2 px-3" style="max-width:80%">${esc(m.text)}</div></div>`;
  }).join('');
}

// ============ Reading Stats ============

async function loadReadingStats() {
  const el = document.getElementById('reading-stats');
  if (!el) return;
  try {
    const stats = await api('/api/reader/stats');
    el.innerHTML = `
      <div class="row text-center">
        <div class="col"><h4>${stats.total_time || 0}</h4><small class="text-muted">总阅读时长(分钟)</small></div>
        <div class="col"><h4>${stats.daily_avg || 0}</h4><small class="text-muted">日均(分钟)</small></div>
        <div class="col"><h4>${stats.streak || 0}</h4><small class="text-muted">连续天数</small></div>
      </div>`;
  } catch (e) {
    el.innerHTML = '<p class="text-muted">暂无统计数据</p>';
  }
}

// Handle chat input enter key
document.addEventListener('DOMContentLoaded', () => {
  const chatInput = document.getElementById('chat-input');
  if (chatInput) {
    chatInput.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); sendChatMessage(); }
    });
  }
  // Track session on unload
  window.addEventListener('beforeunload', () => {
    if (readingSessionStart && currentBookId) {
      const duration = Math.floor((Date.now() - readingSessionStart) / 1000);
      if (duration > 5) {
        navigator.sendBeacon(`/api/reader/books/${currentBookId}/sessions`, JSON.stringify({ duration }));
      }
    }
  });
});

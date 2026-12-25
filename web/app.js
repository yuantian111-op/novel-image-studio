(function () {
  'use strict';

  var S = {
    cfg: null, styles: [], ratios: [], books: [], gallery: [],
    book: null, chapters: [], no: 0, chapterText: '',
    scenes: [], idx: 0, selText: '', style: 'auto', genre: null,
    job: null, timer: null, fetchId: null, fetchTimer: null, results: []
  };

  function $(s) { return document.querySelector(s); }
  function el(tag, cls, txt) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (txt != null) e.textContent = txt;
    return e;
  }
  function api(path, opts) {
    opts = opts || {};
    return fetch(path, {
      method: opts.method || 'GET',
      headers: { 'Content-Type': 'application/json' },
      body: opts.body ? JSON.stringify(opts.body) : undefined
    }).then(function (r) { return r.json(); })
      .catch(function (e) { return { ok: false, error: '请求失败：' + e }; });
  }
  function toast(msg, kind) {
    var t = el('div', 'toast' + (kind ? ' ' + kind : ''), msg);
    $('#toasts').appendChild(t);
    setTimeout(function () {
      t.style.transition = '.25s'; t.style.opacity = '0'; t.style.transform = 'translateX(10px)';
      setTimeout(function () { t.remove(); }, 260);
    }, kind === 'err' ? 5200 : 2600);
  }
  function trim(s) { return String(s == null ? '' : s).replace(/\s+/g, ' ').trim(); }

  // ------------------------------------------------------------ 启动
  function boot() {
    api('/api/state').then(function (r) {
      if (!r.ok) { toast('服务未就绪', 'err'); return; }
      S.cfg = r.settings; S.styles = r.styles || []; S.ratios = r.ratios || []; S.gallery = r.gallery || []; S.comfy = r.comfy || null;
      fillSelects();
      paintStatus(r.comfy);
      paintSettings();
      bind();
      loadBooks();
      paintResults();
    });
  }

  function fillSelects() {
    var st = $('#styleSel');
    st.innerHTML = '<option value="auto">自动（按题材）</option>';
    S.styles.forEach(function (s) {
      var o = el('option', null, s.name + ' · ' + s.desc);
      o.value = s.id; st.appendChild(o);
    });
    var rt = $('#ratioSel');
    rt.innerHTML = '';
    S.ratios.forEach(function (r) { var o = el('option', null, r); o.value = r; rt.appendChild(o); });
    rt.value = (S.cfg && S.cfg.ui && S.cfg.ui.ratio) || '3:4';
    st.value = 'auto';
    st.onchange = function () { S.style = st.value; reAnalyze(); };
    rt.onchange = function () { S.ratio = rt.value; reAnalyze(); };
    S.ratio = rt.value;
  }

  function paintStatus(c) {
    var box = $('#engineStatus'), txt = box.querySelector('.es-text');
    box.classList.remove('on', 'off');
    if (c && c.online) { box.classList.add('on'); txt.textContent = '引擎在线 · ' + (c.version || '') + ' · ' + (c.models || []).length + ' 个模型'; }
    else { box.classList.add('off'); txt.textContent = '引擎离线 · 去设置里检查'; }
  }

  // ------------------------------------------------------------ 绑定
  function bind() {
    $('#btnSearch').onclick = doSearch;
    $('#q').addEventListener('keydown', function (e) { if (e.key === 'Enter') doSearch(); });
    $('#btnGen').onclick = generate;
    $('#btnSettings').onclick = function () { paintSettings(); openModal('#modalSettings'); };
    $('#btnHelp').onclick = function () { openModal('#modalHelp'); };
    $('#btnSaveSettings').onclick = saveSettings;
    $('#btnTestComfy').onclick = testComfy;
    $('#btnTestLLM').onclick = testLLM;
    $('#btnTestProxy').onclick = testProxy;
    $('#imgBackend').onchange = toggleBackend;
    $('#btnPasteMode').onclick = function () { togglePaste(true); };
    $('#btnPasteClose').onclick = function () { togglePaste(false); };
    $('#btnPasteAll').onclick = function () {
      var t = $('#pasteText').value.trim();
      if (t.length < 20) { toast('太短了', 'err'); return; }
      applySelection(t, '粘贴文本');
    };
    document.querySelectorAll('[data-close]').forEach(function (b) {
      b.onclick = function () { b.closest('.modal').classList.add('hidden'); };
    });
    document.querySelectorAll('.tab').forEach(function (t) {
      t.onclick = function () {
        document.querySelectorAll('.tab').forEach(function (x) { x.classList.remove('active'); });
        document.querySelectorAll('.tabpane').forEach(function (x) { x.classList.remove('active'); });
        t.classList.add('active');
        document.getElementById(t.dataset.tab).classList.add('active');
      };
    });
    document.addEventListener('mousedown', function (e) {
      if (e.target.closest('#modalSettings, #modalHelp')) return;
      if (!e.target.closest('.modal')) document.querySelectorAll('.modal').forEach(function (m) { m.classList.add('hidden'); });
    });
    document.addEventListener('keydown', function (e) {
      if (e.key === 'Escape') document.querySelectorAll('.modal').forEach(function (m) { m.classList.add('hidden'); });
      if ((e.ctrlKey || e.metaKey) && e.key === 'Enter' && !$('#btnGen').disabled) generate();
    });
    var body = $('#readerBody');
    body.addEventListener('mouseup', onSelect);
    body.addEventListener('touchend', onSelect);
    var p = $('#pasteText');
    p.addEventListener('mouseup', onTextareaSelect);
    p.addEventListener('keyup', onTextareaSelect);
  }

  function openModal(sel) { $(sel).classList.remove('hidden'); }

  // ------------------------------------------------------------ 搜索
  function doSearch() {
    var q = $('#q').value.trim();
    if (!q) { toast('输入书名，或粘贴目录页地址', 'err'); return; }
    if (/^https?:\/\//i.test(q)) { grab(q, ''); return; }
    $('#searchHint').textContent = '搜索中…';
    $('#results').classList.remove('hidden');
    $('#results').innerHTML = '';
    api('/api/search?q=' + encodeURIComponent(q)).then(function (r) {
      if (!r.ok) { $('#searchHint').textContent = r.error || '搜索失败'; return; }
      var items = r.items || [];
      if (!items.length) {
        $('#searchHint').textContent = '没搜到。可以把该书的目录页地址直接粘到上面。';
      } else {
        $('#searchHint').textContent = '找到 ' + items.length + ' 个结果，点一个开始抓';
      }
      renderResults(items);
    });
  }

  function renderResults(items) {
    var box = $('#results');
    box.innerHTML = '';
    items.forEach(function (it) {
      var d = el('div', 'result');
      var h = el('h4');
      if (it.source) { var tag = el('span', 'tag', it.source); h.appendChild(tag); }
      h.appendChild(document.createTextNode(it.title || it.url));
      d.appendChild(h);
      d.appendChild(el('p', null, (it.author ? it.author + ' · ' : '') + trim(it.desc || it.url).slice(0, 60)));
      d.onclick = function () { grab(it.url, it.title); };
      box.appendChild(d);
    });
  }

  function grab(url, title) {
    toast('开始抓取' + (title ? '《' + title + '》' : '') + '…');
    $('#searchHint').textContent = '解析目录中…';
    api('/api/fetch/start', {
      method: 'POST',
      body: { url: url, mode: 'count', limit: 10, delay: 0.6, title: title || '' }
    }).then(function (r) {
      if (!r.ok) { $('#searchHint').textContent = r.error || '提交失败'; toast(r.error || '提交失败', 'err'); return; }
      S.fetchId = r.jobId;
      pollFetch();
    });
  }

  function pollFetch() {
    if (!S.fetchId) return;
    api('/api/fetch/job/' + S.fetchId).then(function (r) {
      if (!r.ok) { S.fetchId = null; return; }
      var j = r.job;
      if (j.status === 'running' || j.status === 'queued') {
        $('#searchHint').textContent = '抓取中 ' + j.done + '/' + j.total + (j.current ? ' · ' + String(j.current).slice(0, 20) : '');
        setTimeout(pollFetch, 1500);
        return;
      }
      S.fetchId = null;
      if (j.status === 'done' || j.status === 'cancelled') {
        $('#searchHint').textContent = '完成：' + j.title + ' · ' + (j.saved || j.total) + ' 章';
        $('#results').classList.add('hidden');
        toast('《' + j.title + '》已入库', 'ok');
        loadBooks();
        if (j.bookId) openBook(j.bookId);
      } else {
        $('#searchHint').textContent = '抓取失败：' + (j.error || '未知');
        toast('抓取失败：' + (j.error || ''), 'err');
      }
    });
  }

  // ------------------------------------------------------------ 书架
  function loadBooks() {
    api('/api/books').then(function (r) {
      if (!r.ok) return;
      S.books = r.items || [];
      renderShelf();
    });
  }

  function renderShelf() {
    var box = $('#shelf');
    box.innerHTML = '';
    $('#shelfCount').textContent = S.books.length;
    if (!S.books.length) {
      var e = el('div', 'empty small');
      e.appendChild(el('p', null, '书架是空的'));
      box.appendChild(e);
      return;
    }
    S.books.forEach(function (b) {
      var d = el('div', 'book' + (S.book && S.book.id === b.id ? ' active' : ''));
      d.appendChild(el('h4', null, b.title));
      d.appendChild(el('p', null, (b.author ? b.author + ' · ' : '') + b.chapters + ' 章 · ' +
        (b.chars > 10000 ? (b.chars / 10000).toFixed(1) + ' 万字' : b.chars + ' 字')));
      var del = el('button', 'del', '✕');
      del.onclick = function (ev) {
        ev.stopPropagation();
        if (!confirm('删除《' + b.title + '》？')) return;
        api('/api/books/' + b.id, { method: 'DELETE' }).then(function () {
          if (S.book && S.book.id === b.id) resetReader();
          loadBooks();
        });
      };
      d.appendChild(del);
      d.onclick = function () { openBook(b.id); };
      box.appendChild(d);
    });
  }

  function resetReader() {
    S.book = null; S.chapters = []; S.no = 0; S.chapterText = ''; S.genre = null;
    $('#readerTitle').textContent = '还没有打开书';
    $('#readerMeta').textContent = '左边搜一本书，或者直接粘贴一段小说';
    $('#readerBody').innerHTML = '';
    $('#chapterSel').classList.add('hidden');
    $('#btnPrev').classList.add('hidden');
    $('#btnNext').classList.add('hidden');
    $('#genreLine').textContent = '';
  }

  function openBook(id) {
    api('/api/books/' + id).then(function (r) {
      if (!r.ok) { toast('打开失败', 'err'); return; }
      S.book = r.book;
      S.chapters = r.book.chapters || [];
      localStorage.setItem('mojin.book', id);
      renderShelf();
      $('#readerTitle').textContent = r.book.title;
      $('#readerMeta').textContent = (r.book.author ? r.book.author + ' · ' : '') +
        S.chapters.length + ' 章' + (r.book.source ? ' · ' + String(r.book.source).slice(0, 40) : '');
      var sel = $('#chapterSel');
      sel.innerHTML = '';
      S.chapters.forEach(function (c, i) {
        var o = el('option', null, String(c.title || ('第 ' + (i + 1) + ' 章')).slice(0, 34));
        o.value = String(i + 1); sel.appendChild(o);
      });
      sel.classList.remove('hidden');
      $('#btnPrev').classList.remove('hidden');
      $('#btnNext').classList.remove('hidden');
      sel.onchange = function () { loadChapter(parseInt(sel.value, 10)); };
      $('#btnPrev').onclick = function () { if (S.no > 1) loadChapter(S.no - 1); };
      $('#btnNext').onclick = function () { if (S.no < S.chapters.length) loadChapter(S.no + 1); };
      togglePaste(false);
      loadChapter(1);
      detectGenre(r.book.title, '');
    });
  }

  function loadChapter(n) {
    if (!S.book) return;
    S.no = n;
    $('#readerBody').innerHTML = '<div class="reader-loading">读取中…</div>';
    api('/api/books/' + S.book.id + '/ch/' + n).then(function (r) {
      if (!r.ok) { $('#readerBody').innerHTML = '<div class="reader-loading">这一章读不到</div>'; return; }
      renderChapter(r.chapter);
      if (n === 1) detectGenre(S.book.title, r.chapter.text || '');
    });
  }

  function renderChapter(ch) {
    S.chapterText = ch.text || '';
    var body = $('#readerBody');
    body.innerHTML = '';
    var inner = el('div', 'reader-inner');
    inner.appendChild(el('h3', null, ch.title || ('第 ' + ch.index + ' 章')));
    var txt = el('div', 'reader-text');
    String(ch.text || '').split(/\n+/).forEach(function (line) {
      var s = line.trim();
      if (s) txt.appendChild(el('p', null, s));
    });
    inner.appendChild(txt);
    var foot = el('div', 'reader-foot');
    var prev = el('button', 'btn ghost', '← 上一章');
    prev.disabled = !ch.prev;
    prev.onclick = function () { if (ch.prev) loadChapter(ch.prev); };
    var nxt = el('button', 'btn primary', '下一章 →');
    nxt.disabled = !ch.next;
    nxt.onclick = function () { if (ch.next) loadChapter(ch.next); };
    foot.appendChild(prev); foot.appendChild(nxt);
    inner.appendChild(foot);
    body.appendChild(inner);
    body.scrollTop = 0;
    $('#chapterSel').value = String(ch.index);
    $('#readerMeta').textContent = '共 ' + ch.total + ' 章 · 本章 ' + (ch.chars || 0) + ' 字 · 划选任意段落即可生图';
  }

  // ------------------------------------------------------------ 题材 → 画风
  function detectGenre(title, text) {
    api('/api/genre', { method: 'POST', body: { title: title || '', text: (text || '').slice(0, 3000) } })
      .then(function (r) {
        if (!r.ok) return;
        S.genre = r;
        paintGenre();
        if (S.style === 'auto' && S.scenes.length) reAnalyze();
      });
  }

  function paintGenre() {
    var line = $('#genreLine');
    if (!S.genre) { line.textContent = ''; return; }
    var name = S.genre.name || '通用';
    var sty = S.genre.style || 'cinematic';
    var styName = (S.styles.filter(function (s) { return s.id === sty; })[0] || {}).name || sty;
    var conf = Math.round((S.genre.confidence || 0) * 100);
    line.innerHTML = '';
    line.appendChild(document.createTextNode('题材判定：'));
    var b = el('b', null, name);
    line.appendChild(b);
    line.appendChild(document.createTextNode(' · 置信 ' + conf + '% · 自动画风 ' + styName));
  }

  function resolvedStyle() {
    if (S.style !== 'auto') return S.style;
    return (S.genre && S.genre.style) || 'cinematic';
  }

  // ------------------------------------------------------------ 选中
  function onSelect() {
    setTimeout(function () {
      var sel = window.getSelection();
      var text = sel ? String(sel).trim() : '';
      if (!text || text.length < 6) return;
      applySelection(text, S.book ? (S.book.title + ' · 第' + S.no + '章') : '选中文本');
    }, 10);
  }

  function onTextareaSelect(e) {
    var t = e.target;
    var s = t.value.substring(t.selectionStart, t.selectionEnd).trim();
    if (s.length >= 6) applySelection(s, '粘贴文本');
  }

  function applySelection(text, src) {
    S.selText = text;
    var box = $('#selText');
    box.classList.add('on');
    box.textContent = text.length > 220 ? text.slice(0, 220) + '…' : text;
    $('#genSrc').textContent = (src || '') + ' · ' + text.length + ' 字';
    analyze(text);
  }

  function reAnalyze() {
    if (S.selText) analyze(S.selText);
  }

  // ------------------------------------------------------------ 分镜/提示词
  function analyze(text) {
    var style = resolvedStyle();
    var body = { text: text, style: style, ratio: S.ratio, granularity: 'medium',
                 maxScenes: text.length > 900 ? 3 : (text.length > 380 ? 2 : 1), engine: 'auto', lang: 'cn' };
    $('#prompt').value = '正在读文…';
    api('/api/analyze', { method: 'POST', body: body }).then(function (r) {
      if (!r.ok) { $('#prompt').value = ''; toast(r.error || '分镜失败', 'err'); return; }
      S.scenes = r.scenes || [];
      S.idx = 0;
      renderScenes();
      if (r.warning) toast(r.warning, 'err');
    });
  }

  function renderScenes() {
    var tabs = $('#sceneTabs');
    tabs.innerHTML = '';
    if (S.scenes.length > 1) {
      tabs.classList.remove('hidden');
      S.scenes.forEach(function (s, i) {
        var b = el('button', 'scene-tab' + (i === S.idx ? ' on' : ''), String(s.title || ('镜头 ' + (i + 1))).slice(0, 12));
        b.onclick = function () { S.idx = i; renderScenes(); };
        tabs.appendChild(b);
      });
    } else {
      tabs.classList.add('hidden');
    }
    var s = S.scenes[S.idx];
    $('#prompt').value = s ? (s.prompt || '') : '';
    $('#genSrc').textContent = (s ? (s.title || '') : '') + ' · ' + (s ? (s.shot || '') : '');
    if (s && s.ratio) { $('#ratioSel').value = s.ratio; S.ratio = s.ratio; }
  }

  // ------------------------------------------------------------ 出图
  function generate() {
    if (S.job) { toast('还有一张在生成', 'err'); return; }
    var s = S.scenes[S.idx];
    var prompt = $('#prompt').value.trim();
    if (!prompt) { toast('先选一段文字', 'err'); return; }
    var seed = $('#seed').value.trim();
    var item = {
      sceneId: 'sel', title: (S.book ? S.book.title.slice(0, 12) + ' · ' : '') + ((s && s.title) || '选中段落'),
      prompt: prompt, negative: (s && s.negative) || '', ratio: $('#ratioSel').value,
      seed: seed ? parseInt(seed, 10) : null, batch: 1
    };
    S.results.unshift({ pending: true, title: item.title });
    paintResults();
    var btn = $('#btnGen');
    btn.disabled = true;
    api('/api/generate', { method: 'POST', body: { items: [item] } }).then(function (r) {
      if (!r.ok) { S.results = S.results.filter(function (x) { return !x.pending; }); paintResults(); btn.disabled = false; toast(r.error || '提交失败', 'err'); return; }
      S.job = r.jobId;
      startPolling();
    });
  }

  function startPolling() {
    if (S.timer) clearInterval(S.timer);
    S.timer = setInterval(tick, 1400);
    tick();
  }

  function tick() {
    if (!S.job) return;
    api('/api/job/' + S.job).then(function (r) {
      if (!r.ok) { stopPolling(); return; }
      var j = r.job;
      var pct = j.total ? Math.round(j.done / j.total * 100) : 0;
      $('#jobFill').style.width = Math.max(4, pct) + '%';
      $('#jobText').textContent = '出图中 ' + j.done + '/' + j.total + (j.current ? ' · ' + j.current : '');
      (j.results || []).forEach(function (item) {
        if (S.results.some(function (x) { return x.id === item.id; })) return;
        S.results = S.results.filter(function (x) { return !x.pending; });
        S.results.unshift(item);
        S.gallery.unshift(item);
        paintResults();
      });
      if (j.errors && j.errors.length) {
        S.results = S.results.filter(function (x) { return !x.pending; });
        paintResults();
        toast('生成失败：' + j.errors[0].error, 'err');
      }
      if (j.status === 'done' || j.status === 'error') {
        stopPolling();
        $('#btnGen').disabled = false;
      }
    });
  }

  function stopPolling() {
    if (S.timer) clearInterval(S.timer);
    S.timer = null; S.job = null;
    $('#jobbar').classList.add('hidden');
  }

  function paintResults() {
    var box = $('#genResults');
    box.innerHTML = '';
    var list = S.results.length ? S.results : S.gallery.slice(0, 6);
    if (!list.length) {
      var e = el('div', 'empty small');
      e.appendChild(el('p', null, '生成的图会排在这里'));
      box.appendChild(e);
      return;
    }
    list.forEach(function (it) {
      if (it.pending) {
        var p = el('div', 'gen-item pending', '正在出图…');
        box.appendChild(p);
        return;
      }
      var d = el('div', 'gen-item');
      var img = el('img');
      img.src = it.url; img.loading = 'lazy';
      img.onclick = function () { window.open(it.url, '_blank'); };
      d.appendChild(img);
      d.appendChild(el('div', 'm', (it.title || '') + ' · ' + (it.elapsed || 0) + 's · seed ' + it.seed));
      box.appendChild(d);
    });
  }

  // ------------------------------------------------------------ 粘贴模式
  function togglePaste(on) {
    $('#pasteMode').classList.toggle('hidden', !on);
    $('#readerBody').classList.toggle('hidden', on);
    if (on) $('#pasteText').focus();
  }

  // ------------------------------------------------------------ 设置
  function toggleBackend() {
    var b = $('#imgBackend').value;
    $('#comfyFields').classList.toggle('hidden', b !== 'comfyui');
    $('#openaiFields').classList.toggle('hidden', b !== 'openai');
    $('#sdFields').classList.toggle('hidden', b !== 'sdwebui');
  }

  function paintSettings() {
    if (!S.cfg) return;
    var im = S.cfg.image, f = S.cfg.fetch || {}, l = S.cfg.llm;
    $('#imgBackend').value = im.backend || 'comfyui';
    $('#comfyUrl').value = im.comfy_url || '';
    $('#comfyClip').value = im.clip || '';
    $('#comfyVae').value = im.vae || '';
    $('#imgSteps').value = im.steps || 8;
    $('#imgCfg').value = im.cfg || 1;
    $('#oaBase').value = im.openai_base || '';
    $('#oaModel').value = im.openai_model || '';
    $('#sdUrl').value = im.sd_url || '';
    fillModels(im.model);
    $('#proxyMode').value = f.proxy_mode || 'system';
    $('#fetchProxy').value = f.proxy || '';
    $('#fetchTimeout').value = f.timeout || 25;
    $('#fetchRetries').value = f.retries == null ? 2 : f.retries;
    $('#fetchDelayCfg').value = f.delay == null ? 0.8 : f.delay;
    $('#fetchMax').value = f.max_chapters || 5000;
    $('#llmProvider').value = l.provider || 'rule';
    $('#llmBase').value = l.base_url || '';
    $('#llmModel').value = l.model || '';
    $('#llmKey').value = '';
    $('#llmKey').placeholder = l.api_key_set ? '已保存' : '未填写';
    toggleBackend();
  }

  function fillModels(cur) {
    var sel = $('#comfyModel');
    sel.innerHTML = '';
    var models = (S.comfy && S.comfy.models) || [];
    var pre = ['krea2_turbo-int4_convrot.safetensors', 'krea2_turbo_int8_convrot.safetensors',
      'krea2_turbo_anime_fp8_e4m3.safetensors', 'krea2_raw_fp8_scaled.safetensors'];
    var list = [];
    pre.forEach(function (m) { if (models.indexOf(m) >= 0) list.push(m); });
    models.forEach(function (m) { if (list.indexOf(m) < 0) list.push(m); });
    if (!list.length) list = pre;
    list.forEach(function (m) { var o = el('option', null, m); o.value = m; sel.appendChild(o); });
    sel.value = cur && list.indexOf(cur) >= 0 ? cur : list[0];
  }

  function saveSettings() {
    var body = {
      image: {
        backend: $('#imgBackend').value, comfy_url: $('#comfyUrl').value.trim(),
        model: $('#comfyModel').value, steps: parseInt($('#imgSteps').value || '8', 10),
        cfg: parseFloat($('#imgCfg').value || '1'), clip: $('#comfyClip').value.trim(),
        vae: $('#comfyVae').value.trim(), openai_base: $('#oaBase').value.trim(),
        openai_model: $('#oaModel').value.trim(), sd_url: $('#sdUrl').value.trim()
      },
      fetch: {
        proxy_mode: $('#proxyMode').value, proxy: $('#fetchProxy').value.trim(),
        timeout: parseInt($('#fetchTimeout').value || '25', 10),
        retries: parseInt($('#fetchRetries').value || '0', 10),
        delay: parseFloat($('#fetchDelayCfg').value || '0.8'),
        max_chapters: parseInt($('#fetchMax').value || '5000', 10)
      },
      llm: {
        provider: $('#llmProvider').value, base_url: $('#llmBase').value.trim(),
        model: $('#llmModel').value.trim()
      }
    };
    var k = $('#llmKey').value.trim();
    if (k) body.llm.api_key = k;
    api('/api/settings', { method: 'POST', body: body }).then(function (r) {
      if (!r.ok) { toast(r.error || '保存失败', 'err'); return; }
      S.cfg = r.settings;
      toast('已保存', 'ok');
      $('#modalSettings').classList.add('hidden');
      api('/api/health/comfy?force=1').then(function (h) { if (h.ok) { S.comfy = h.comfy; paintStatus(h.comfy); } });
    });
  }

  function testComfy() {
    var out = $('#comfyTestOut');
    out.textContent = '检测中…'; out.className = 'test-out';
    api('/api/test/comfy', { method: 'POST', body: {} }).then(function (r) {
      if (r.ok && r.comfy && r.comfy.online) {
        out.textContent = '在线 · ' + (r.comfy.models || []).length + ' 个模型'; out.className = 'test-out ok';
      } else { out.textContent = (r.comfy && r.comfy.error) || '离线'; out.className = 'test-out err'; }
    });
  }

  function testLLM() {
    var out = $('#llmTestOut');
    out.textContent = '测试中…'; out.className = 'test-out';
    api('/api/test/llm', {
      method: 'POST',
      body: { base_url: $('#llmBase').value.trim(), model: $('#llmModel').value.trim(), api_key: $('#llmKey').value.trim() }
    }).then(function (r) {
      if (r.ok) { out.textContent = '连通 · ' + (r.reply || ''); out.className = 'test-out ok'; }
      else { out.textContent = r.error || '失败'; out.className = 'test-out err'; }
    });
  }

  function testProxy() {
    var out = $('#proxyTestOut');
    out.textContent = '连接中…'; out.className = 'test-out';
    api('/api/test/net', {
      method: 'POST',
      body: { url: $('#proxyTestUrl').value.trim() || 'https://www.royalroad.com/',
              proxy: $('#fetchProxy').value.trim(), mode: $('#proxyMode').value }
    }).then(function (r) {
      if (r.ok) { out.textContent = '通 · ' + r.ms + 'ms · HTTP ' + r.status; out.className = 'test-out ok'; }
      else { out.textContent = r.error || '失败'; out.className = 'test-out err'; }
    });
  }

  document.addEventListener('DOMContentLoaded', boot);
  if (document.readyState !== 'loading') boot();
})();

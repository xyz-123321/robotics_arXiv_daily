(() => {
  'use strict';
  const root = new URL('../', document.currentScript.src);
  const validId = /^\d{4}\.\d{4,5}$/;
  const icon = '<svg width="15" height="17" viewBox="0 0 16 18" aria-hidden="true">' +
    '<path d="M3 2h10v14l-5-3.5L3 16z" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round"/></svg>';

  function setup(box) {
    const topic = box.dataset.topic;
    const key = 'robotics-reading:v1:' + root.pathname + topic;
    const noteKey = key + ':note';
    const ends = box.dataset.pageEnds.split(' ').filter(Boolean);
    const table = document.querySelector('.paper-table[data-topic="' + CSS.escape(topic) + '"]');
    const rows = new Map();
    const anchor = id => 'paper-' + topic + '-' + id;

    box.innerHTML =
      '<div class="reading-line"><strong>' + icon + '阅读记录</strong>' +
      '<span class="reading-state" role="status"></span></div>' +
      '<div class="reading-line reading-entry"><span class="reading-hint">点击论文日期下的「读到这里」标记进度</span>' +
      '<a class="reading-title" target="_blank" rel="noopener noreferrer" hidden></a>' +
      '<a class="reading-resume" hidden>继续阅读</a>' +
      '<button type="button" class="reading-clear" hidden>清除标记</button></div>' +
      '<textarea rows="1" maxlength="2000" aria-label="本栏阅读备注" placeholder="写下本栏的阅读进度或备注…"></textarea>';
    const state = box.querySelector('.reading-state');
    const hint = box.querySelector('.reading-hint');
    const title = box.querySelector('.reading-title');
    const resume = box.querySelector('.reading-resume');
    const clear = box.querySelector('.reading-clear');
    const note = box.querySelector('textarea');
    let marker = null;

    function unavailable() {
      state.textContent = '浏览器未允许保存，刷新后记录可能丢失';
      state.classList.add('reading-error');
    }

    function save(name, value) {
      try {
        if (value) localStorage.setItem(name, value);
        else localStorage.removeItem(name);
        state.textContent = '已保存到本浏览器';
        state.classList.remove('reading-error');
        return true;
      } catch {
        unavailable();
        return false;
      }
    }

    function paint() {
      const id = marker?.id;
      const here = rows.has(id);
      // The generator sorts by descending ID. New papers can shift every page.
      const page = id ? ends.findIndex(end => id >= end) + 1 : 0;
      const currentPage = Number(box.nextElementSibling?.nextElementSibling
        ?.querySelector('[aria-current="page"]')?.textContent || 1);
      const missing = id && !here && (!page || page === currentPage);
      hint.hidden = !!id && !missing;
      hint.textContent = missing ? '本栏未找到这篇论文，可点标题查看原文' :
        '点击论文日期下的「读到这里」标记进度';
      title.hidden = clear.hidden = !id;
      resume.hidden = !id || !!missing;
      if (id) {
        title.textContent = marker.title;
        title.href = 'https://arxiv.org/abs/' + id;
        title.title = id + ' · ' + marker.title;
        resume.href = (here ? '' : new URL('papers/' + topic + '/page-' + page + '.html', root).href) +
          '#' + anchor(id);
      }
      for (const [paper, row] of rows) {
        const active = paper === id;
        row.tr.classList.toggle('reading-current', active);
        row.button.setAttribute('aria-pressed', String(active));
        row.label.textContent = active ? '已标记' : '读到这里';
      }
    }

    function restore() {
      try {
        const saved = localStorage.getItem(key);
        marker = null;
        if (saved) {
          const data = JSON.parse(saved);
          if (validId.test(data?.id) && typeof data.title === 'string') marker = data;
        }
        note.value = localStorage.getItem(noteKey) || '';
        state.textContent = marker || note.value ? '已保存到本浏览器' : '仅保存在本浏览器';
      } catch { unavailable(); }
      paint();
    }

    for (const tr of table?.querySelectorAll('tbody tr') || []) {
      const id = tr.cells[3]?.querySelector('a')?.textContent.trim();
      if (!validId.test(id)) continue;
      const paperTitle = tr.cells[1].textContent.trim();
      tr.id = anchor(id);
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'reading-mark';
      button.innerHTML = icon + '<span></span>';
      button.setAttribute('aria-label', '读到这里 · ' + id);
      tr.cells[0].append(button);
      rows.set(id, {tr, button, label: button.querySelector('span')});
      button.addEventListener('click', () => {
        marker = marker?.id === id ? null : {id, title: paperTitle};
        const saved = save(key, marker ? JSON.stringify(marker) : '');
        paint();
        if (!saved) button.querySelector('span').textContent = '未能保存';
      });
    }
    clear.addEventListener('click', () => {
      marker = null;
      save(key, '');
      paint();
      note.focus();
    });
    note.addEventListener('input', () => save(noteKey, note.value));
    window.addEventListener('storage', event => {
      if (!event.key || event.key === key || event.key === noteKey) restore();
    });
    window.addEventListener('pageshow', event => { if (event.persisted) restore(); });
    restore();
    box.hidden = false;
  }

  document.querySelectorAll('.reading-box').forEach(setup);
  function locate() {
    if (!location.hash.startsWith('#paper-')) return;
    const row = document.getElementById(location.hash.slice(1));
    if (row) {
      row.scrollIntoView({block: 'center'});
      row.querySelector('.reading-mark')?.focus({preventScroll: true});
    }
  }
  window.addEventListener('hashchange', locate);
  window.addEventListener('load', locate);
})();

/* Compact modal-based topic access manager for Django Jazzmin Users changelist */

(function () {
  let modalEl = null;
  let activeBtn = null;
  let catalogCache = null;

  function getCsrfToken() {
    const input = document.querySelector('input[name="csrfmiddlewaretoken"]');
    if (input && input.value) return input.value;
    const match = document.cookie.match(/(?:^| )csrftoken=([^;]+)/);
    return match ? decodeURIComponent(match[1]) : '';
  }

  function getCatalog() {
    if (catalogCache !== null) return catalogCache;
    const script = document.getElementById('topic-access-catalog');
    if (!script) {
      catalogCache = [];
      return catalogCache;
    }
    try {
      catalogCache = JSON.parse(script.textContent || '[]');
    } catch (_err) {
      catalogCache = [];
    }
    return catalogCache;
  }

  function setStatus(text, isError) {
    if (!modalEl) return;
    const status = modalEl.querySelector('.ta-status');
    if (!status) return;
    status.textContent = text;
    status.classList.remove('is-ok', 'is-err', 'is-visible');
    status.classList.add('is-visible', isError ? 'is-err' : 'is-ok');
    clearTimeout(status._hideTimer);
    status._hideTimer = setTimeout(() => {
      status.classList.remove('is-visible');
    }, 2000);
  }

  function ensureModal() {
    if (modalEl) return modalEl;

    const backdrop = document.createElement('div');
    backdrop.id = 'topic-access-modal';
    backdrop.className = 'ta-modal-backdrop';
    backdrop.hidden = true;
    backdrop.innerHTML = [
      '<div class="ta-modal" role="dialog" aria-modal="true" aria-labelledby="ta-modal-title">',
      '  <div class="ta-modal-header">',
      '    <div>',
      '      <h4 id="ta-modal-title" class="ta-title"></h4>',
      '      <div class="ta-subtitle"></div>',
      '    </div>',
      '    <button type="button" class="ta-close-x" aria-label="Закрыть">&times;</button>',
      '  </div>',
      '  <div class="ta-controls">',
      '    <label class="ta-full-toggle">',
      '      <input type="checkbox" class="ta-full-checkbox">',
      '      <span>Полный доступ ко всем темам</span>',
      '    </label>',
      '    <div class="ta-range-row">',
      '      <span class="ta-range-label">Открыть темы 1 –</span>',
      '      <input type="number" min="1" class="ta-range-input" placeholder="N">',
      '      <button type="button" class="ta-btn ta-btn-primary ta-apply-range">Применить</button>',
      '      <button type="button" class="ta-btn ta-btn-danger ta-clear-all">Снять все</button>',
      '    </div>',
      '    <input type="search" class="ta-search" placeholder="Поиск темы по номеру или названию...">',
      '  </div>',
      '  <div class="ta-topic-list"></div>',
      '  <div class="ta-modal-footer">',
      '    <span class="ta-counter"></span>',
      '    <span class="ta-status" aria-live="polite"></span>',
      '    <button type="button" class="ta-btn ta-btn-secondary ta-done-btn">Готово</button>',
      '  </div>',
      '</div>',
    ].join('');

    document.body.appendChild(backdrop);

    backdrop.addEventListener('click', (event) => {
      if (event.target === backdrop) closeModal();
    });
    backdrop.querySelector('.ta-close-x').addEventListener('click', closeModal);
    backdrop.querySelector('.ta-done-btn').addEventListener('click', closeModal);

    backdrop.querySelector('.ta-search').addEventListener('input', (event) => {
      const q = (event.target.value || '').trim().toLowerCase();
      backdrop.querySelectorAll('.ta-topic-item').forEach((item) => {
        const hay = (item.dataset.searchText || '').toLowerCase();
        item.style.display = !q || hay.includes(q) ? 'flex' : 'none';
      });
    });

    backdrop.querySelector('.ta-full-checkbox').addEventListener('change', (event) => {
      sendToggle({ mode: 'full', topic_id: null, enabled: event.target.checked });
    });

    backdrop.querySelector('.ta-apply-range').addEventListener('click', () => {
      const input = backdrop.querySelector('.ta-range-input');
      const upto = parseInt(input.value, 10);
      if (!upto || upto < 1) {
        input.focus();
        setStatus('Укажите номер темы ≥ 1', true);
        return;
      }
      sendToggle({ mode: 'range', upto });
    });

    backdrop.querySelector('.ta-range-input').addEventListener('keydown', (event) => {
      if (event.key === 'Enter') {
        event.preventDefault();
        backdrop.querySelector('.ta-apply-range').click();
      }
    });

    backdrop.querySelector('.ta-clear-all').addEventListener('click', () => {
      sendToggle({ mode: 'clear' });
    });

    backdrop.querySelector('.ta-topic-list').addEventListener('change', (event) => {
      const cb = event.target.closest('.ta-topic-checkbox');
      if (!cb) return;
      sendToggle({
        mode: 'topic',
        topic_id: Number(cb.dataset.topicId),
        enabled: cb.checked,
      });
    });

    document.addEventListener('keydown', (event) => {
      if (event.key === 'Escape' && modalEl && !modalEl.hidden) {
        closeModal();
      }
    });

    modalEl = backdrop;
    return modalEl;
  }

  function renderModalState(hasFull, allowedIds) {
    if (!modalEl) return;
    const topics = getCatalog();
    const allowedSet = new Set((allowedIds || []).map(Number));

    const fullCb = modalEl.querySelector('.ta-full-checkbox');
    fullCb.checked = Boolean(hasFull);

    const listEl = modalEl.querySelector('.ta-topic-list');
    if (!topics.length) {
      listEl.innerHTML = '<div class="ta-empty">Темы курса ещё не загружены.</div>';
    } else if (!listEl.dataset.built) {
      listEl.innerHTML = '';
      topics.forEach((topic) => {
        const label = document.createElement('label');
        label.className = 'ta-topic-item';
        label.dataset.searchText = `${topic.number} ${topic.title}`;

        const cb = document.createElement('input');
        cb.type = 'checkbox';
        cb.className = 'ta-topic-checkbox';
        cb.dataset.topicId = String(topic.id);

        const span = document.createElement('span');
        span.textContent = topic.title;

        label.appendChild(cb);
        label.appendChild(span);
        listEl.appendChild(label);
      });
      listEl.dataset.built = '1';
    }

    listEl.querySelectorAll('.ta-topic-checkbox').forEach((cb) => {
      const tid = Number(cb.dataset.topicId);
      if (hasFull) {
        cb.checked = true;
        cb.disabled = true;
      } else {
        cb.checked = allowedSet.has(tid);
        cb.disabled = false;
      }
    });

    const openCount = hasFull ? topics.length : allowedSet.size;
    modalEl.querySelector('.ta-counter').textContent = `Открыто: ${openCount} / ${topics.length}`;
  }

  function setBusy(isBusy) {
    if (!modalEl) return;
    modalEl.querySelectorAll('.ta-full-checkbox, .ta-apply-range, .ta-clear-all, .ta-range-input').forEach((el) => {
      el.disabled = isBusy;
    });
    if (isBusy) {
      modalEl.querySelectorAll('.ta-topic-checkbox').forEach((cb) => {
        cb.disabled = true;
      });
    }
  }

  function updateRowFromResponse(data) {
    if (!activeBtn) return;
    activeBtn.dataset.hasFull = data.has_full_access ? '1' : '0';
    activeBtn.dataset.allowedIds = JSON.stringify(data.allowed_topic_ids || []);
    const cell = activeBtn.closest('.topic-access-cell');
    const badge = cell ? cell.querySelector('.topic-access-badge') : null;
    if (badge) {
      badge.textContent = data.summary_text || '';
      badge.classList.remove('is-full', 'is-partial', 'is-none');
      if (data.badge_class) badge.classList.add(data.badge_class);
    }
    if (data.request_approved && cell) {
      const row = cell.closest('tr');
      const statusBadge = row ? row.querySelector('.ar-status-badge') : null;
      if (statusBadge && statusBadge.classList.contains('is-pending')) {
        statusBadge.textContent = 'Одобрена';
        statusBadge.classList.remove('is-pending', 'is-rejected');
        statusBadge.classList.add('is-approved');
      }
      const rejectBtn = cell.querySelector('.ar-btn-reject');
      if (rejectBtn) rejectBtn.remove();
    }
  }

  async function sendToggle(payload) {
    if (!activeBtn || !modalEl) return;
    const url = activeBtn.dataset.toggleUrl;
    if (!url) return;

    setBusy(true);
    try {
      const response = await fetch(url, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'X-CSRFToken': getCsrfToken(),
        },
        body: JSON.stringify(payload),
      });
      const data = await response.json();
      if (!response.ok || !data.ok) {
        throw new Error(data.error || 'Ошибка сохранения');
      }

      updateRowFromResponse(data);
      renderModalState(data.has_full_access, data.allowed_topic_ids);
      setBusy(false);
      if (data.has_full_access) {
        modalEl.querySelectorAll('.ta-topic-checkbox').forEach((cb) => {
          cb.disabled = true;
        });
      }
      setStatus('Сохранено ✓', false);
      if (window.refreshAccessRequestNotifications) {
        window.refreshAccessRequestNotifications();
      }
    } catch (_err) {
      const prevFull = activeBtn.dataset.hasFull === '1';
      let prevIds = [];
      try {
        prevIds = JSON.parse(activeBtn.dataset.allowedIds || '[]');
      } catch (_e) {
        prevIds = [];
      }
      renderModalState(prevFull, prevIds);
      setBusy(false);
      if (prevFull) {
        modalEl.querySelectorAll('.ta-topic-checkbox').forEach((cb) => {
          cb.disabled = true;
        });
      }
      setStatus('Ошибка сохранения!', true);
    }
  }

  function openModal(btn) {
    activeBtn = btn;
    const modal = ensureModal();
    const topics = getCatalog();

    modal.querySelector('.ta-title').textContent = btn.dataset.userName || 'Студент';
    modal.querySelector('.ta-subtitle').textContent = btn.dataset.userPhone || '';
    const rangeInput = modal.querySelector('.ta-range-input');
    rangeInput.max = topics.length || '';
    rangeInput.value = '';
    modal.querySelector('.ta-search').value = '';
    modal.querySelectorAll('.ta-topic-item').forEach((item) => {
      item.style.display = 'flex';
    });

    const hasFull = btn.dataset.hasFull === '1';
    let allowedIds = [];
    try {
      allowedIds = JSON.parse(btn.dataset.allowedIds || '[]');
    } catch (_e) {
      allowedIds = [];
    }

    renderModalState(hasFull, allowedIds);
    modal.hidden = false;
    document.body.style.overflow = 'hidden';
  }

  function closeModal() {
    if (!modalEl) return;
    modalEl.hidden = true;
    document.body.style.overflow = '';
    activeBtn = null;
  }

  document.addEventListener('click', (event) => {
    const cell = event.target.closest('.topic-access-cell');
    if (cell) {
      // Prevent Django/Jazzmin changelist row click from toggling row selection checkbox
      event.stopPropagation();
    }
    const arWrap = event.target.closest('.ar-actions-wrap');
    if (arWrap) {
      event.stopPropagation();
    }

    const openBtn = event.target.closest('.topic-access-open-btn');
    if (openBtn) {
      event.preventDefault();
      openModal(openBtn);
      return;
    }

    const decideBtn = event.target.closest('.ar-decide-btn');
    if (decideBtn && arWrap) {
      event.preventDefault();
      handleAccessRequestDecision(arWrap, decideBtn);
    }
  });

  function applyDecisionToRow(wrap, data) {
    if (!wrap) return;
    const row = wrap.closest('tr');
    const badge = row ? row.querySelector('.ar-status-badge') : null;
    if (badge) {
      badge.textContent = data.status_label || '';
      badge.classList.remove('is-pending', 'is-approved', 'is-rejected');
      if (data.badge_class) badge.classList.add(data.badge_class);
    }

    const rejectBtn = wrap.querySelector('.ar-btn-reject');
    if (rejectBtn) rejectBtn.remove();

    if (window.refreshAccessRequestNotifications) {
      window.refreshAccessRequestNotifications();
    }
  }

  async function handleAccessRequestDecision(wrap, btn) {
    const url = btn.dataset.decideUrl;
    const decision = btn.dataset.decision;
    if (!url || !decision) return;

    const payload = { decision };
    if (decision === 'reject') {
      const reason = window.prompt('Причина отказа (необязательно):', '');
      if (reason === null) return;
      payload.admin_comment = reason;
    }

    btn.disabled = true;
    try {
      const response = await fetch(url, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'X-CSRFToken': getCsrfToken(),
        },
        body: JSON.stringify(payload),
      });
      const data = await response.json();
      if (!response.ok || !data.ok) {
        throw new Error(data.error || 'Ошибка');
      }
      applyDecisionToRow(wrap, data);
    } catch (_err) {
      btn.disabled = false;
      window.alert('Не удалось сохранить решение по заявке.');
    }
  }
})();

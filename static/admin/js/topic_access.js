/* Instant per-topic checkbox access toggles inside Django Jazzmin Users changelist */

(function () {
  function getCsrfToken() {
    const input = document.querySelector('input[name="csrfmiddlewaretoken"]');
    if (input && input.value) return input.value;
    const match = document.cookie.match(/(?:^| )csrftoken=([^;]+)/);
    return match ? decodeURIComponent(match[1]) : '';
  }

  function showStatus(wrap, text, isError) {
    const status = wrap.querySelector('.topic-access-status');
    if (!status) return;
    status.textContent = text;
    status.classList.remove('is-ok', 'is-err', 'is-visible');
    status.classList.add('is-visible', isError ? 'is-err' : 'is-ok');
    clearTimeout(status._hideTimer);
    status._hideTimer = setTimeout(() => {
      status.classList.remove('is-visible');
    }, 1800);
  }

  document.addEventListener('click', (event) => {
    const wrap = event.target.closest('.topic-access-wrap');
    if (wrap) {
      // Prevent Jazzmin/Django changelist row click from toggling row selection checkbox
      event.stopPropagation();
    }
  });

  document.addEventListener('change', async (event) => {
    const checkbox = event.target.closest('.topic-access-checkbox');
    if (!checkbox) return;

    const wrap = checkbox.closest('.topic-access-wrap');
    const url = checkbox.dataset.toggleUrl;
    const mode = checkbox.dataset.mode;
    const topicId = checkbox.dataset.topicId ? Number(checkbox.dataset.topicId) : null;
    const enabled = checkbox.checked;

    if (!wrap || !url) return;

    const allInputs = wrap.querySelectorAll('.topic-access-checkbox');
    allInputs.forEach((el) => {
      el.disabled = true;
    });

    try {
      const response = await fetch(url, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'X-CSRFToken': getCsrfToken(),
        },
        body: JSON.stringify({ mode, topic_id: topicId, enabled }),
      });

      const data = await response.json();
      if (!response.ok || !data.ok) {
        throw new Error(data.error || 'Ошибка сохранения');
      }

      const fullCheckbox = wrap.querySelector('.topic-access-checkbox[data-mode="full"]');
      const topicCheckboxes = wrap.querySelectorAll('.topic-access-checkbox[data-mode="topic"]');
      const allowedSet = new Set((data.allowed_topic_ids || []).map(Number));

      if (fullCheckbox) {
        fullCheckbox.checked = Boolean(data.has_full_access);
        fullCheckbox.disabled = false;
      }

      topicCheckboxes.forEach((cb) => {
        const tid = Number(cb.dataset.topicId);
        if (data.has_full_access) {
          cb.checked = true;
          cb.disabled = true;
        } else {
          cb.checked = allowedSet.has(tid);
          cb.disabled = false;
        }
      });

      showStatus(wrap, 'Сохранено ✓', false);
    } catch (_err) {
      checkbox.checked = !enabled;
      allInputs.forEach((el) => {
        const fullCb = wrap.querySelector('.topic-access-checkbox[data-mode="full"]');
        if (el.dataset.mode === 'topic' && fullCb && fullCb.checked) {
          el.disabled = true;
        } else {
          el.disabled = false;
        }
      });
      showStatus(wrap, 'Ошибка!', true);
    }
  });
})();

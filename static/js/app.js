/* Frontend interactivity: code copy, hints, Pyodide runs, and AJAX task checks */

(function () {
  function getCookie(name) {
    const match = document.cookie.match(new RegExp('(^| )' + name + '=([^;]+)'));
    return match ? decodeURIComponent(match[2]) : '';
  }

  function updateBar(fillId, textId, completed, total, percent, suffix) {
    const fill = document.getElementById(fillId);
    const text = document.getElementById(textId);
    if (fill) fill.style.width = `${percent}%`;
    if (text) {
      text.textContent = suffix ? `${completed} / ${total} ${suffix} (${percent}%)` : `${completed} / ${total} (${percent}%)`;
    }
  }

  function updateGlobalProgress(courseProgress) {
    if (!courseProgress) return;
    const fill = document.getElementById('global-course-progress-fill');
    const text = document.getElementById('global-course-progress-text');
    if (fill) fill.style.width = `${courseProgress.percent}%`;
    if (text) {
      const label = text.dataset.unitLabel || '';
      text.textContent = `${courseProgress.completed_topics} / ${courseProgress.total_topics} ${label} (${courseProgress.percent}%)`;
    }
  }

  function initHighlightAndCopy() {
    if (window.hljs) {
      window.hljs.highlightAll();
    }
    document.addEventListener('click', (event) => {
      const btn = event.target.closest('[data-copy-code]');
      if (!btn) return;
      const wrapper = btn.closest('.code-block-wrapper');
      const codeEl = wrapper ? wrapper.querySelector('pre code') : null;
      if (!codeEl) return;
      const text = codeEl.innerText;
      navigator.clipboard.writeText(text).then(() => {
        const original = btn.dataset.originalLabel || btn.textContent;
        btn.dataset.originalLabel = original;
        btn.textContent = window.APP_I18N?.copied || 'Copied!';
        setTimeout(() => {
          btn.textContent = original;
        }, 1600);
      });
    });
  }

  function initHintToggles() {
    document.addEventListener('click', (event) => {
      const btn = event.target.closest('[data-toggle-hint]');
      if (!btn) return;
      const card = btn.closest('.task-card');
      const hintBox = card ? card.querySelector('.hint-box') : null;
      if (!hintBox) return;
      const isVisible = hintBox.classList.toggle('is-visible');
      btn.textContent = isVisible
        ? (window.APP_I18N?.hideHint || 'Hide hint')
        : (window.APP_I18N?.showHint || 'Show hint');
    });
  }

  function appendInlineCodeText(container, text) {
    const parts = String(text || '').split(/(`[^`]+`)/g);
    parts.forEach((part) => {
      if (part.startsWith('`') && part.endsWith('`') && part.length >= 2) {
        const code = document.createElement('code');
        code.className = 'inline-code';
        code.textContent = part.slice(1, -1);
        container.appendChild(code);
      } else {
        const lines = part.split('\n');
        lines.forEach((line, idx) => {
          if (idx > 0) container.appendChild(document.createElement('br'));
          if (line) container.appendChild(document.createTextNode(line));
        });
      }
    });
  }

  function showConsole(card, result) {
    const box = card.querySelector('.console-box');
    if (!box) return;
    const parts = [];
    if (result.stdout) parts.push(result.stdout);
    if (result.stderr) parts.push(`stderr:\n${result.stderr}`);
    if (result.error && !result.passed) parts.push(result.error);
    box.textContent = parts.length
      ? parts.join('\n')
      : (window.APP_I18N?.pyodideNoOutput || 'Code executed (no console output)');
    box.classList.add('is-visible');
  }

  function showFeedback(card, isSuccess, message, explanation) {
    const fb = card.querySelector('.task-feedback');
    if (!fb) return;
    fb.classList.remove('is-success', 'is-error');
    fb.classList.add('is-visible', isSuccess ? 'is-success' : 'is-error');
    fb.innerHTML = '';
    const msgP = document.createElement('div');
    appendInlineCodeText(msgP, message);
    fb.appendChild(msgP);
    if (isSuccess && explanation) {
      const expDiv = document.createElement('div');
      expDiv.style.marginTop = '0.35rem';
      expDiv.style.fontWeight = '500';
      appendInlineCodeText(expDiv, explanation);
      fb.appendChild(expDiv);
    }
  }

  function initTaskRunAndSubmit() {
    document.addEventListener('click', async (event) => {
      const runBtn = event.target.closest('[data-run-code]');
      if (runBtn) {
        const card = runBtn.closest('.task-card');
        const textarea = card.querySelector('.code-editor-textarea');
        if (!textarea || !window.PyodideRunner) return;
        let testConfig = null;
        const cfgScript = card.querySelector('script[type="application/json"]');
        if (cfgScript) {
          try {
            testConfig = JSON.parse(cfgScript.textContent || '{}');
          } catch (_e) {
            testConfig = null;
          }
        }
        runBtn.disabled = true;
        const originalText = runBtn.textContent;
        runBtn.textContent = window.APP_I18N?.pyodideRunning || 'Running...';
        const res = await window.PyodideRunner.runOnly(textarea.value, testConfig);
        showConsole(card, res);
        runBtn.textContent = originalText;
        runBtn.disabled = false;
        return;
      }

      const submitBtn = event.target.closest('[data-submit-task]');
      if (!submitBtn) return;
      const card = submitBtn.closest('.task-card');
      const taskType = card.dataset.taskType;
      const submitUrl = card.dataset.submitUrl;
      if (!submitUrl) return;

      const payload = {};
      if (taskType === 'multiple_choice') {
        const checked = card.querySelector('input[type="radio"]:checked');
        payload.answer = checked ? checked.value : '';
      } else if (taskType === 'output_predict') {
        const input = card.querySelector('[data-task-input]');
        payload.answer = input ? input.value : '';
      } else if (taskType === 'fill_blank') {
        const multiInputs = card.querySelectorAll('[data-blank-input]');
        if (multiInputs.length > 0) {
          payload.blanks = Array.from(multiInputs).map((el) => el.value);
        } else {
          const single = card.querySelector('[data-task-input]');
          payload.answer = single ? single.value : '';
        }
      } else if (taskType === 'code') {
        const textarea = card.querySelector('.code-editor-textarea');
        const code = textarea ? textarea.value : '';
        payload.code = code;

        submitBtn.disabled = true;
        const origLabel = submitBtn.textContent;
        submitBtn.textContent = window.APP_I18N?.pyodideRunning || 'Running...';

        let testConfig = {};
        const cfgScript = card.querySelector('script[type="application/json"]');
        if (cfgScript) {
          try {
            testConfig = JSON.parse(cfgScript.textContent || '{}');
          } catch (_e) {
            testConfig = {};
          }
        }
        const pyRes = await window.PyodideRunner.runAndVerify(code, testConfig);
        showConsole(card, pyRes);
        payload.pyodide_passed = Boolean(pyRes.passed);
        payload.pyodide_error = pyRes.error || '';
        submitBtn.textContent = origLabel;
      }

      submitBtn.disabled = true;
      const originalLabel = submitBtn.textContent;
      submitBtn.textContent = window.APP_I18N?.checking || 'Checking...';

      try {
        const response = await fetch(submitUrl, {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            'X-CSRFToken': getCookie('csrftoken'),
          },
          body: JSON.stringify(payload),
        });
        const data = await response.json();

        if (!response.ok && !data.ok) {
          showFeedback(card, false, data.message || 'Error');
        } else {
          showFeedback(card, data.is_correct, data.message, data.explanation);
          if (data.is_correct) {
            card.classList.add('is-solved');
            const badge = card.querySelector('.task-solved-badge');
            if (badge) badge.style.display = 'inline-flex';
          }

          if (data.stage_progress) {
            updateBar(
              'stage-progress-fill',
              'stage-progress-text',
              data.stage_progress.completed,
              data.stage_progress.total,
              data.stage_progress.percent,
              window.APP_I18N?.tasksUnit || ''
            );
            const nextWrap = document.getElementById('stage-next-banner');
            if (nextWrap && data.stage_progress.is_completed) {
              nextWrap.style.display = 'flex';
            }
          }

          if (data.homework_progress) {
            updateBar(
              'homework-progress-fill',
              'homework-progress-text',
              data.homework_progress.completed,
              data.homework_progress.total,
              data.homework_progress.percent,
              window.APP_I18N?.tasksUnit || ''
            );
            const nextTopicBanner = document.getElementById('homework-complete-banner');
            if (nextTopicBanner && data.topic_progress && data.topic_progress.is_completed) {
              nextTopicBanner.style.display = 'flex';
            }
          }

          if (data.topic_progress) {
            updateBar(
              'topic-progress-fill',
              'topic-progress-text',
              data.topic_progress.completed_units,
              data.topic_progress.total_units,
              data.topic_progress.percent,
              ''
            );
          }

          if (data.course_progress) {
            updateGlobalProgress(data.course_progress);
          }

          if (data.stage_completed_now && window.CourseCelebration) {
            window.CourseCelebration.showStageCelebration({
              title: data.celebration_title,
              message: data.celebration_message,
              nextUrl: data.next_url,
              nextLabel: data.next_label,
            });
          } else if (data.topic_completed_now && window.CourseCelebration) {
            window.CourseCelebration.showTopicCelebration({
              title: data.celebration_title,
              message: data.celebration_message,
              nextUrl: data.next_url,
              nextLabel: data.next_label,
              notice: data.next_topic_notice,
            });
          }
        }
      } catch (_err) {
        showFeedback(card, false, 'Network error while checking answer.');
      } finally {
        submitBtn.textContent = originalLabel;
        submitBtn.disabled = false;
      }
    });
  }

  function syncHighlightTheme(isDark) {
    const link = document.getElementById('hljs-theme-link');
    if (!link) return;
    link.href = isDark
      ? 'https://cdnjs.cloudflare.com/ajax/libs/highlight.js/11.10.0/styles/atom-one-dark.min.css'
      : 'https://cdnjs.cloudflare.com/ajax/libs/highlight.js/11.10.0/styles/atom-one-light.min.css';
  }

  function initThemeToggle() {
    const isInitiallyDark = document.documentElement.dataset.theme === 'dark';
    syncHighlightTheme(isInitiallyDark);
    const btn = document.getElementById('theme-toggle-btn');
    if (!btn) return;
    btn.addEventListener('click', () => {
      const nextDark = document.documentElement.dataset.theme !== 'dark';
      if (nextDark) {
        document.documentElement.dataset.theme = 'dark';
      } else {
        delete document.documentElement.dataset.theme;
      }
      try {
        localStorage.setItem('pybasic_theme', nextDark ? 'dark' : 'light');
      } catch (_e) {}
      syncHighlightTheme(nextDark);
    });
  }

  function initLangDropdown() {
    const dropdown = document.querySelector('[data-lang-dropdown]');
    if (!dropdown) return;
    const trigger = dropdown.querySelector('[data-lang-trigger]');
    if (!trigger) return;

    function setOpen(open) {
      dropdown.classList.toggle('is-open', open);
      trigger.setAttribute('aria-expanded', open ? 'true' : 'false');
    }

    trigger.addEventListener('click', (event) => {
      event.stopPropagation();
      setOpen(!dropdown.classList.contains('is-open'));
    });

    document.addEventListener('click', (event) => {
      if (!dropdown.contains(event.target)) {
        setOpen(false);
      }
    });

    document.addEventListener('keydown', (event) => {
      if (event.key === 'Escape') {
        setOpen(false);
      }
    });
  }

  document.addEventListener('DOMContentLoaded', () => {
    initThemeToggle();
    initLangDropdown();
    initHighlightAndCopy();
    initHintToggles();
    initTaskRunAndSubmit();
  });
})();

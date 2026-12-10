/* Global Django Jazzmin notification banner & navbar counter for pending access requests */

(function () {
  function isLoginPage() {
    return window.location.pathname.indexOf('/admin/login') !== -1;
  }

  function isAccessRequestPage() {
    return window.location.pathname.indexOf('/admin/accounts/accessrequest/') !== -1;
  }

  function updateNavBadges(count) {
    const links = document.querySelectorAll('.main-header a[href], .main-sidebar a[href]');
    links.forEach((link) => {
      let pathname = '';
      try {
        pathname = new URL(link.getAttribute('href'), window.location.origin).pathname;
      } catch (_e) {
        return;
      }
      if (pathname !== '/admin/accounts/accessrequest/') {
        return;
      }
      let badge = link.querySelector('.ar-nav-badge');
      if (count > 0) {
        if (!badge) {
          badge = document.createElement('span');
          badge.className = 'ar-nav-badge';
          link.appendChild(badge);
        }
        badge.textContent = String(count);
      } else if (badge) {
        badge.remove();
      }
    });
  }

  function buildBanner(data) {
    const banner = document.createElement('div');
    banner.id = 'ar-admin-banner';
    banner.className = 'ar-admin-banner';
    banner.setAttribute('role', 'status');

    const left = document.createElement('div');
    left.className = 'ar-admin-banner-body';

    const title = document.createElement('div');
    title.className = 'ar-admin-banner-title';
    title.textContent = `Новые заявки на доступ к платформе: ${data.count}`;
    left.appendChild(title);

    const list = document.createElement('ul');
    list.className = 'ar-admin-banner-list';
    (data.requests || []).forEach((item) => {
      const li = document.createElement('li');
      const nameSpan = document.createElement('strong');
      nameSpan.textContent = item.name || 'Студент';
      li.appendChild(nameSpan);

      const phoneSpan = document.createElement('span');
      phoneSpan.textContent = item.phone ? ` (${item.phone})` : '';
      li.appendChild(phoneSpan);

      if (item.message) {
        const msgSpan = document.createElement('span');
        msgSpan.textContent = ` — «${item.message}»`;
        li.appendChild(msgSpan);
      }
      list.appendChild(li);
    });

    const shown = (data.requests || []).length;
    if (data.count > shown) {
      const more = document.createElement('li');
      more.textContent = `+ ещё ${data.count - shown}`;
      list.appendChild(more);
    }

    left.appendChild(list);

    const action = document.createElement('a');
    action.href = data.list_url || '/admin/accounts/accessrequest/';
    action.className = 'ar-admin-banner-btn';
    action.textContent = 'Открыть заявки (Принять / Отказать) →';

    banner.appendChild(left);
    banner.appendChild(action);
    return banner;
  }

  function updateBanner(data) {
    const existing = document.getElementById('ar-admin-banner');
    if (isAccessRequestPage() || !data || !data.count || data.count < 1) {
      if (existing) existing.remove();
      return;
    }

    const container =
      document.querySelector('.content .container-fluid') ||
      document.querySelector('.content');
    if (!container) return;

    const fresh = buildBanner(data);
    if (existing) {
      existing.replaceWith(fresh);
    } else {
      container.prepend(fresh);
    }
  }

  async function refreshAccessRequestNotifications() {
    if (isLoginPage()) return;
    try {
      const response = await fetch('/admin/accounts/accessrequest/pending-summary/', {
        credentials: 'same-origin',
      });
      if (!response.ok) return;
      const data = await response.json();
      if (!data || !data.ok) return;
      updateNavBadges(Number(data.count || 0));
      updateBanner(data);
    } catch (_err) {
      // Silent fail so admin navigation is never disrupted
    }
  }

  window.refreshAccessRequestNotifications = refreshAccessRequestNotifications;

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', refreshAccessRequestNotifications);
  } else {
    refreshAccessRequestNotifications();
  }
})();

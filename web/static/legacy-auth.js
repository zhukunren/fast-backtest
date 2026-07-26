(function () {
  const ADMIN_TOKEN_STORAGE_KEY = 'strategy-library:admin-token';

  function readStoredAdminToken() {
    try {
      return window.sessionStorage.getItem(ADMIN_TOKEN_STORAGE_KEY) || '';
    } catch (error) {
      return '';
    }
  }

  function storeAdminToken(value) {
    try {
      if (value) window.sessionStorage.setItem(ADMIN_TOKEN_STORAGE_KEY, value);
      else window.sessionStorage.removeItem(ADMIN_TOKEN_STORAGE_KEY);
    } catch (error) {
      // Session persistence is optional in restricted browser contexts.
    }
  }

  async function requestJson(url, init = {}) {
    try {
      const token = readStoredAdminToken();
      const response = await fetch(url, {
        ...init,
        headers: {
          Accept: 'application/json',
          ...(init.headers || {}),
          ...(token ? { 'X-Web-Admin-Token': token } : {}),
        },
      });
      let data = null;
      try {
        data = await response.json();
      } catch (error) {
        data = null;
      }
      return { ok: response.ok, status: response.status, data };
    } catch (error) {
      return { ok: false, status: 0, data: null };
    }
  }

  function renderTokenStatus() {
    const status = document.getElementById('legacy-admin-token-status');
    if (status) status.textContent = readStoredAdminToken() ? '令牌已配置' : '未设置令牌';
  }

  function initializeTokenControls() {
    const input = document.getElementById('legacy-admin-token');
    const applyButton = document.getElementById('legacy-admin-token-apply');
    if (!input || !applyButton) return;
    const applyToken = () => {
      storeAdminToken(String(input.value || '').trim());
      input.value = '';
      renderTokenStatus();
      window.location.reload();
    };
    applyButton.addEventListener('click', applyToken);
    input.addEventListener('keydown', event => {
      if (event.key === 'Enter') applyToken();
    });
    renderTokenStatus();
  }

  globalThis.legacySensitiveJson = requestJson;
  initializeTokenControls();
}());

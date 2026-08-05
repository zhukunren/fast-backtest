(function () {
  let activeSelection = null;
  let focusDataIndex = -1;
  let compareSelection = new Set();
  let compareNetChart = null;
  let compareExcessChart = null;
  let currentCompareData = null;
  let currentTradesData = null;
  let currentDailyHoldings = null;
  let currentDailyHoldingsStatusMessage = '';
  let holdingsCurrentView = 'stock';
  let holdingsDisplayMode = 'simple';
  let holdingsSearchValue = '';
  let holdingsSlotFilterValue = 'all';
  let holdingsDirectionFilterValue = 'all';
  let currentTradeColumns = [];
  let currentLedgerView = 'execution';
  let tradeFilterValue = 'all';
  let detailRangeValue = 'all';
  let compareRangeValue = 'all';
  let tradeHighlightTimer = null;
  let compareToken = 0;
  let backtestState = null;
  let backtestPollTimer = null;
  let backtestAuthStatus = 0;
  let trackedBacktestTaskId = '';
  let backtestTaskObserved = false;
  const handledBacktestResultKeys = new Set();
  const COMPARE_STORAGE_KEY = 'strategy-library-compare-selection';
  const BACKTEST_WINDOW_STORAGE_KEY = 'strategy-library-backtest-window';
  let backtestWindowByName = new Map();

  function listView() {
    return document.getElementById('list-view');
  }

  function detailView() {
    return document.getElementById('detail-view');
  }

  function compareView() {
    return document.getElementById('compare-view');
  }

  function openDetailPage(name) {
    window.location.assign(`/strategy/${encodeURIComponent(name)}`);
  }

  function normalizeNameList(names, limit = 4) {
    const result = [];
    const seen = new Set();
    for (const raw of Array.isArray(names) ? names : []) {
      const name = String(raw || '').trim();
      if (!name || seen.has(name)) continue;
      seen.add(name);
      result.push(name);
      if (result.length >= limit) break;
    }
    return result;
  }

  function isBacktestRunning() {
    return Boolean(backtestState?.running);
  }

  function backtestResultKey(result, index) {
    return [
      index,
      String(result?.name || result?.module || '').trim(),
      String(result?.status || '').trim().toLowerCase(),
      String(result?.duration_sec ?? ''),
      String(result?.error || '').trim(),
    ].join('|');
  }

  function beginBacktestResultTracking(progress) {
    trackedBacktestTaskId = String(progress?.task_id || '').trim();
    backtestTaskObserved = true;
    handledBacktestResultKeys.clear();
  }

  function collectNewBacktestResults(progress) {
    const taskId = String(progress?.task_id || '').trim();
    if (taskId && trackedBacktestTaskId && taskId !== trackedBacktestTaskId) {
      trackedBacktestTaskId = taskId;
      handledBacktestResultKeys.clear();
    } else if (taskId && !trackedBacktestTaskId) {
      trackedBacktestTaskId = taskId;
    }
    const results = Array.isArray(progress?.results) ? progress.results : [];
    const fresh = [];
    results.forEach((result, index) => {
      const key = backtestResultKey(result, index);
      if (handledBacktestResultKeys.has(key)) return;
      handledBacktestResultKeys.add(key);
      fresh.push({ result, key });
    });
    return fresh;
  }

  function currentBacktestName() {
    return String(backtestState?.current || '').trim();
  }

  function isStrategyRunning(name) {
    return isBacktestRunning() && currentBacktestName() === String(name || '').trim();
  }

  function backtestSummaryText() {
    if (backtestAuthStatus === 401) return '需要管理令牌';
    if (backtestAuthStatus === 403 || backtestAuthStatus === 503) return '敏感接口不可用';
    if (!isBacktestRunning()) return '回测空闲';
    const total = Number(backtestState?.total || 0);
    const completed = Number(backtestState?.completed || 0);
    const current = currentBacktestName();
    const elapsed = Number(backtestState?.elapsed_sec || 0);
    const parts = [`回测中 ${completed}/${total}`];
    if (current) parts.push(`当前 ${current}`);
    if (elapsed > 0) parts.push(`${elapsed.toFixed(1)}s`);
    return parts.join(' · ');
  }

  function renderBacktestToolbar() {
    const status = document.getElementById('backtest-toolbar-status');
    const selectedBtn = document.getElementById('backtest-selected-btn');
    const allBtn = document.getElementById('backtest-all-btn');
    if (status) {
      status.textContent = backtestSummaryText();
      status.classList.toggle('busy', isBacktestRunning());
    }
    if (selectedBtn) {
      selectedBtn.disabled = isBacktestRunning() || compareSelection.size < 1;
      selectedBtn.textContent = isBacktestRunning() ? '回测进行中' : '回测已选';
    }
    if (allBtn) {
      allBtn.disabled = isBacktestRunning() || strategies.length < 1;
      allBtn.textContent = isBacktestRunning() ? '回测进行中' : '回测全部';
    }
  }

  function hasFiniteNumber(value) {
    return Number.isFinite(Number(value));
  }

  function formatChartTooltipValue(value) {
    return hasFiniteNumber(value) ? Number(value).toFixed(4) : '-';
  }

  function resolveDetailChartNote(entry, hasBenchmark, hasExcess, benchmarkLabel) {
    if (hasBenchmark && hasExcess) {
      return `蓝线策略净值，灰线${benchmarkLabel}，绿线超额曲线`;
    }
    if (hasBenchmark) {
      return `蓝线策略净值，灰线${benchmarkLabel}`;
    }
    return hasFiniteNumber(entry?.cum_return) ? `累计收益 ${pct(entry.cum_return)}` : '已加载净值数据';
  }

  async function postJson(url, payload) {
    return globalThis.legacySensitiveJson(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload ?? {}),
    });
  }

  function normalizeDateInputValue(value) {
    const text = String(value || '').trim();
    if (!text) return '';
    if (/^\d{8}$/.test(text)) {
      return `${text.slice(0, 4)}-${text.slice(4, 6)}-${text.slice(6, 8)}`;
    }
    if (/^\d{4}-\d{2}-\d{2}$/.test(text)) return text;
    return '';
  }

  function toCompactDate(value) {
    const text = normalizeDateInputValue(value);
    return text ? text.replace(/-/g, '') : '';
  }

  function saveCompareSelection() {
    try {
      sessionStorage.setItem(COMPARE_STORAGE_KEY, JSON.stringify(Array.from(compareSelection)));
    } catch (error) {
      // Ignore storage failures and keep working with in-memory state.
    }
  }

  function restoreCompareSelection() {
    try {
      const raw = sessionStorage.getItem(COMPARE_STORAGE_KEY);
      if (!raw) return;
      compareSelection = new Set(normalizeNameList(JSON.parse(raw)));
    } catch (error) {
      compareSelection = new Set();
    }
  }

  function saveBacktestWindows() {
    try {
      sessionStorage.setItem(
        BACKTEST_WINDOW_STORAGE_KEY,
        JSON.stringify(Object.fromEntries(backtestWindowByName.entries())),
      );
    } catch (error) {
      // Ignore storage failures and keep working with in-memory state.
    }
  }

  function restoreBacktestWindows() {
    try {
      const raw = sessionStorage.getItem(BACKTEST_WINDOW_STORAGE_KEY);
      if (!raw) return;
      const parsed = JSON.parse(raw);
      if (!parsed || typeof parsed !== 'object') return;
      backtestWindowByName = new Map(
        Object.entries(parsed).map(([name, payload]) => [
          name,
          {
            start_time: normalizeDateInputValue(payload?.start_time),
            end_time: normalizeDateInputValue(payload?.end_time),
          },
        ]),
      );
    } catch (error) {
      backtestWindowByName = new Map();
    }
  }

  function syncCompareSelectionWithCatalog() {
    const allowed = new Set((Array.isArray(strategies) ? strategies : []).map(item => item.name));
    compareSelection = new Set(normalizeNameList(Array.from(compareSelection).filter(name => allowed.has(name))));
    saveCompareSelection();
  }

  function syncBacktestWindowsWithCatalog() {
    const next = new Map();
    for (const item of Array.isArray(strategies) ? strategies : []) {
      const existing = backtestWindowByName.get(item.name) || {};
      next.set(item.name, {
        start_time: normalizeDateInputValue(existing.start_time || item.start_time),
        end_time: normalizeDateInputValue(existing.end_time || item.end_time),
      });
    }
    backtestWindowByName = next;
    saveBacktestWindows();
  }

  function strategyBacktestWindow(name) {
    return backtestWindowByName.get(name) || { start_time: '', end_time: '' };
  }

  function backtestWindowLabel(window) {
    const start = normalizeDateInputValue(window?.start_time);
    const end = normalizeDateInputValue(window?.end_time);
    if (start && end) return `${start} ~ ${end}`;
    if (start) return `${start} ~ 默认截止`;
    if (end) return `默认起始 ~ ${end}`;
    return '使用策略默认区间';
  }

  function compareSelectionItems() {
    const byName = new Map((Array.isArray(strategies) ? strategies : []).map(item => [item.name, item]));
    return normalizeNameList(Array.from(compareSelection)).map(name => byName.get(name)).filter(Boolean);
  }

  function renderCompareToolbar() {
    const chipList = document.getElementById('compare-chip-list');
    const status = document.getElementById('compare-toolbar-status');
    const openBtn = document.getElementById('compare-open-btn');
    if (!chipList || !status || !openBtn) return;

    const items = compareSelectionItems();
    status.textContent = `已选 ${items.length} / 4`;
    chipList.innerHTML = items.length
      ? items.map(item => `
          <span class="compare-chip">
            <span>${esc(item.title || prettyName(item.name))}</span>
            <button type="button" aria-label="移除 ${esc(item.title || item.name)}" onclick="removeCompareSelection(event, '${item.name}')">×</button>
          </span>
        `).join('')
      : '<span class="compare-toolbar-note">当前还没有加入对比的策略。</span>';
    openBtn.disabled = items.length < 2 || items.length > 4;
    renderBacktestToolbar();
  }

  function buildCard(item) {
    const positive = (item.cum_return ?? 0) >= 0;
    const title = item.title || prettyName(item.name);
    const statusCls = statusClass(item.status);
    const isSelected = compareSelection.has(item.name);
    const running = isStrategyRunning(item.name);
    const runDisabled = isBacktestRunning();
    const backtestWindow = strategyBacktestWindow(item.name);
    const backtestWindowText = backtestWindowLabel(backtestWindow);

    return `
      <article
        class="card ${isSelected ? 'compare-selected' : ''}"
        tabindex="0"
        role="button"
        aria-label="查看 ${esc(title)}"
        onclick="openDetail('${esc(item.name)}')"
        onkeydown="handleCardKey(event, '${esc(item.name)}')"
      >
        <div class="card-top">
          <div class="card-head-main">
            <h2 class="card-title">${esc(title)}</h2>
          </div>
          <span class="status-pill ${statusCls}">${esc(item.status_label || '待回测')}</span>
        </div>
        <div class="spark-wrap">${buildSparklineSvg(item.sparkline, positive)}</div>
        <div class="metric-grid metric-grid-compact">
          <div class="metric-card metric-card-highlight">
            <span class="metric-label">累计收益</span>
            <span class="metric-value metric-value-large ${valueClass(item.cum_return)}">${item.cum_return != null ? esc(pct(item.cum_return)) : '-'}</span>
          </div>
          <div class="metric-card">
            <span class="metric-label">最大回撤</span>
            <span class="metric-value">${esc(drawdownPct(item.max_drawdown))}</span>
          </div>
          <div class="metric-card">
            <span class="metric-label">胜率</span>
            <span class="metric-value">${item.win_rate != null ? esc(pct(item.win_rate)) : '-'}</span>
          </div>
        </div>
        <div class="backtest-panel">
          <div class="backtest-panel-head">
            <span class="metric-label">回测区间</span>
            <span class="backtest-window-note">${esc(backtestWindowText)}</span>
          </div>
          <div class="backtest-date-group">
            <label class="backtest-date-field">
              <span class="metric-label">起始</span>
              <input
                class="backtest-date-input"
                type="date"
                value="${esc(backtestWindow.start_time)}"
                ${runDisabled ? 'disabled' : ''}
                onchange="updateBacktestDate(event, '${item.name}', 'start_time')"
                onclick="event.stopPropagation()"
              >
            </label>
            <label class="backtest-date-field">
              <span class="metric-label">截止</span>
              <input
                class="backtest-date-input"
                type="date"
                value="${esc(backtestWindow.end_time)}"
                ${runDisabled ? 'disabled' : ''}
                onchange="updateBacktestDate(event, '${item.name}', 'end_time')"
                onclick="event.stopPropagation()"
              >
            </label>
          </div>
        </div>
        <div class="card-actions">
          <button
            class="ghost-btn card-primary-btn"
            type="button"
            ${runDisabled ? 'disabled' : ''}
            onclick="runSingleStrategy(event, '${item.name}')"
          >${running ? '回测中...' : (item.status === 'idle' ? '开始回测' : '重新回测')}</button>
          <button
            class="compare-toggle card-secondary-btn ${isSelected ? 'active' : ''}"
            type="button"
            ${runDisabled ? 'disabled' : ''}
            aria-pressed="${isSelected ? 'true' : 'false'}"
            onclick="toggleCompareSelection(event, '${item.name}')"
          >${isSelected ? '已加入对比' : '加入对比'}</button>
        </div>
        <div class="card-foot">
          <span>${item.status === 'idle' ? '尚未回测' : `更新于 ${esc(fmtTs(item.timestamp))}`}</span>
          <span class="card-foot-cta">查看详情 →</span>
        </div>
      </article>`;
  }

  function renderCards() {
    const grid = document.getElementById('card-grid');
    const count = document.getElementById('page-count');
    if (!grid || !count) return;

    count.textContent = `${strategies.length} 个策略`;
    if (!strategies.length) {
      grid.innerHTML = '<div class="empty">当前策略库为空。</div>';
      renderBacktestToolbar();
      return;
    }
    grid.innerHTML = strategies.map(buildCard).join('');
    renderBacktestToolbar();
  }

  function handleCardKey(event, name) {
    if (event.key !== 'Enter' && event.key !== ' ') return;
    event.preventDefault();
    openDetailPage(name);
  }

  function toggleCompareSelection(event, name) {
    event.preventDefault();
    event.stopPropagation();
    if (compareSelection.has(name)) {
      compareSelection.delete(name);
    } else {
      if (compareSelection.size >= 4) {
        window.alert('最多同时对比 4 个策略。');
        return;
      }
      compareSelection.add(name);
    }
    saveCompareSelection();
    renderCards();
  }

  function removeCompareSelection(event, name) {
    event.preventDefault();
    event.stopPropagation();
    if (!compareSelection.has(name)) return;
    compareSelection.delete(name);
    saveCompareSelection();
    renderCards();
  }

  function clearCompareSelection() {
    compareSelection = new Set();
    saveCompareSelection();
    renderCards();
  }

  function openComparePage() {
    const names = normalizeNameList(Array.from(compareSelection));
    if (names.length < 2) return;
    window.location.assign(`/compare?names=${encodeURIComponent(names.join(','))}`);
  }

  async function refreshCatalog({ render = true } = {}) {
    const payload = await api('/api/library');
    strategies = Array.isArray(payload?.items) ? payload.items : [];
    syncCompareSelectionWithCatalog();
    syncBacktestWindowsWithCatalog();
    if (render) renderCards();
    return strategies;
  }

  function stopBacktestPolling() {
    if (!backtestPollTimer) return;
    window.clearInterval(backtestPollTimer);
    backtestPollTimer = null;
  }

  function ensureBacktestPolling() {
    if (backtestPollTimer) return;
    backtestPollTimer = window.setInterval(() => {
      void refreshBacktestStatus();
    }, 2000);
  }

  async function refreshBacktestStatus() {
    const response = await globalThis.legacySensitiveJson('/api/backtest/status');
    if (!response.ok || !response.data) {
      backtestAuthStatus = response.status;
      renderBacktestToolbar();
      return backtestState;
    }
    backtestAuthStatus = 0;
    const payload = response.data;

    const wasRunning = isBacktestRunning();
    const taskWasObserved = backtestTaskObserved;
    if (payload.running && !backtestTaskObserved) beginBacktestResultTracking(payload);
    const shouldTrackResults = Boolean(payload.running || wasRunning || backtestTaskObserved);
    const freshResults = shouldTrackResults ? collectNewBacktestResults(payload) : [];
    backtestState = payload;

    if (isBacktestRunning()) {
      ensureBacktestPolling();
    } else {
      stopBacktestPolling();
    }

    const onListRoute = !getDetailRouteName() && getCompareRouteNames().length === 0;
    if (onListRoute) {
      renderCards();
    } else {
      renderBacktestToolbar();
    }

    let refreshedForResult = false;
    if (freshResults.length) {
      if (onListRoute) {
        await refreshCatalog({ render: true });
        refreshedForResult = true;
      } else {
        const currentName = getDetailRouteName();
        if (currentName && freshResults.some(({ result }) => String(result?.name || '').trim() === currentName)) {
          await renderDetailPage(currentName);
          refreshedForResult = true;
        }
      }
    }

    if ((wasRunning || taskWasObserved) && !isBacktestRunning()) {
      backtestTaskObserved = false;
      if (!refreshedForResult) await refreshCatalog({ render: onListRoute });
    }

    return backtestState;
  }

  async function startBacktest(names) {
    const normalized = normalizeNameList(names, Number.MAX_SAFE_INTEGER);
    if (!normalized.length) {
      window.alert('没有可回测的策略。');
      return;
    }
    if (isBacktestRunning()) {
      window.alert('已有回测任务在运行，请稍候。');
      return;
    }

    let date_overrides = {};
    try {
      date_overrides = collectDateOverrides(normalized);
    } catch (error) {
      window.alert(error instanceof Error ? error.message : '回测日期区间无效。');
      return;
    }

    const response = await postJson('/api/backtest/run', {
      names: normalized,
      date_overrides,
    });
    if (response.ok) {
      backtestAuthStatus = 0;
      backtestState = response.data?.progress || { running: true, total: normalized.length, completed: 0, current: '' };
      beginBacktestResultTracking(backtestState);
      renderCards();
      ensureBacktestPolling();
      await refreshBacktestStatus();
      return;
    }

    if (response.status === 401) {
      backtestAuthStatus = 401;
      renderBacktestToolbar();
      window.alert('启动回测失败：需要管理令牌。');
      return;
    }

    if (response.status === 409 && response.data?.progress) {
      backtestState = response.data.progress;
      beginBacktestResultTracking(backtestState);
      renderCards();
      ensureBacktestPolling();
      window.alert('已有回测任务在运行，请稍候。');
      return;
    }

    const message = response.data?.error ? `启动回测失败：${response.data.error}` : '启动回测失败，请稍后重试。';
    window.alert(message);
  }

  function runSelectedStrategies() {
    const names = normalizeNameList(Array.from(compareSelection), Number.MAX_SAFE_INTEGER);
    if (!names.length) {
      window.alert('请先从列表中选择至少 1 个策略。');
      return;
    }
    void startBacktest(names);
  }

  function runAllStrategies() {
    if (!strategies.length) {
      window.alert('当前策略库为空。');
      return;
    }
    void startBacktest(strategies.map(item => item.name));
  }

  function runSingleStrategy(event, name) {
    event.preventDefault();
    event.stopPropagation();
    void startBacktest([name]);
  }

  function updateBacktestDate(event, name, field) {
    event.preventDefault();
    event.stopPropagation();
    const nextValue = normalizeDateInputValue(event.target?.value);
    const current = strategyBacktestWindow(name);
    backtestWindowByName.set(name, {
      start_time: field === 'start_time' ? nextValue : normalizeDateInputValue(current.start_time),
      end_time: field === 'end_time' ? nextValue : normalizeDateInputValue(current.end_time),
    });
    saveBacktestWindows();
    renderCards();
  }

  function collectDateOverrides(names) {
    const overrides = {};
    for (const name of normalizeNameList(names, Number.MAX_SAFE_INTEGER)) {
      const window = strategyBacktestWindow(name);
      const start_time = toCompactDate(window.start_time);
      const end_time = toCompactDate(window.end_time);
      if (start_time && end_time && start_time > end_time) {
        throw new Error(`${name} 的起始时间不能晚于截止时间`);
      }
      if (!start_time && !end_time) continue;
      overrides[name] = {};
      if (start_time) overrides[name].start_time = start_time;
      if (end_time) overrides[name].end_time = end_time;
    }
    return overrides;
  }

  renderCards = function renderCardsWithCompare() {
    const grid = document.getElementById('card-grid');
    const count = document.getElementById('page-count');
    if (!grid || !count) return;

    count.textContent = `${strategies.length} 个策略`;
    if (!strategies.length) {
      grid.innerHTML = '<div class="empty">当前策略库为空。</div>';
      renderCompareToolbar();
      return;
    }
    grid.innerHTML = strategies.map(buildCard).join('');
    renderCompareToolbar();
  };

  function normalizeKey(value) {
    return String(value || '').trim().toLowerCase().replace(/[\s_-]+/g, '');
  }

  function normalizeLedgerView(value) {
    return String(value || '').trim().toLowerCase() === 'orders' ? 'orders' : 'execution';
  }

  function normalizeTradeFilterValue(value, view = currentLedgerView) {
    const text = String(value || '').trim().toLowerCase();
    const normalizedView = normalizeLedgerView(view);
    const valid = normalizedView === 'orders'
      ? ['all', 'filled', 'rejected', 'skipped', 'cancelled']
      : ['all', 'buy', 'sell', 'risk'];
    return valid.includes(text) ? text : 'all';
  }

  function hasOrderRecords(tradesData) {
    return Array.isArray(tradesData?.order_records) && tradesData.order_records.length > 0;
  }

  function renderLedgerViewButtons(tradesData) {
    const wrap = document.getElementById('ledger-view-controls');
    if (!wrap) return;
    if (!hasOrderRecords(tradesData)) {
      currentLedgerView = 'execution';
      wrap.innerHTML = '';
      return;
    }
    const view = normalizeLedgerView(currentLedgerView);
    wrap.innerHTML = `
      <button class="range-chip ${view === 'execution' ? 'active' : ''}" type="button" data-ledger-view="execution" onclick="setLedgerView('execution')">成交记录</button>
      <button class="range-chip ${view === 'orders' ? 'active' : ''}" type="button" data-ledger-view="orders" onclick="setLedgerView('orders')">订单流水</button>`;
  }

  function renderTradeFilterButtons(view) {
    const wrap = document.getElementById('trade-filter-controls');
    if (!wrap) return;
    const normalizedView = normalizeLedgerView(view);
    const buttons = normalizedView === 'orders'
      ? [
          ['all', '全部'],
          ['filled', '已成交'],
          ['rejected', '已拒绝'],
          ['skipped', '已跳过'],
          ['cancelled', '已取消'],
        ]
      : [
          ['all', '全部'],
          ['buy', '买入'],
          ['sell', '卖出'],
          ['risk', '风控'],
        ];
    const target = normalizeTradeFilterValue(tradeFilterValue, normalizedView);
    wrap.innerHTML = buttons.map(([value, label]) => `
      <button class="range-chip ${target === value ? 'active' : ''}" type="button" data-trade-filter="${value}" onclick="setTradeFilter('${value}')">${label}</button>
    `).join('');
  }

  function isRiskTradeRecord(row) {
    const source = String(row?.来源 || row?.source || '').trim();
    return source === '风控' || source.toLowerCase() === 'risk';
  }

  function isBuyTradeRecord(row) {
    const direction = String(row?.方向 || row?.side || '').trim();
    return direction === '买入' || direction.toLowerCase() === 'buy';
  }

  function isSellTradeRecord(row) {
    const direction = String(row?.方向 || row?.side || '').trim();
    return direction === '卖出' || direction.toLowerCase() === 'sell';
  }

  function orderStatusRaw(row) {
    const raw = String(row?._status_raw || row?.status || row?.状态 || '').trim().toLowerCase();
    if (raw === 'canceled') return 'cancelled';
    if (raw === '已成交') return 'filled';
    if (raw === '已拒绝') return 'rejected';
    if (raw === '已跳过') return 'skipped';
    if (raw === '已取消') return 'cancelled';
    return raw;
  }

  function tradeRecordMatchesFilter(row, value, view = currentLedgerView) {
    const normalizedView = normalizeLedgerView(view);
    const filter = normalizeTradeFilterValue(value, normalizedView);
    if (normalizedView === 'orders') {
      if (filter === 'all') return true;
      return orderStatusRaw(row) === filter;
    }
    if (filter === 'buy') return isBuyTradeRecord(row) && !isRiskTradeRecord(row);
    if (filter === 'sell') return isSellTradeRecord(row) && !isRiskTradeRecord(row);
    if (filter === 'risk') return isRiskTradeRecord(row);
    return true;
  }

  function setTradeFilter(value) {
    tradeFilterValue = normalizeTradeFilterValue(value, currentLedgerView);
    renderTradeFilterButtons(currentLedgerView);
    renderTrades(currentTradesData);
  }

  function setLedgerView(value) {
    currentLedgerView = normalizeLedgerView(value);
    tradeFilterValue = normalizeTradeFilterValue('all', currentLedgerView);
    renderLedgerViewButtons(currentTradesData);
    renderTradeFilterButtons(currentLedgerView);
    renderTrades(currentTradesData);
  }

  function findColumn(columns, matchers) {
    for (const column of columns) {
      const normalized = normalizeKey(column);
      if (matchers.some(matcher => matcher(normalized, String(column)))) {
        return column;
      }
    }
    return null;
  }

  function resolveTradeColumns(records, columns) {
    const tradeColumns = Array.isArray(columns) && columns.length
      ? columns
      : (records[0] ? Object.keys(records[0]) : []);
    return {
      code: findColumn(tradeColumns, [
        key => ['stockcode', 'securitycode', 'code', 'tscode', 'symbol', 'ticker'].includes(key),
        (_, raw) => raw.includes('股票代码') || raw.includes('证券代码'),
      ]),
      name: findColumn(tradeColumns, [
        key => ['stockname', 'securityname', 'name'].includes(key),
        (_, raw) => raw.includes('股票名称') || raw === '名称',
      ]),
      buyDate: findColumn(tradeColumns, [
        key => key === 'buydate' || key === 'entrydate' || key === 'buyday' || key === 'entryday' || key.includes('buy'),
        (_, raw) => raw.includes('买入') || raw.includes('入场'),
      ]),
      sellDate: findColumn(tradeColumns, [
        key => key === 'selldate' || key === 'exitdate' || key === 'sellday' || key === 'exitday' || key.includes('sell') || key.includes('exit'),
        (_, raw) => raw.includes('卖出') || raw.includes('出场'),
      ]),
    };
  }

  function dateText(value) {
    const text = String(value || '').trim();
    return /^\d{8}$/.test(text)
      ? `${text.slice(0, 4)}-${text.slice(4, 6)}-${text.slice(6, 8)}`
      : text;
  }

  function signalDateKey(value) {
    const text = String(value || '').trim();
    if (!text || text === '-' || text.toLowerCase() === 'nan' || text.toLowerCase() === 'none') {
      return '';
    }
    const digits = text.replace(/\D/g, '');
    if (digits.length >= 8) {
      return digits.slice(0, 8);
    }
    return text;
  }

  function collectLatestSignal(records, dateColumn, codeColumn, nameColumn) {
    let latestKey = '';
    for (const row of records) {
      const dateKey = signalDateKey(row?.[dateColumn]);
      if (dateKey && dateKey > latestKey) latestKey = dateKey;
    }
    if (!latestKey) {
      return { date: '', items: [] };
    }

    const itemsByCode = new Map();
    for (const row of records) {
      if (signalDateKey(row?.[dateColumn]) !== latestKey) continue;
      const code = String(row?.[codeColumn] || '').trim();
      if (!code) continue;
      const name = nameColumn ? String(row?.[nameColumn] || '').trim() : '';
      itemsByCode.set(code, { code, name });
    }

    return {
      date: dateText(latestKey),
      items: Array.from(itemsByCode.values()).sort((a, b) => a.code.localeCompare(b.code, 'zh-CN')),
    };
  }

  function buildSignalCard(label, kind, signal) {
    const emptyText = kind === 'buy' ? '暂无最近买入信号。' : '暂无最近卖出信号。';
    return `
      <article class="signal-card ${kind}">
        <div class="signal-card-head">
          <div>
            <div class="signal-card-label">${esc(label)}</div>
            <div class="signal-card-date">${esc(signal.date ? `最新日期：${signal.date}` : '暂无信号记录')}</div>
          </div>
          <span class="card-pill">${signal.items.length} 只</span>
        </div>
        <div class="signal-card-note">按最近一次 ${esc(label)} 日期聚合同一批股票。</div>
        ${signal.items.length ? `
          <div class="signal-pills">
            ${signal.items.map(item => `
              <span class="signal-pill">${esc(item.name ? `${item.code} ${item.name}` : item.code)}</span>
            `).join('')}
          </div>
        ` : `<div class="signal-empty">${emptyText}</div>`}
      </article>`;
  }

  function renderLatestSignals(tradesData) {
    const wrap = document.getElementById('latest-signals-wrap');
    if (!wrap) return;

    const records = Array.isArray(tradesData?.records) ? tradesData.records : [];
    if (!records.length) {
      wrap.innerHTML = [
        buildSignalCard('最近买入信号', 'buy', { date: '', items: [] }),
        buildSignalCard('最近卖出信号', 'sell', { date: '', items: [] }),
      ].join('');
      return;
    }

    const { code, name, buyDate, sellDate } = resolveTradeColumns(records, tradesData?.columns);
    if (!code) {
      wrap.innerHTML = '<div class="empty detail-empty">交易记录缺少股票代码列，无法汇总最近信号。</div>';
      return;
    }

    const latestBuy = buyDate ? collectLatestSignal(records, buyDate, code, name) : { date: '', items: [] };
    const latestSell = sellDate ? collectLatestSignal(records, sellDate, code, name) : { date: '', items: [] };
    wrap.innerHTML = [
      buildSignalCard('最近买入信号', 'buy', latestBuy),
      buildSignalCard('最近卖出信号', 'sell', latestSell),
    ].join('');
  }

  function buildDetailPageShell(entry) {
    const title = entry.title || prettyName(entry.name);
    const statusCls = statusClass(entry.status);
    return `
      <div class="detail-page-shell">
        <div class="detail-page-nav">
          <a class="ghost-btn detail-back" href="/">返回策略卡片</a>
        </div>
        <header class="detail-page-head">
          <div class="detail-page-main">
            <p class="modal-status"><span class="status-pill ${statusCls}">${esc(entry.status_label || '策略')}</span></p>
            <h1 class="detail-page-title">${esc(title)}</h1>
            <p class="modal-sub">最近更新：${esc(fmtTs(entry.timestamp))}</p>
          </div>
          <div class="detail-page-side">
            <div class="page-hints">
              <span class="hint-pill">十字光标跟踪</span>
              <span class="hint-pill">矩形框选区间</span>
            </div>
          </div>
        </header>
        <div class="detail-metrics" id="detail-metrics"></div>
        <section class="panel">
          <div class="panel-head">
            <div>
              <h3>最近信号</h3>
              <div class="panel-note">显示最近一次买入信号和卖出信号对应的股票列表。</div>
            </div>
          </div>
          <div class="signal-grid" id="latest-signals-wrap"><div class="loading"></div></div>
        </section>
        <section class="panel">
          <div class="panel-head">
            <div>
              <h3>净值走势图</h3>
              <div class="panel-note">鼠标移动时显示十字光标；按住左键可矩形框选时间和净值范围，并查看区间收益与回撤。</div>
            </div>
            <div class="panel-actions">
              <span class="panel-note" id="chart-note">正在加载...</span>
              <div class="range-chip-group" id="detail-range-controls">
                <button class="range-chip" type="button" data-range-value="20" onclick="setDetailRange(20)">近20日</button>
                <button class="range-chip" type="button" data-range-value="60" onclick="setDetailRange(60)">近60日</button>
                <button class="range-chip" type="button" data-range-value="all" onclick="setDetailRange('all')">全区间</button>
              </div>
              <button class="ghost-btn" onclick="clearSelection()">取消框选</button>
            </div>
          </div>
          <div class="chart-wrap" id="chart-wrap">
            <div class="chart" id="chart-nv"><div class="loading"></div></div>
            <div class="crosshair-line x" id="crosshair-line-x"></div>
            <div class="crosshair-line y" id="crosshair-line-y"></div>
            <div class="selection-band" id="selection-band"></div>
            <div class="selection-box" id="selection-box"></div>
          </div>
        </section>
        <section class="panel">
          <div class="panel-head">
            <div>
              <h3>每日持仓回看</h3>
              <span class="panel-note" id="holdings-note">普通模式默认聚焦总资产、今日盈亏、当前持仓与当日成交；切换专业模式可查看完整账单、历史表与导出。</span>
            </div>
            <div class="panel-actions">
              <div class="range-chip-group" id="holdings-mode-controls"></div>
              <span class="panel-note" id="holdings-date">--</span>
              <select class="holdings-filter-select" id="holdings-date-select" onchange="setHoldingsFocusDate(this.value)"></select>
              <button class="ghost-btn" type="button" onclick="shiftHoldingsFocus(-1)">上一日</button>
              <button class="ghost-btn" type="button" onclick="shiftHoldingsFocus(1)">下一日</button>
              <div class="panel-actions" id="holdings-export-actions">
                <button class="ghost-btn" type="button" id="holdings-export-csv-btn" onclick="exportFocusedHoldings('csv')">导出CSV</button>
                <button class="ghost-btn" type="button" id="holdings-export-xls-btn" onclick="exportFocusedHoldings('xls')">导出Excel</button>
              </div>
            </div>
          </div>
          <div class="holdings-subhead">
            <h4>账户摘要</h4>
            <span class="panel-note" id="holdings-summary-note">正在加载...</span>
          </div>
          <div class="holdings-summary-grid" id="holdings-summary-grid"><div class="loading"></div></div>
          <div class="holdings-subhead">
            <div>
              <h4>当日持仓</h4>
              <span class="panel-note" id="holdings-current-note">正在加载...</span>
            </div>
            <div class="range-chip-group" id="holdings-current-view-controls"></div>
          </div>
          <div class="table-wrap" id="holdings-wrap"><div class="loading"></div></div>
          <div id="holdings-trade-section">
            <div class="holdings-subhead">
              <div>
                <h4>当日交易记录</h4>
                <span class="panel-note" id="holdings-trade-summary-note">正在加载...</span>
              </div>
            </div>
            <div class="holdings-summary-grid" id="holdings-trade-summary-grid"><div class="loading"></div></div>
            <div class="table-wrap holdings-trade-summary-wrap" id="holdings-trade-summary-wrap"><div class="loading"></div></div>
          </div>
          <div id="holdings-history-section">
            <div class="holdings-history-toolbar">
              <div>
                <h4>按日持仓历史表</h4>
                <span class="panel-note" id="holdings-history-note">支持按日期、槽位、方向、股票代码或名称搜索。</span>
              </div>
              <div class="holdings-history-controls">
                <input
                  class="holdings-search-input"
                  id="holdings-search-input"
                  type="search"
                  placeholder="搜索日期 / 槽位 / 股票代码 / 名称"
                  oninput="updateHoldingsSearch(this.value)"
                >
                <select class="holdings-filter-select" id="holdings-slot-filter" onchange="setHoldingsSlotFilter(this.value)"></select>
                <select class="holdings-filter-select" id="holdings-direction-filter" onchange="setHoldingsDirectionFilter(this.value)"></select>
                <button class="ghost-btn" type="button" onclick="clearHoldingsFilters()">清空筛选</button>
              </div>
            </div>
            <div class="table-wrap holdings-history-wrap" id="holdings-history-wrap"><div class="loading"></div></div>
          </div>
        </section>
        <section class="panel">
          <div class="panel-head">
            <div>
              <h3>账单记录</h3>
              <span class="panel-note" id="trades-note">正在加载...</span>
            </div>
            <div class="panel-actions">
              <div class="range-chip-group" id="ledger-view-controls"></div>
              <div class="range-chip-group" id="trade-filter-controls"></div>
            </div>
          </div>
          <div class="table-wrap" id="trades-wrap"><div class="loading"></div></div>
        </section>
      </div>`;
  }

  function buildCompareSummaryCard(entry) {
    const title = entry.title || prettyName(entry.name);
    return `
      <article class="compare-summary-card">
        <h3 class="compare-summary-title">${esc(title)}</h3>
        <div class="compare-summary-metrics">
          <div>
            <span class="metric-label">累计收益</span>
            <span class="compare-summary-value ${valueClass(entry.cum_return)}">${entry.cum_return != null ? esc(pct(entry.cum_return)) : '-'}</span>
          </div>
          <div>
            <span class="metric-label">最大回撤</span>
            <span class="compare-summary-value">${esc(drawdownPct(entry.max_drawdown))}</span>
          </div>
          <div>
            <span class="metric-label">交易笔数</span>
            <span class="compare-summary-value">${entry.trade_count != null ? esc(String(entry.trade_count)) : '-'}</span>
          </div>
          <div>
            <span class="metric-label">胜率</span>
            <span class="compare-summary-value">${entry.win_rate != null ? esc(pct(entry.win_rate)) : '-'}</span>
          </div>
        </div>
      </article>`;
  }

  function buildComparePageShell(entries) {
    return `
      <div class="compare-page-shell">
        <div class="detail-page-nav">
          <a class="ghost-btn detail-back" href="/">返回策略卡片</a>
        </div>
        <header class="detail-page-head compare-page-head">
          <div class="detail-page-main">
            <p class="modal-status"><span class="status-pill">多策略对比</span></p>
            <h1 class="detail-page-title">净值与超额对比</h1>
            <p class="modal-sub">同时查看 ${entries.length} 个策略的净值、超额和核心绩效指标。</p>
          </div>
          <div class="detail-page-side compare-head-side">
            <div class="compare-chip-list">
              ${entries.map(item => `<span class="compare-chip">${esc(item.title || prettyName(item.name))}</span>`).join('')}
            </div>
          </div>
        </header>
        <section class="panel">
          <div class="panel-head">
            <div>
              <h3>策略概览</h3>
              <div class="panel-note">先看收益、回撤和胜率，再切到曲线观察强弱变化。</div>
            </div>
          </div>
          <div class="compare-summary-grid">
            ${entries.map(buildCompareSummaryCard).join('')}
          </div>
        </section>
        <section class="panel">
          <div class="panel-head">
            <div>
              <h3>曲线对比</h3>
              <div class="panel-note" id="compare-note">正在加载对比数据...</div>
            </div>
            <div class="panel-actions">
              <div class="range-chip-group" id="compare-range-controls">
                <button class="range-chip" type="button" data-range-value="20" onclick="setCompareRange(20)">近20日</button>
                <button class="range-chip" type="button" data-range-value="60" onclick="setCompareRange(60)">近60日</button>
                <button class="range-chip" type="button" data-range-value="all" onclick="setCompareRange('all')">全区间</button>
              </div>
            </div>
          </div>
          <div class="compare-chart-grid">
            <section class="compare-chart-card">
              <h3 class="compare-chart-title">净值对比</h3>
              <div class="chart compare-chart" id="compare-chart-net"><div class="loading"></div></div>
            </section>
            <section class="compare-chart-card">
              <h3 class="compare-chart-title">超额对比</h3>
              <div class="chart compare-chart" id="compare-chart-excess"><div class="loading"></div></div>
            </section>
          </div>
        </section>
      </div>`;
  }

  function buildMissingCompare(names) {
    return `
      <div class="compare-page-shell">
        <div class="detail-page-nav"><a class="ghost-btn detail-back" href="/">返回策略卡片</a></div>
        <div class="empty detail-empty">未能构建策略对比页，请先在列表里选择 2 到 4 个有效策略。当前参数：${esc(names.join(', ') || '-')}</div>
      </div>`;
  }

  function mergeDetailEntry(detailData, fallbackEntry) {
    const payload = detailData && typeof detailData === 'object' ? detailData : {};
    const catalogEntry = payload.catalog_entry && typeof payload.catalog_entry === 'object'
      ? payload.catalog_entry
      : {};
    const result = payload.result && typeof payload.result === 'object'
      ? payload.result
      : {};
    const fallback = fallbackEntry && typeof fallbackEntry === 'object' ? fallbackEntry : {};

    return {
      ...fallback,
      ...catalogEntry,
      ...payload,
      name: payload.name || catalogEntry.name || fallback.name || '',
      title: catalogEntry.title || payload.title || fallback.title || '',
      buy_logic: catalogEntry.buy_logic || payload.buy_logic || fallback.buy_logic || '',
      sell_logic: catalogEntry.sell_logic || payload.sell_logic || fallback.sell_logic || '',
      position_text: catalogEntry.position_text || payload.position_text || fallback.position_text || '',
      style_label: catalogEntry.style_label || payload.style_label || fallback.style_label || '',
      status: payload.status || payload.extra?.status || catalogEntry.status || fallback.status || '',
      status_label: payload.status_label || catalogEntry.status_label || fallback.status_label || '',
      timestamp: payload.timestamp || catalogEntry.timestamp || fallback.timestamp || '',
      cum_return: payload.cum_return ?? catalogEntry.cum_return ?? result.cum_return ?? fallback.cum_return,
      max_drawdown: payload.max_drawdown ?? catalogEntry.max_drawdown ?? result.max_drawdown ?? fallback.max_drawdown,
      trade_count: payload.trade_count ?? catalogEntry.trade_count ?? result.actual_segment_trade_count ?? fallback.trade_count,
      win_rate: payload.win_rate ?? catalogEntry.win_rate ?? result.actual_segment_win_rate ?? fallback.win_rate,
      final_net_value: payload.final_net_value ?? catalogEntry.final_net_value ?? result.final_net_value ?? fallback.final_net_value,
    };
  }

  async function loadCatalogEntry(name) {
    const payload = await api('/api/library');
    const items = Array.isArray(payload?.items) ? payload.items : [];
    return items.find(item => item.name === name) || null;
  }

  async function fetchHoldingsPayload(name) {
    const safeName = String(name || '').trim();
    if (!safeName) {
      return { payload: null, statusMessage: '每日持仓请求无效。' };
    }
    try {
      const response = await fetch(`/api/library/${encodeURIComponent(safeName)}/holdings`);
      let data = null;
      try {
        data = await response.json();
      } catch (error) {
        data = null;
      }
      if (response.ok) {
        return {
          payload: data && typeof data === 'object' ? data : null,
          statusMessage: '',
        };
      }
      if (response.status === 404) {
        return {
          payload: null,
          statusMessage: '每日持仓缓存缺失或无效，请重新回测该策略以生成新版持仓缓存。',
        };
      }
      if (response.status === 400) {
        return { payload: null, statusMessage: '每日持仓请求无效。' };
      }
      return { payload: null, statusMessage: '每日持仓数据加载失败，请刷新后重试。' };
    } catch (error) {
      return { payload: null, statusMessage: '每日持仓数据加载失败，请刷新后重试。' };
    }
  }

  function getDetailRouteName() {
    const match = window.location.pathname.match(/^\/strategy\/([^/]+)\/?$/);
    return match ? decodeURIComponent(match[1]) : '';
  }

  function getCompareRouteNames() {
    const path = window.location.pathname.replace(/\/+$/, '');
    if (path !== '/compare') return [];
    const params = new URLSearchParams(window.location.search);
    return normalizeNameList((params.get('names') || '').split(',').map(item => decodeURIComponent(item)));
  }

  function showListPage() {
    const list = listView();
    const detail = detailView();
    const compare = compareView();
    if (list) list.classList.remove('hidden');
    if (detail) {
      detail.classList.remove('active');
      detail.innerHTML = '';
    }
    if (compare) {
      compare.classList.remove('active');
      compare.innerHTML = '';
    }
    document.title = '策略卡片';
  }

  function showDetailPage() {
    const list = listView();
    const detail = detailView();
    const compare = compareView();
    if (list) list.classList.add('hidden');
    if (detail) detail.classList.add('active');
    if (compare) {
      compare.classList.remove('active');
      compare.innerHTML = '';
    }
  }

  function showComparePage() {
    const list = listView();
    const detail = detailView();
    const compare = compareView();
    if (list) list.classList.add('hidden');
    if (detail) {
      detail.classList.remove('active');
      detail.innerHTML = '';
    }
    if (compare) compare.classList.add('active');
  }

  function disposeCompareCharts() {
    currentCompareData = null;
    if (compareNetChart) {
      compareNetChart.dispose();
      compareNetChart = null;
    }
    if (compareExcessChart) {
      compareExcessChart.dispose();
      compareExcessChart = null;
    }
  }

  function disposeChart() {
    activeSelection = null;
    focusDataIndex = -1;
    currentChartData = null;
    dragState = null;
    // Trade filters reuse the last loaded trade payload, so chart teardown
    // must not clear the trade table state.
    hideCrosshair();
    hideCrosshairStats();
    clearTradeHighlights();
    if (!nvChart) return;
    const zr = nvChart.getZr();
    zr.off('mousedown');
    zr.off('mousemove');
    zr.off('mouseup');
    zr.off('globalout');
    if (typeof nvChart.off === 'function') {
      nvChart.off('click');
    }
    nvChart.dispose();
    nvChart = null;
  }

  function closeDetail() {
    if (getDetailRouteName()) {
      window.location.assign('/');
      return;
    }
    disposeChart();
  }

  function clamp(value, min, max) {
    return Math.min(Math.max(value, min), max);
  }

  function resolveDataIndex(rawValue, dates) {
    if (typeof rawValue === 'string') {
      return dates.indexOf(rawValue);
    }
    const num = Number(rawValue);
    return Number.isFinite(num) ? Math.round(num) : -1;
  }

  function updateSelectionBand(startX, startY, currentX, currentY) {
    const band = document.getElementById('selection-band');
    const wrap = document.getElementById('chart-wrap');
    if (!band || !wrap) return;

    const left = clamp(Math.min(startX, currentX), 0, wrap.clientWidth);
    const top = clamp(Math.min(startY, currentY), 0, wrap.clientHeight);
    const right = clamp(Math.max(startX, currentX), 0, wrap.clientWidth);
    const bottom = clamp(Math.max(startY, currentY), 0, wrap.clientHeight);
    band.style.left = `${left}px`;
    band.style.top = `${top}px`;
    band.style.width = `${Math.max(0, right - left)}px`;
    band.style.height = `${Math.max(0, bottom - top)}px`;
    band.classList.add('visible');
  }

  function hideSelectionBand() {
    const band = document.getElementById('selection-band');
    if (!band) return;
    band.classList.remove('visible');
    band.style.width = '0px';
    band.style.height = '0px';
  }

  function computeSliceMetrics(values, startIndex, endIndex) {
    const slice = values.slice(startIndex, endIndex + 1).map(Number).filter(Number.isFinite);
    if (slice.length < 2 || slice[0] === 0) {
      return null;
    }

    let peak = slice[0];
    let maxDrawdown = 0;
    for (const value of slice) {
      if (value > peak) peak = value;
      const drawdown = peak > 0 ? (value - peak) / peak : 0;
      if (drawdown < maxDrawdown) maxDrawdown = drawdown;
    }

    return {
      returnRate: slice[slice.length - 1] / slice[0] - 1,
      maxDrawdown,
    };
  }

  function hideSelectionBox() {
    const box = document.getElementById('selection-box');
    if (!box) return;
    box.classList.remove('visible');
    box.innerHTML = '';
  }

  function hideCrosshairStats() {
    const panel = document.getElementById('crosshair-stats');
    if (!panel) return;
    panel.classList.remove('visible');
  }

  function formatCrosshairValue(value) {
    const num = Number(value);
    return Number.isFinite(num) ? num.toFixed(4) : '-';
  }

  function formatHoldingValue(value, digits = 2) {
    const num = Number(value);
    return Number.isFinite(num) ? num.toFixed(digits) : '-';
  }

  function formatHoldingRatio(value) {
    const num = Number(value);
    return Number.isFinite(num) ? pct(num) : '-';
  }

  function normalizeHoldingDirection(value) {
    const text = String(value || '').trim().toLowerCase();
    if (text === 'buy' || text === '买入') return 'buy';
    if (text === 'sell' || text === '卖出') return 'sell';
    return 'hold';
  }

  function holdingDirectionLabel(value) {
    const normalized = normalizeHoldingDirection(value);
    if (normalized === 'buy') return '买入';
    if (normalized === 'sell') return '卖出';
    return '持有中';
  }

  function resolveHoldingsByDateMap(holdingsData = currentDailyHoldings) {
    if (!holdingsData || typeof holdingsData !== 'object') return {};
    const grouped = holdingsData?.holdings_by_date;
    return grouped && typeof grouped === 'object' && !Array.isArray(grouped) ? grouped : {};
  }

  function resolveHoldingsSummaryByDate(holdingsData = currentDailyHoldings) {
    if (!holdingsData || typeof holdingsData !== 'object') return {};
    const grouped = holdingsData?.summary_by_date;
    return grouped && typeof grouped === 'object' && !Array.isArray(grouped) ? grouped : {};
  }

  function resolveHoldingsDateList(holdingsData = currentDailyHoldings) {
    const payloadDates = Array.isArray(holdingsData?.dates) ? holdingsData.dates.filter(Boolean).map(String) : [];
    if (payloadDates.length) return payloadDates;
    const grouped = resolveHoldingsByDateMap(holdingsData);
    const summary = resolveHoldingsSummaryByDate(holdingsData);
    return Array.from(new Set([
      ...Object.keys(grouped),
      ...Object.keys(summary),
    ])).sort((left, right) => left.localeCompare(right));
  }

  function resolveNonEmptyHoldingsDateList(holdingsData = currentDailyHoldings) {
    const grouped = resolveHoldingsByDateMap(holdingsData);
    return Object.entries(grouped)
      .filter(([, rows]) => Array.isArray(rows) && rows.length > 0)
      .map(([dateKey]) => String(dateKey))
      .sort((left, right) => left.localeCompare(right));
  }

  function formatSignedHoldingValue(value, digits = 2) {
    const num = Number(value);
    if (!Number.isFinite(num)) return '-';
    const prefix = num > 0 ? '+' : '';
    return `${prefix}${num.toFixed(digits)}`;
  }

  function getDailyHoldingsRowsForDate(dateKey) {
    const safeDate = String(dateKey || '').trim();
    const grouped = resolveHoldingsByDateMap();
    return Array.isArray(grouped?.[safeDate]) ? grouped[safeDate] : [];
  }

  function getDailyHoldingSummaryForDate(dateKey) {
    const safeDate = String(dateKey || '').trim();
    const grouped = resolveHoldingsSummaryByDate();
    const summary = grouped && typeof grouped === 'object' ? grouped?.[safeDate] : null;
    return summary && typeof summary === 'object' ? summary : null;
  }

  function normalizeHoldingsCurrentView(value) {
    const text = String(value || '').trim().toLowerCase();
    return ['detail', 'stock', 'slot'].includes(text) ? text : 'detail';
  }

  function normalizeHoldingsDisplayMode(value) {
    const text = String(value || '').trim().toLowerCase();
    return ['simple', 'pro'].includes(text) ? text : 'simple';
  }

  function isSimpleHoldingsMode() {
    return normalizeHoldingsDisplayMode(holdingsDisplayMode) === 'simple';
  }

  function getEffectiveHoldingsCurrentView(view = holdingsCurrentView) {
    if (isSimpleHoldingsMode()) return 'stock';
    return normalizeHoldingsCurrentView(view);
  }

  function holdingsDisplayModeLabel(value = holdingsDisplayMode) {
    return normalizeHoldingsDisplayMode(value) === 'pro' ? '专业模式' : '普通模式';
  }

  function holdingsCurrentViewLabel(value = holdingsCurrentView) {
    const view = getEffectiveHoldingsCurrentView(value);
    if (view === 'stock') return '按股票汇总';
    if (view === 'slot') return '按槽位汇总';
    return '原始明细';
  }

  function resolveHoldingRatioValue(row) {
    const num = Number(row?.effective_position_ratio ?? row?.utilization_rate);
    return Number.isFinite(num) ? num : null;
  }

  function aggregationPositionRatio(row) {
    const normalized = Number(row?.__agg_position_ratio);
    if (Number.isFinite(normalized)) return normalized;
    return resolveHoldingRatioValue(row);
  }

  function roundHoldingNumber(value, digits = 2) {
    const num = Number(value);
    return Number.isFinite(num) ? Number(num.toFixed(digits)) : null;
  }

  function normalizeHoldingScaledFlag(value) {
    if (typeof value === 'boolean') return value;
    if (value == null) return false;
    const text = String(value).trim().toLowerCase();
    return ['1', 'true', 'yes'].includes(text);
  }

  function holdingSharesScaled(row) {
    if (normalizeHoldingScaledFlag(row?.shares_scaled)) return true;
    const shares = Number(row?.shares);
    const originalShares = Number(row?.original_shares);
    return Number.isFinite(shares)
      && Number.isFinite(originalShares)
      && Math.round(shares) !== Math.round(originalShares);
  }

  function holdingSharesNoteText(row) {
    return holdingSharesScaled(row) ? '风控缩放' : '';
  }

  function renderHoldingSharesCell(row) {
    const text = esc(formatCell(row?.shares));
    const scaled = holdingSharesScaled(row);
    if (!scaled || text === '-') return text;
    return `
      <span class="holding-shares-inline">
        <span>${text}</span>
        <span class="trade-tag shares-scaled" title="风控缩放后的有效股数">风控缩放</span>
      </span>
    `.trim();
  }

  function holdingPnlTagClass(value) {
    const num = Number(value);
    if (!Number.isFinite(num)) return '';
    if (num > 0) return 'pnl-profit';
    if (num < 0) return 'pnl-loss';
    return 'pnl-flat';
  }

  function holdingPnlLabel(value) {
    const num = Number(value);
    if (!Number.isFinite(num)) return '';
    if (num > 0) return `盈利 ${formatSignedHoldingValue(num, 2)}`;
    if (num < 0) return `亏损 ${formatSignedHoldingValue(num, 2)}`;
    return '持平 0.00';
  }

  function renderHoldingPnlBadge(value) {
    const text = holdingPnlLabel(value);
    const cls = holdingPnlTagClass(value);
    if (!text || !cls) return '';
    return `<span class="trade-tag ${cls}">${esc(text)}</span>`;
  }

  function estimateHoldingQuantity(row) {
    const shares = Number(row?.shares);
    if (Number.isFinite(shares) && shares > 0) return shares;
    const costValue = Number(row?.cost_value);
    const costPrice = Number(row?.cost_price);
    if (Number.isFinite(costValue) && costValue > 0 && Number.isFinite(costPrice) && costPrice > 0) {
      return costValue / costPrice;
    }
    const holdingValue = Number(row?.holding_value);
    const close = Number(row?.close);
    if (Number.isFinite(holdingValue) && holdingValue > 0 && Number.isFinite(close) && close > 0) {
      return holdingValue / close;
    }
    return null;
  }

  function normalizeHoldingRowsForAggregation(rows) {
    const normalizedRows = Array.isArray(rows)
      ? rows.map(row => ({ ...row }))
      : [];
    const slotGroups = new Map();
    for (const row of normalizedRows) {
      const slot = String(row?.slot || '').trim() || '组合';
      if (!slotGroups.has(slot)) slotGroups.set(slot, []);
      slotGroups.get(slot).push(row);
      const ratio = resolveHoldingRatioValue(row);
      if (Number.isFinite(ratio)) {
        row.__agg_position_ratio = ratio;
      }
    }
    for (const groupRows of slotGroups.values()) {
      if (!Array.isArray(groupRows) || groupRows.length <= 1) continue;
      const ratios = groupRows
        .map(row => Number(row?.__agg_position_ratio))
        .filter(Number.isFinite);
      if (ratios.length !== groupRows.length) continue;
      const roundedRatios = new Set(ratios.map(value => value.toFixed(10)));
      if (roundedRatios.size !== 1) continue;
      const slotRatio = ratios[0];
      const holdingValues = groupRows.map(row => Number(row?.holding_value));
      const hasHoldingValues = holdingValues.every(value => Number.isFinite(value) && value >= 0);
      const totalHoldingValue = hasHoldingValues
        ? holdingValues.reduce((sum, value) => sum + value, 0)
        : 0;
      if (totalHoldingValue > 1e-9) {
        groupRows.forEach((row, index) => {
          const holdingValue = holdingValues[index];
          row.__agg_position_ratio = slotRatio * holdingValue / totalHoldingValue;
        });
        continue;
      }
      const evenRatio = slotRatio / groupRows.length;
      groupRows.forEach(row => {
        row.__agg_position_ratio = evenRatio;
      });
    }
    return normalizedRows;
  }

  function holdingDisplayName(row) {
    const code = String(row?.code || '').trim();
    const name = String(row?.name || '').trim();
    if (code && name) return `${code} ${name}`;
    return code || name || '-';
  }

  function renderHoldingStockCell(row) {
    const text = holdingDisplayName(row);
    const badge = renderHoldingPnlBadge(row?.unrealized_pnl);
    if (!badge) return esc(text);
    return `
      <span class="holding-stock-inline">
        <span>${esc(text)}</span>
        ${badge}
      </span>
    `.trim();
  }

  function renderHoldingStockListCell(row) {
    const items = Array.isArray(row?.stock_items) ? row.stock_items : [];
    if (!items.length) return esc(row?.stocks_text || '-');
    return `
      <div class="holding-stock-list">
        ${items.map(item => `
          <span class="holding-stock-inline">
            <span>${esc(holdingDisplayName(item))}</span>
            ${renderHoldingPnlBadge(item?.unrealized_pnl)}
          </span>
        `).join('')}
      </div>
    `.trim();
  }

  function summarizeHoldingText(values, limit = 3) {
    const safeValues = Array.from(new Set((Array.isArray(values) ? values : []).map(item => String(item || '').trim()).filter(Boolean)));
    if (!safeValues.length) return '-';
    if (safeValues.length <= limit) return safeValues.join('、');
    return `${safeValues.slice(0, limit).join('、')} 等${safeValues.length}项`;
  }

  function buildHoldingsTradeRowsForDate(dateKey) {
    const safeDate = String(dateKey || '').trim();
    if (!safeDate) return [];
    const executionRecords = Array.isArray(currentTradesData?.execution_records) ? currentTradesData.execution_records : [];
    return executionRecords.filter(row => String(row?.日期 || '').trim() === safeDate);
  }

  function normalizeHoldingsTradeDirection(direction, source = '') {
    const rawDirection = String(direction || '').trim();
    const rawSource = String(source || '').trim();
    if (rawDirection === '买入' || rawDirection === '加仓' || rawDirection === '恢复') return 'buy';
    if (rawDirection === '卖出' || rawDirection === '减仓') return 'sell';
    if (rawSource === '风控') {
      const lowered = rawDirection.toLowerCase();
      if (lowered === 'buy') return 'buy';
      if (lowered === 'sell') return 'sell';
    }
    return '';
  }

  function holdingsTradeDirectionLabel(row) {
    const direction = String(row?.方向 || '').trim();
    const source = String(row?.来源 || '').trim();
    const normalized = normalizeHoldingsTradeDirection(direction, source);
    if (source === '风控') {
      if (direction === '减仓') return '卖出（风控减仓）';
      if (direction === '加仓') return '买入（风控加仓）';
      if (direction === '恢复') return '买入（风控恢复）';
      if (normalized === 'buy') return '买入（风控）';
      if (normalized === 'sell') return '卖出（风控）';
    }
    if (normalized === 'buy') return '买入';
    if (normalized === 'sell') return '卖出';
    return direction || '-';
  }

  function getExecutionTaxCost(row) {
    const nextValue = Number(row?.['手续费+印花税']);
    if (Number.isFinite(nextValue)) return nextValue;
    const legacyValue = Number(row?.总成本);
    return Number.isFinite(legacyValue) ? legacyValue : NaN;
  }

  function buildHoldingsTradeSummary(dateKey) {
    const rows = buildHoldingsTradeRowsForDate(dateKey);
    let buyCount = 0;
    let sellCount = 0;
    let riskCount = 0;
    let totalCost = 0;
    let netCashDelta = 0;
    let hasCost = false;
    let hasCash = false;

    for (const row of rows) {
      const direction = String(row?.方向 || '').trim();
      const source = String(row?.来源 || '').trim();
      const normalizedDirection = normalizeHoldingsTradeDirection(direction, source);
      const totalCostValue = getExecutionTaxCost(row);
      const cashDeltaValue = Number(row?.资金变动);
      if (normalizedDirection === 'buy') buyCount += 1;
      if (normalizedDirection === 'sell') sellCount += 1;
      if (source === '风控' || ['减仓', '加仓', '恢复'].includes(direction)) riskCount += 1;
      if (Number.isFinite(totalCostValue)) {
        totalCost += totalCostValue;
        hasCost = true;
      }
      if (Number.isFinite(cashDeltaValue)) {
        netCashDelta += cashDeltaValue;
        hasCash = true;
      }
    }

    return {
      rows,
      recordCount: rows.length,
      buyCount,
      sellCount,
      riskCount,
      totalCost: hasCost ? roundHoldingNumber(totalCost, 2) : 0,
      netCashDelta: hasCash ? roundHoldingNumber(netCashDelta, 2) : 0,
      hasExecutionLedger: Array.isArray(currentTradesData?.execution_records),
    };
  }

  function buildHoldingsRowsByStock(rows) {
    const normalizedRows = normalizeHoldingRowsForAggregation(rows);
    const groups = new Map();
    for (const row of normalizedRows) {
      const code = String(row?.code || '').trim();
      if (!code) continue;
      if (!groups.has(code)) {
        groups.set(code, {
          code,
          name: '',
          slots: new Set(),
          close: null,
          shares: 0,
          sharesComplete: true,
          originalShares: 0,
          originalSharesComplete: true,
          sharesScaled: false,
          costValue: 0,
          hasCostValue: false,
          holdingValue: 0,
          hasHoldingValue: false,
          unrealizedPnl: 0,
          hasUnrealizedPnl: false,
          positionRatio: 0,
          hasPositionRatio: false,
          costQty: 0,
        });
      }
      const group = groups.get(code);
      const slot = String(row?.slot || '').trim();
      const name = String(row?.name || '').trim();
      const close = Number(row?.close);
      const shares = Number(row?.shares);
      const originalShares = Number(row?.original_shares);
      const costValue = Number(row?.cost_value);
      const holdingValue = Number(row?.holding_value);
      const unrealizedPnl = Number(row?.unrealized_pnl);
      const positionRatio = aggregationPositionRatio(row);
      const qtyForCost = estimateHoldingQuantity(row);

      if (slot) group.slots.add(slot);
      if (!group.name && name) group.name = name;
      if (!Number.isFinite(group.close) && Number.isFinite(close)) group.close = close;
      if (Number.isFinite(shares)) {
        group.shares += shares;
      } else {
        group.sharesComplete = false;
      }
      if (Number.isFinite(originalShares)) {
        group.originalShares += originalShares;
      } else {
        group.originalSharesComplete = false;
      }
      if (holdingSharesScaled(row)) {
        group.sharesScaled = true;
      }
      if (Number.isFinite(costValue)) {
        group.costValue += costValue;
        group.hasCostValue = true;
      }
      if (Number.isFinite(holdingValue)) {
        group.holdingValue += holdingValue;
        group.hasHoldingValue = true;
      }
      if (Number.isFinite(unrealizedPnl)) {
        group.unrealizedPnl += unrealizedPnl;
        group.hasUnrealizedPnl = true;
      }
      if (Number.isFinite(positionRatio)) {
        group.positionRatio += positionRatio;
        group.hasPositionRatio = true;
      }
      if (Number.isFinite(qtyForCost) && qtyForCost > 0) {
        group.costQty += qtyForCost;
      }
    }

    return Array.from(groups.values()).map(group => {
      const costValue = group.hasCostValue ? roundHoldingNumber(group.costValue, 2) : null;
      const holdingValue = group.hasHoldingValue ? roundHoldingNumber(group.holdingValue, 2) : null;
      const unrealizedPnl = group.hasUnrealizedPnl
        ? roundHoldingNumber(group.unrealizedPnl, 2)
        : (group.hasHoldingValue && group.hasCostValue ? roundHoldingNumber(group.holdingValue - group.costValue, 2) : null);
      const unrealizedPnlPct = Number.isFinite(costValue) && costValue !== 0 && Number.isFinite(unrealizedPnl)
        ? roundHoldingNumber(unrealizedPnl / costValue, 6)
        : null;
      return {
        code: group.code,
        name: group.name,
        slots_text: summarizeHoldingText(Array.from(group.slots).sort((left, right) => left.localeCompare(right))),
        slot_count: group.slots.size,
        close: Number.isFinite(group.close) ? roundHoldingNumber(group.close, 2) : null,
        cost_price: group.hasCostValue && group.costQty > 1e-9 ? roundHoldingNumber(group.costValue / group.costQty, 4) : null,
        shares: group.sharesComplete ? Math.round(group.shares) : null,
        original_shares: group.originalSharesComplete ? Math.round(group.originalShares) : null,
        shares_scaled: group.sharesScaled,
        cost_value: costValue,
        holding_value: holdingValue,
        unrealized_pnl: unrealizedPnl,
        unrealized_pnl_pct: unrealizedPnlPct,
        position_ratio: group.hasPositionRatio ? roundHoldingNumber(group.positionRatio, 4) : null,
      };
    }).sort((left, right) => {
      const leftPnl = Number(left?.unrealized_pnl);
      const rightPnl = Number(right?.unrealized_pnl);
      if (Number.isFinite(leftPnl) && Number.isFinite(rightPnl) && leftPnl !== rightPnl) {
        return leftPnl - rightPnl;
      }
      return String(left.code || '').localeCompare(String(right.code || ''));
    });
  }

  function buildHoldingsRowsBySlot(rows) {
    const normalizedRows = normalizeHoldingRowsForAggregation(rows);
    const groups = new Map();
    for (const row of normalizedRows) {
      const slot = String(row?.slot || '').trim() || '组合';
      if (!groups.has(slot)) {
        groups.set(slot, {
          slot,
          stocks: new Set(),
          stockItems: new Map(),
          shares: 0,
          sharesComplete: true,
          originalShares: 0,
          originalSharesComplete: true,
          sharesScaled: false,
          costValue: 0,
          hasCostValue: false,
          holdingValue: 0,
          hasHoldingValue: false,
          unrealizedPnl: 0,
          hasUnrealizedPnl: false,
          positionRatio: 0,
          hasPositionRatio: false,
          netValue: null,
        });
      }
      const group = groups.get(slot);
      const codeText = String(row?.code || '').trim();
      const nameText = String(row?.name || '').trim();
      const shares = Number(row?.shares);
      const originalShares = Number(row?.original_shares);
      const costValue = Number(row?.cost_value);
      const holdingValue = Number(row?.holding_value);
      const unrealizedPnl = Number(row?.unrealized_pnl);
      const positionRatio = aggregationPositionRatio(row);
      const netValue = Number(row?.nv);

      if (codeText) group.stocks.add(nameText ? `${codeText} ${nameText}` : codeText);
      const stockKey = codeText || nameText;
      if (stockKey) {
        if (!group.stockItems.has(stockKey)) {
          group.stockItems.set(stockKey, {
            code: codeText,
            name: nameText,
            unrealized_pnl: null,
            has_unrealized_pnl: false,
          });
        }
        const stockItem = group.stockItems.get(stockKey);
        if (Number.isFinite(unrealizedPnl)) {
          const base = stockItem.has_unrealized_pnl ? Number(stockItem.unrealized_pnl) : 0;
          stockItem.unrealized_pnl = roundHoldingNumber(base + unrealizedPnl, 2);
          stockItem.has_unrealized_pnl = true;
        }
      }
      if (Number.isFinite(shares)) {
        group.shares += shares;
      } else {
        group.sharesComplete = false;
      }
      if (Number.isFinite(originalShares)) {
        group.originalShares += originalShares;
      } else {
        group.originalSharesComplete = false;
      }
      if (holdingSharesScaled(row)) {
        group.sharesScaled = true;
      }
      if (Number.isFinite(costValue)) {
        group.costValue += costValue;
        group.hasCostValue = true;
      }
      if (Number.isFinite(holdingValue)) {
        group.holdingValue += holdingValue;
        group.hasHoldingValue = true;
      }
      if (Number.isFinite(unrealizedPnl)) {
        group.unrealizedPnl += unrealizedPnl;
        group.hasUnrealizedPnl = true;
      }
      if (Number.isFinite(positionRatio)) {
        group.positionRatio += positionRatio;
        group.hasPositionRatio = true;
      }
      if (!Number.isFinite(group.netValue) && Number.isFinite(netValue)) {
        group.netValue = netValue;
      }
    }

    return Array.from(groups.values()).map(group => {
      const costValue = group.hasCostValue ? roundHoldingNumber(group.costValue, 2) : null;
      const holdingValue = group.hasHoldingValue ? roundHoldingNumber(group.holdingValue, 2) : null;
      const unrealizedPnl = group.hasUnrealizedPnl
        ? roundHoldingNumber(group.unrealizedPnl, 2)
        : (group.hasHoldingValue && group.hasCostValue ? roundHoldingNumber(group.holdingValue - group.costValue, 2) : null);
      const unrealizedPnlPct = Number.isFinite(costValue) && costValue !== 0 && Number.isFinite(unrealizedPnl)
        ? roundHoldingNumber(unrealizedPnl / costValue, 6)
        : null;
      return {
        slot: group.slot,
        stock_count: group.stocks.size,
        stocks_text: summarizeHoldingText(Array.from(group.stocks).sort((left, right) => left.localeCompare(right))),
        stock_items: Array.from(group.stockItems.values())
          .map(item => ({
            code: item.code,
            name: item.name,
            unrealized_pnl: item.has_unrealized_pnl ? roundHoldingNumber(item.unrealized_pnl, 2) : null,
          }))
          .sort((left, right) => holdingDisplayName(left).localeCompare(holdingDisplayName(right))),
        shares: group.sharesComplete ? Math.round(group.shares) : null,
        original_shares: group.originalSharesComplete ? Math.round(group.originalShares) : null,
        shares_scaled: group.sharesScaled,
        cost_value: costValue,
        holding_value: holdingValue,
        unrealized_pnl: unrealizedPnl,
        unrealized_pnl_pct: unrealizedPnlPct,
        nv: Number.isFinite(group.netValue) ? roundHoldingNumber(group.netValue, 4) : null,
        position_ratio: group.hasPositionRatio ? roundHoldingNumber(group.positionRatio, 4) : null,
      };
    }).sort((left, right) => String(left.slot || '').localeCompare(String(right.slot || '')));
  }

  function getCurrentHoldingsRowsForDate(dateKey, view = holdingsCurrentView) {
    const baseRows = getDailyHoldingsRowsForDate(dateKey);
    const safeView = getEffectiveHoldingsCurrentView(view);
    if (safeView === 'stock') return buildHoldingsRowsByStock(baseRows);
    if (safeView === 'slot') return buildHoldingsRowsBySlot(baseRows);
    return baseRows;
  }

  function renderHoldingsModeButtons() {
    const wrap = document.getElementById('holdings-mode-controls');
    if (!wrap) return;
    const mode = normalizeHoldingsDisplayMode(holdingsDisplayMode);
    wrap.innerHTML = [
      ['simple', '普通模式'],
      ['pro', '专业模式'],
    ].map(([value, label]) => `
      <button class="range-chip ${mode === value ? 'active' : ''}" type="button" data-holdings-mode="${esc(value)}" onclick="setHoldingsDisplayMode('${value}')">${esc(label)}</button>
    `).join('');
  }

  function renderHoldingsCurrentViewButtons() {
    const wrap = document.getElementById('holdings-current-view-controls');
    if (!wrap) return;
    if (isSimpleHoldingsMode()) {
      wrap.hidden = true;
      wrap.innerHTML = '';
      return;
    }
    wrap.hidden = false;
    const view = normalizeHoldingsCurrentView(holdingsCurrentView);
    wrap.innerHTML = [
      ['detail', '原始明细'],
      ['stock', '按股票汇总'],
      ['slot', '按槽位汇总'],
    ].map(([value, label]) => `
      <button class="range-chip ${view === value ? 'active' : ''}" type="button" data-holdings-view="${esc(value)}" onclick="setHoldingsCurrentView('${value}')">${esc(label)}</button>
    `).join('');
  }

  function syncHoldingsDisplayModeUI() {
    const simple = isSimpleHoldingsMode();
    const tradeSection = document.getElementById('holdings-trade-section');
    const historySection = document.getElementById('holdings-history-section');
    const exportActions = document.getElementById('holdings-export-actions');
    if (tradeSection) tradeSection.hidden = false;
    if (historySection) historySection.hidden = simple;
    if (exportActions) exportActions.hidden = simple;
  }

  function buildHoldingsSummaryText(rows) {
    const safeRows = Array.isArray(rows) ? rows : [];
    if (!safeRows.length) return '当日空仓';
    const totalHoldingValue = safeRows.reduce((sum, row) => {
      const value = Number(row?.holding_value);
      return Number.isFinite(value) ? sum + value : sum;
    }, 0);
    const parts = [`${safeRows.length} 条持仓记录`];
    if (totalHoldingValue > 0) parts.push(`总持仓市值 ${formatHoldingValue(totalHoldingValue, 2)}`);
    return parts.join(' · ');
  }

  function buildSimpleHoldingsSummaryText(rows) {
    const safeRows = Array.isArray(rows) ? rows : [];
    if (!safeRows.length) return '当日空仓';
    const stockCount = new Set(
      safeRows
        .map(row => String(row?.code || '').trim())
        .filter(Boolean)
    ).size;
    const totalHoldingValue = safeRows.reduce((sum, row) => {
      const value = Number(row?.holding_value);
      return Number.isFinite(value) ? sum + value : sum;
    }, 0);
    const parts = [`当前持仓 ${stockCount || safeRows.length} 只股票`];
    if (totalHoldingValue > 0) parts.push(`持仓市值 ${formatHoldingValue(totalHoldingValue, 2)}`);
    return parts.join(' · ');
  }

  function flattenDailyHoldings(holdingsData) {
    const holdingsByDate = resolveHoldingsByDateMap(holdingsData);
    if (!Object.keys(holdingsByDate).length) return [];
    const rows = [];
    const dates = Object.keys(holdingsByDate).sort((left, right) => right.localeCompare(left));
    for (const tradeDate of dates) {
      const dayRows = Array.isArray(holdingsByDate[tradeDate]) ? holdingsByDate[tradeDate] : [];
      for (const row of dayRows) {
        rows.push({
          trade_date: tradeDate,
          slot: String(row?.slot || '').trim(),
          code: String(row?.code || '').trim(),
          name: String(row?.name || '').trim(),
          dir: String(row?.dir || '').trim(),
          close: row?.close,
          cost_price: row?.cost_price,
          shares: row?.shares,
          original_shares: row?.original_shares,
          shares_scaled: row?.shares_scaled,
          cost_value: row?.cost_value,
          holding_value: row?.holding_value,
          unrealized_pnl: row?.unrealized_pnl,
          unrealized_pnl_pct: row?.unrealized_pnl_pct,
          nv: row?.nv,
          utilization_rate: row?.utilization_rate,
          effective_position_ratio: row?.effective_position_ratio,
        });
      }
    }
    return rows.sort((left, right) => {
      const dateCmp = String(right.trade_date || '').localeCompare(String(left.trade_date || ''));
      if (dateCmp !== 0) return dateCmp;
      const slotCmp = String(left.slot || '').localeCompare(String(right.slot || ''));
      if (slotCmp !== 0) return slotCmp;
      return String(left.code || '').localeCompare(String(right.code || ''));
    });
  }

  function resolveHoldingsSlotOptions(holdingsData = currentDailyHoldings) {
    const slots = new Set();
    for (const row of flattenDailyHoldings(holdingsData)) {
      if (row.slot) slots.add(row.slot);
    }
    return Array.from(slots).sort((left, right) => left.localeCompare(right));
  }

  function normalizeHoldingsSlotFilterValue(value, holdingsData = currentDailyHoldings) {
    const text = String(value || '').trim();
    if (!text || text === 'all') return 'all';
    return resolveHoldingsSlotOptions(holdingsData).includes(text) ? text : 'all';
  }

  function normalizeHoldingsDirectionFilterValue(value) {
    const text = String(value || '').trim().toLowerCase();
    return ['all', 'buy', 'sell', 'hold'].includes(text) ? text : 'all';
  }

  function normalizeHoldingsSearchValue(value) {
    return String(value || '').trim().toLowerCase();
  }

  function holdingsRowMatchesFilters(row) {
    const searchValue = normalizeHoldingsSearchValue(holdingsSearchValue);
    const slotFilter = normalizeHoldingsSlotFilterValue(holdingsSlotFilterValue);
    const directionFilter = normalizeHoldingsDirectionFilterValue(holdingsDirectionFilterValue);
    if (slotFilter !== 'all' && String(row?.slot || '') !== slotFilter) return false;
    if (directionFilter !== 'all' && normalizeHoldingDirection(row?.dir) !== directionFilter) return false;
    if (!searchValue) return true;
    const haystack = [
      row?.trade_date,
      row?.slot,
      row?.code,
      row?.name,
      holdingDirectionLabel(row?.dir),
    ].join(' ').toLowerCase();
    return haystack.includes(searchValue);
  }

  function renderHoldingsFilterControls() {
    const searchInput = document.getElementById('holdings-search-input');
    const slotFilter = document.getElementById('holdings-slot-filter');
    const directionFilter = document.getElementById('holdings-direction-filter');
    if (searchInput) {
      searchInput.value = holdingsSearchValue;
      searchInput.disabled = !currentDailyHoldings;
    }
    if (slotFilter) {
      const slotOptions = resolveHoldingsSlotOptions();
      holdingsSlotFilterValue = normalizeHoldingsSlotFilterValue(holdingsSlotFilterValue);
      slotFilter.disabled = !slotOptions.length;
      slotFilter.innerHTML = [
        '<option value="all">全部组合</option>',
        ...slotOptions.map(slot => `<option value="${esc(slot)}">${esc(slot)}</option>`),
      ].join('');
      slotFilter.value = holdingsSlotFilterValue;
    }
    if (directionFilter) {
      holdingsDirectionFilterValue = normalizeHoldingsDirectionFilterValue(holdingsDirectionFilterValue);
      directionFilter.disabled = !currentDailyHoldings;
      directionFilter.innerHTML = `
        <option value="all">全部方向</option>
        <option value="buy">买入</option>
        <option value="sell">卖出</option>
        <option value="hold">持有中</option>`;
      directionFilter.value = holdingsDirectionFilterValue;
    }
  }

  function setHoldingsActionState({ canExport = false } = {}) {
    const csvBtn = document.getElementById('holdings-export-csv-btn');
    const xlsBtn = document.getElementById('holdings-export-xls-btn');
    if (csvBtn) csvBtn.disabled = !canExport;
    if (xlsBtn) xlsBtn.disabled = !canExport;
  }

  function renderHoldingsDateSelector(selectedDate) {
    const select = document.getElementById('holdings-date-select');
    if (!select) return;
    const dates = resolveHoldingsDateList();
    if (!dates.length) {
      select.disabled = true;
      select.innerHTML = '<option value="">无可选日期</option>';
      select.value = '';
      return;
    }
    select.disabled = false;
    select.innerHTML = dates.slice().reverse().map(dateKey => `
      <option value="${esc(dateKey)}">${esc(dateKey)}</option>
    `).join('');
    select.value = dates.includes(selectedDate) ? selectedDate : dates[dates.length - 1];
  }

  function renderHoldingsSummary(summary, dateKey) {
    const note = document.getElementById('holdings-summary-note');
    const wrap = document.getElementById('holdings-summary-grid');
    if (!note || !wrap) return;
    wrap.classList.toggle('compact', isSimpleHoldingsMode());

    if (!dateKey) {
      const statusMessage = currentDailyHoldingsStatusMessage || '当前没有可定位的交易日。';
      note.textContent = statusMessage;
      wrap.innerHTML = `<div class="empty">${esc(statusMessage)}</div>`;
      return;
    }
    if (!summary || typeof summary !== 'object') {
      note.textContent = `日期 ${dateKey}`;
      wrap.innerHTML = '<div class="empty">该交易日暂无账户摘要。</div>';
      return;
    }

    const holdingCount = Number(summary?.holding_count);
    const holdingCountText = Number.isFinite(holdingCount) ? `${Math.round(holdingCount)} 只` : '-';
    const tradeSummary = buildHoldingsTradeSummary(dateKey);
    const simple = isSimpleHoldingsMode();
    note.textContent = simple
      ? `日期 ${dateKey} · 当前持仓 ${holdingCountText} · 普通模式聚焦核心结果`
      : `日期 ${dateKey} · 持仓 ${holdingCountText}`;
    const cards = simple
      ? [
          ['总资产', formatHoldingValue(summary?.asset, 2), ''],
          ['今日盈亏', formatSignedHoldingValue(summary?.daily_pnl, 2), valueClass(summary?.daily_pnl)],
          ['持仓盈亏', formatSignedHoldingValue(summary?.unrealized_pnl, 2), valueClass(summary?.unrealized_pnl)],
          ['今日交易', tradeSummary.hasExecutionLedger ? `${tradeSummary.recordCount} 笔` : '-', ''],
        ]
      : [
          ['净值', formatHoldingValue(summary?.net_value, 4), ''],
          ['总资产', formatHoldingValue(summary?.asset, 2), ''],
          ['累计盈亏', formatSignedHoldingValue(summary?.cum_pnl, 2), valueClass(summary?.cum_pnl)],
          ['当日盈亏', formatSignedHoldingValue(summary?.daily_pnl, 2), valueClass(summary?.daily_pnl)],
          ['浮动盈亏', formatSignedHoldingValue(summary?.unrealized_pnl, 2), valueClass(summary?.unrealized_pnl)],
          ['已卖出收益', formatSignedHoldingValue(summary?.realized_pnl, 2), valueClass(summary?.realized_pnl)],
          ['持仓市值', formatHoldingValue(summary?.position_value, 2), ''],
          ['现金', formatHoldingValue(summary?.cash, 2), ''],
          ['持仓数', holdingCountText, ''],
        ];
    wrap.innerHTML = cards.map(([label, value, extraClass]) => `
      <article class="holdings-summary-card">
        <span class="metric-label">${esc(label)}</span>
        <span class="holdings-summary-value ${esc(extraClass || '')}">${esc(value)}</span>
      </article>
    `).join('');
  }

  function renderHoldingsTradeSummary(dateKey) {
    const note = document.getElementById('holdings-trade-summary-note');
    const summaryWrap = document.getElementById('holdings-trade-summary-grid');
    const tableWrap = document.getElementById('holdings-trade-summary-wrap');
    if (!note || !summaryWrap || !tableWrap) return;

    if (!dateKey) {
      const statusMessage = currentDailyHoldingsStatusMessage || '当前没有可定位的交易日。';
      note.textContent = statusMessage;
      summaryWrap.innerHTML = `<div class="empty">${esc(statusMessage)}</div>`;
      tableWrap.innerHTML = `<div class="empty">${esc(statusMessage)}</div>`;
      return;
    }

    const summary = buildHoldingsTradeSummary(dateKey);
    if (!summary.hasExecutionLedger) {
      note.textContent = `日期 ${dateKey} · 当前账单不含逐笔成交字段`;
      summaryWrap.innerHTML = '<div class="empty">当前策略暂无可用于按日回看的逐笔成交 / 调仓账单。</div>';
      tableWrap.innerHTML = '<div class="empty">暂无逐笔成交 / 调仓记录。</div>';
      return;
    }

    note.textContent = summary.recordCount
      ? `日期 ${dateKey} · ${summary.recordCount} 条成交 / 调仓记录`
      : `日期 ${dateKey} · 当日无成交 / 调仓`;
    const cards = [
      ['记录数', `${summary.recordCount} 条`, ''],
      ['买入记录', `${summary.buyCount} 条`, ''],
      ['卖出记录', `${summary.sellCount} 条`, ''],
      ['风控/调仓', `${summary.riskCount} 条`, summary.riskCount > 0 ? 'negative' : ''],
      ['净资金变动', formatSignedHoldingValue(summary.netCashDelta, 2), valueClass(summary.netCashDelta)],
      ['手续费+印花税', formatHoldingValue(summary.totalCost, 2), ''],
    ];
    summaryWrap.innerHTML = cards.map(([label, value, extraClass]) => `
      <article class="holdings-summary-card">
        <span class="metric-label">${esc(label)}</span>
        <span class="holdings-summary-value ${esc(extraClass || '')}">${esc(value)}</span>
      </article>
    `).join('');

    if (!summary.rows.length) {
      tableWrap.innerHTML = '<div class="empty">该交易日没有成交或风控调仓记录。</div>';
      return;
    }

    tableWrap.innerHTML = `
      <table>
        <thead>
          <tr>
            <th>组合</th>
            <th>股票代码</th>
            <th>方向</th>
            <th>股数</th>
            <th>成交价</th>
            <th>手续费+印花税</th>
            <th>资金变动</th>
            <th>来源</th>
            <th>风控原因</th>
            <th>备注</th>
          </tr>
        </thead>
        <tbody>
          ${summary.rows.map(row => `
            <tr>
              <td>${esc(row?.组合 || '-')}</td>
              <td>${esc(row?.股票代码 || '-')}</td>
              <td>${esc(holdingsTradeDirectionLabel(row))}</td>
              <td>${esc(formatCell(row?.股数))}</td>
              <td>${esc(formatHoldingValue(row?.成交价, 4))}</td>
              <td>${esc(formatHoldingValue(getExecutionTaxCost(row), 2))}</td>
              <td class="${esc(valueClass(row?.资金变动))}">${esc(formatSignedHoldingValue(row?.资金变动, 2))}</td>
              <td>${esc(row?.来源 || '-')}</td>
              <td>${esc(row?.风控原因 || '-')}</td>
              <td>${esc(row?.备注 || '-')}</td>
            </tr>
          `).join('')}
        </tbody>
      </table>`;
  }

  function renderCurrentHoldingsTable(dateKey, rows, view) {
    const wrap = document.getElementById('holdings-wrap');
    if (!wrap) return;
    const safeView = getEffectiveHoldingsCurrentView(view);
    const simple = isSimpleHoldingsMode();

    if (!dateKey) {
      wrap.innerHTML = '<div class="empty">当前没有可定位的交易日。</div>';
      return;
    }
    if (!rows.length) {
      wrap.innerHTML = '<div class="empty">该交易日没有持仓，视为当日空仓。</div>';
      return;
    }

    if (safeView === 'stock') {
      if (simple) {
        wrap.innerHTML = `
          <table>
            <thead>
              <tr>
                <th>股票</th>
                <th>当前股数</th>
                <th>持仓市值</th>
                <th>浮动盈亏</th>
                <th>盈亏比例</th>
              </tr>
            </thead>
            <tbody>
              ${rows.map(row => `
                <tr>
                  <td>${renderHoldingStockCell(row)}</td>
                  <td>${renderHoldingSharesCell(row)}</td>
                  <td>${esc(formatHoldingValue(row?.holding_value, 2))}</td>
                  <td class="${esc(valueClass(row?.unrealized_pnl))}">${esc(formatSignedHoldingValue(row?.unrealized_pnl, 2))}</td>
                  <td class="${esc(valueClass(row?.unrealized_pnl))}">${esc(formatHoldingRatio(row?.unrealized_pnl_pct))}</td>
                </tr>
              `).join('')}
            </tbody>
          </table>`;
        return;
      }
      wrap.innerHTML = `
        <table>
          <thead>
            <tr>
              <th>股票代码</th>
              <th>涉及组合</th>
              <th>收盘价</th>
              <th>成本价</th>
              <th>有效股数</th>
              <th>原始股数</th>
              <th>成本市值</th>
              <th>持仓市值</th>
              <th>浮动盈亏</th>
              <th>盈亏比例</th>
              <th>合计仓位</th>
            </tr>
          </thead>
          <tbody>
            ${rows.map(row => `
              <tr>
                <td>${renderHoldingStockCell(row)}</td>
                <td>${esc(row?.slots_text || '-')}</td>
                <td>${esc(formatHoldingValue(row?.close, 2))}</td>
                <td>${esc(formatHoldingValue(row?.cost_price, 4))}</td>
                <td>${renderHoldingSharesCell(row)}</td>
                <td>${esc(formatCell(row?.original_shares))}</td>
                <td>${esc(formatHoldingValue(row?.cost_value, 2))}</td>
                <td>${esc(formatHoldingValue(row?.holding_value, 2))}</td>
                <td class="${esc(valueClass(row?.unrealized_pnl))}">${esc(formatSignedHoldingValue(row?.unrealized_pnl, 2))}</td>
                <td class="${esc(valueClass(row?.unrealized_pnl))}">${esc(formatHoldingRatio(row?.unrealized_pnl_pct))}</td>
                <td>${esc(formatHoldingRatio(row?.position_ratio))}</td>
              </tr>
            `).join('')}
          </tbody>
        </table>`;
      return;
    }

    if (safeView === 'slot') {
      wrap.innerHTML = `
        <table>
          <thead>
            <tr>
              <th>组合</th>
              <th>持仓只数</th>
              <th>股票列表</th>
              <th>有效股数</th>
              <th>原始股数</th>
              <th>成本市值</th>
              <th>持仓市值</th>
              <th>浮动盈亏</th>
              <th>盈亏比例</th>
              <th>净值</th>
              <th>合计仓位</th>
            </tr>
          </thead>
          <tbody>
            ${rows.map(row => `
              <tr>
                <td>${esc(row?.slot || '-')}</td>
                <td>${esc(formatCell(row?.stock_count))}</td>
                <td>${renderHoldingStockListCell(row)}</td>
                <td>${renderHoldingSharesCell(row)}</td>
                <td>${esc(formatCell(row?.original_shares))}</td>
                <td>${esc(formatHoldingValue(row?.cost_value, 2))}</td>
                <td>${esc(formatHoldingValue(row?.holding_value, 2))}</td>
                <td class="${esc(valueClass(row?.unrealized_pnl))}">${esc(formatSignedHoldingValue(row?.unrealized_pnl, 2))}</td>
                <td class="${esc(valueClass(row?.unrealized_pnl))}">${esc(formatHoldingRatio(row?.unrealized_pnl_pct))}</td>
                <td>${esc(formatHoldingValue(row?.nv, 4))}</td>
                <td>${esc(formatHoldingRatio(row?.position_ratio))}</td>
              </tr>
            `).join('')}
          </tbody>
        </table>`;
      return;
    }

    wrap.innerHTML = `
      <table>
        <thead>
          <tr>
            <th>组合</th>
            <th>股票代码</th>
            <th>方向</th>
            <th>收盘价</th>
            <th>成本价</th>
            <th>有效股数</th>
            <th>原始股数</th>
            <th>成本市值</th>
            <th>持仓市值</th>
            <th>浮动盈亏</th>
            <th>盈亏比例</th>
            <th>净值</th>
            <th>仓位</th>
          </tr>
        </thead>
        <tbody>
          ${rows.map(row => `
            <tr>
              <td>${esc(row?.slot || '-')}</td>
              <td>${renderHoldingStockCell(row)}</td>
              <td>${esc(holdingDirectionLabel(row?.dir))}</td>
              <td>${esc(formatHoldingValue(row?.close, 2))}</td>
              <td>${esc(formatHoldingValue(row?.cost_price, 4))}</td>
              <td>${renderHoldingSharesCell(row)}</td>
              <td>${esc(formatCell(row?.original_shares))}</td>
              <td>${esc(formatHoldingValue(row?.cost_value, 2))}</td>
              <td>${esc(formatHoldingValue(row?.holding_value, 2))}</td>
              <td class="${esc(valueClass(row?.unrealized_pnl))}">${esc(formatSignedHoldingValue(row?.unrealized_pnl, 2))}</td>
              <td class="${esc(valueClass(row?.unrealized_pnl))}">${esc(formatHoldingRatio(row?.unrealized_pnl_pct))}</td>
              <td>${esc(formatHoldingValue(row?.nv, 4))}</td>
              <td>${esc(formatHoldingRatio(row?.effective_position_ratio ?? row?.utilization_rate))}</td>
            </tr>
          `).join('')}
        </tbody>
      </table>`;
  }

  function renderHoldingsHistory() {
    const note = document.getElementById('holdings-history-note');
    const wrap = document.getElementById('holdings-history-wrap');
    if (!note || !wrap) return;

    renderHoldingsFilterControls();
    if (!currentDailyHoldings || typeof currentDailyHoldings !== 'object') {
      const statusMessage = currentDailyHoldingsStatusMessage || '当前策略还没有可展示的按日持仓历史表。';
      note.textContent = statusMessage;
      wrap.innerHTML = `<div class="empty">${esc(statusMessage)}</div>`;
      return;
    }
    const rows = flattenDailyHoldings(currentDailyHoldings);
    if (!rows.length) {
      note.textContent = '暂无按日持仓历史记录';
      wrap.innerHTML = '<div class="empty">当前策略还没有可展示的按日持仓历史表。</div>';
      return;
    }

    const filteredRows = rows.filter(holdingsRowMatchesFilters);
    note.textContent = filteredRows.length === rows.length
      ? `${rows.length} 条按日持仓记录`
      : `${filteredRows.length}/${rows.length} 条按日持仓记录`;

    if (!filteredRows.length) {
      wrap.innerHTML = '<div class="empty">当前筛选条件下没有匹配的持仓记录。</div>';
      return;
    }

    wrap.innerHTML = `
      <table>
        <thead>
          <tr>
            <th>日期</th>
            <th>组合</th>
            <th>股票代码</th>
            <th>方向</th>
            <th>收盘价</th>
            <th>成本价</th>
            <th>有效股数</th>
            <th>原始股数</th>
            <th>成本市值</th>
            <th>持仓市值</th>
            <th>浮动盈亏</th>
            <th>盈亏比例</th>
            <th>净值</th>
            <th>仓位</th>
          </tr>
        </thead>
        <tbody>
          ${filteredRows.map(row => `
            <tr>
              <td>${esc(row?.trade_date || '-')}</td>
              <td>${esc(row?.slot || '-')}</td>
              <td>${renderHoldingStockCell(row)}</td>
              <td>${esc(holdingDirectionLabel(row?.dir))}</td>
              <td>${esc(formatHoldingValue(row?.close, 2))}</td>
              <td>${esc(formatHoldingValue(row?.cost_price, 4))}</td>
              <td>${renderHoldingSharesCell(row)}</td>
              <td>${esc(formatCell(row?.original_shares))}</td>
              <td>${esc(formatHoldingValue(row?.cost_value, 2))}</td>
              <td>${esc(formatHoldingValue(row?.holding_value, 2))}</td>
              <td class="${esc(valueClass(row?.unrealized_pnl))}">${esc(formatSignedHoldingValue(row?.unrealized_pnl, 2))}</td>
              <td class="${esc(valueClass(row?.unrealized_pnl))}">${esc(formatHoldingRatio(row?.unrealized_pnl_pct))}</td>
              <td>${esc(formatHoldingValue(row?.nv, 4))}</td>
              <td>${esc(formatHoldingRatio(row?.effective_position_ratio ?? row?.utilization_rate))}</td>
            </tr>
          `).join('')}
        </tbody>
      </table>`;
  }

  function resolveFocusDate() {
    if (currentChartData?.dates?.length) {
      const safeIndex = focusDataIndex >= 0
        ? clamp(focusDataIndex, 0, currentChartData.dates.length - 1)
        : currentChartData.dates.length - 1;
      return currentChartData.dates[safeIndex] || '';
    }
    const dates = resolveHoldingsDateList();
    return dates.length ? dates[dates.length - 1] : '';
  }

  function resolveInitialHoldingsFocusDate(holdingsData = currentDailyHoldings) {
    const holdingsDates = resolveHoldingsDateList(holdingsData);
    if (!holdingsDates.length) return resolveFocusDate();
    const currentDate = resolveFocusDate();
    const currentRows = getDailyHoldingsRowsForDate(currentDate);
    if (currentRows.length) return currentDate;
    const nonEmptyDates = resolveNonEmptyHoldingsDateList(holdingsData);
    if (nonEmptyDates.length) {
      const fallbackDate = nonEmptyDates.filter(dateKey => dateKey <= currentDate).pop();
      return fallbackDate || nonEmptyDates[nonEmptyDates.length - 1];
    }
    return holdingsDates.includes(currentDate) ? currentDate : holdingsDates[holdingsDates.length - 1];
  }

  function holdingsExportRowsForDate(dateKey) {
    const safeView = getEffectiveHoldingsCurrentView(holdingsCurrentView);
    const rows = getCurrentHoldingsRowsForDate(dateKey, safeView);
    if (safeView === 'stock') {
      return rows.map(row => ({
        日期: dateKey,
        视图: holdingsCurrentViewLabel(safeView),
        股票代码: String(row?.code || ''),
        股票名称: String(row?.name || ''),
        涉及组合: String(row?.slots_text || ''),
        收盘价: row?.close ?? '',
        成本价: row?.cost_price ?? '',
        有效股数: row?.shares ?? '',
        原始股数: row?.original_shares ?? '',
        股数说明: holdingSharesNoteText(row),
        成本市值: row?.cost_value ?? '',
        持仓市值: row?.holding_value ?? '',
        浮动盈亏: row?.unrealized_pnl ?? '',
        浮动盈亏比: row?.unrealized_pnl_pct ?? '',
        合计仓位: row?.position_ratio ?? '',
      }));
    }
    if (safeView === 'slot') {
      return rows.map(row => ({
        日期: dateKey,
        视图: holdingsCurrentViewLabel(safeView),
        组合: String(row?.slot || ''),
        持仓只数: row?.stock_count ?? '',
        股票列表: String(row?.stocks_text || ''),
        有效股数: row?.shares ?? '',
        原始股数: row?.original_shares ?? '',
        股数说明: holdingSharesNoteText(row),
        成本市值: row?.cost_value ?? '',
        持仓市值: row?.holding_value ?? '',
        浮动盈亏: row?.unrealized_pnl ?? '',
        浮动盈亏比: row?.unrealized_pnl_pct ?? '',
        净值: row?.nv ?? '',
        合计仓位: row?.position_ratio ?? '',
      }));
    }
    return rows.map(row => ({
      日期: dateKey,
      视图: holdingsCurrentViewLabel(safeView),
      组合: String(row?.slot || ''),
      股票代码: String(row?.code || ''),
      股票名称: String(row?.name || ''),
      方向: holdingDirectionLabel(row?.dir),
      收盘价: row?.close ?? '',
      成本价: row?.cost_price ?? '',
      有效股数: row?.shares ?? '',
      原始股数: row?.original_shares ?? '',
      股数说明: holdingSharesNoteText(row),
      成本市值: row?.cost_value ?? '',
      持仓市值: row?.holding_value ?? '',
      浮动盈亏: row?.unrealized_pnl ?? '',
      浮动盈亏比: row?.unrealized_pnl_pct ?? '',
      净值: row?.nv ?? '',
      仓位: row?.effective_position_ratio ?? row?.utilization_rate ?? '',
    }));
  }

  function csvEscapeCell(value) {
    const text = String(value ?? '');
    return /[",\r\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
  }

  function downloadTextFile(filename, content, mimeType) {
    const blob = new Blob([content], { type: mimeType });
    const url = window.URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.setTimeout(() => window.URL.revokeObjectURL(url), 0);
  }

  function buildHoldingsCsv(rows) {
    if (!rows.length) return '';
    const columns = Object.keys(rows[0]);
    return `\uFEFF${[
      columns.map(csvEscapeCell).join(','),
      ...rows.map(row => columns.map(column => csvEscapeCell(row[column])).join(',')),
    ].join('\r\n')}`;
  }

  function buildHoldingsExcelHtml(rows) {
    if (!rows.length) return '';
    const columns = Object.keys(rows[0]);
    return `
      <html xmlns:o="urn:schemas-microsoft-com:office:office"
            xmlns:x="urn:schemas-microsoft-com:office:excel"
            xmlns="http://www.w3.org/TR/REC-html40">
        <head>
          <meta charset="UTF-8">
        </head>
        <body>
          <table>
            <thead>
              <tr>${columns.map(column => `<th>${esc(column)}</th>`).join('')}</tr>
            </thead>
            <tbody>
              ${rows.map(row => `
                <tr>${columns.map(column => `<td>${esc(formatCell(row[column]))}</td>`).join('')}</tr>
              `).join('')}
            </tbody>
          </table>
        </body>
      </html>`.trim();
  }

  function exportFocusedHoldings(format) {
    const dateKey = resolveFocusDate();
    const rows = holdingsExportRowsForDate(dateKey);
    if (!dateKey || !rows.length) {
      window.alert('当前焦点日没有可导出的持仓记录。');
      return;
    }
    const strategyName = (getDetailRouteName() || 'strategy').replace(/[<>:"/\\|?*\x00-\x1F]+/g, '_');
    const viewSuffix = normalizeHoldingsCurrentView(holdingsCurrentView);
    if (String(format || '').trim().toLowerCase() === 'xls') {
      downloadTextFile(
        `${strategyName}_daily_holdings_${dateKey}_${viewSuffix}.xls`,
        buildHoldingsExcelHtml(rows),
        'application/vnd.ms-excel;charset=utf-8;',
      );
      return;
    }
    downloadTextFile(
      `${strategyName}_daily_holdings_${dateKey}_${viewSuffix}.csv`,
      buildHoldingsCsv(rows),
      'text/csv;charset=utf-8;',
    );
  }

  function renderDailyHoldingsForDate(dateKey) {
    const note = document.getElementById('holdings-note');
    const currentNote = document.getElementById('holdings-current-note');
    const wrap = document.getElementById('holdings-wrap');
    const dateLabel = document.getElementById('holdings-date');
    const summaryNote = document.getElementById('holdings-summary-note');
    const tradeSummaryNote = document.getElementById('holdings-trade-summary-note');
    if (!note || !currentNote || !wrap || !dateLabel) return;
    renderHoldingsModeButtons();
    syncHoldingsDisplayModeUI();
    renderHoldingsCurrentViewButtons();

    if (!currentDailyHoldings || typeof currentDailyHoldings !== 'object') {
      const statusMessage = currentDailyHoldingsStatusMessage || '暂无每日持仓数据';
      note.textContent = statusMessage;
      if (summaryNote) summaryNote.textContent = statusMessage;
      if (tradeSummaryNote) tradeSummaryNote.textContent = statusMessage;
      currentNote.textContent = statusMessage;
      dateLabel.textContent = '--';
      renderHoldingsDateSelector('');
      renderHoldingsSummary(null, '');
      renderHoldingsTradeSummary('');
      wrap.innerHTML = `<div class="empty">${esc(statusMessage)}</div>`;
      setHoldingsActionState({ canExport: false });
      renderHoldingsHistory();
      return;
    }

    const safeDate = String(dateKey || '').trim();
    const rawRows = getDailyHoldingsRowsForDate(safeDate);
    const rows = getCurrentHoldingsRowsForDate(safeDate, holdingsCurrentView);
    const summary = getDailyHoldingSummaryForDate(safeDate);
    dateLabel.textContent = safeDate || '--';
    note.textContent = rawRows.length
      ? (
          isSimpleHoldingsMode()
            ? `${buildSimpleHoldingsSummaryText(rawRows)} · 普通模式默认按股票汇总展示`
            : buildHoldingsSummaryText(rawRows)
        )
      : (safeDate ? '当日空仓' : '请选择交易日');
    currentNote.textContent = safeDate
      ? (
          isSimpleHoldingsMode()
            ? `当前焦点日：${safeDate} · 普通模式 · 只显示股票、股数、市值与盈亏`
            : `当前焦点日：${safeDate} · ${holdingsCurrentViewLabel()}视图 · 导出跟随当前视图`
        )
      : '当前没有可定位的交易日。';
    renderHoldingsDateSelector(safeDate);
    renderHoldingsSummary(summary, safeDate);
    renderHoldingsTradeSummary(safeDate);
    setHoldingsActionState({ canExport: Boolean(safeDate && rows.length) });

    if (!safeDate) {
      renderCurrentHoldingsTable('', [], holdingsCurrentView);
      renderHoldingsHistory();
      return;
    }
    if (!rawRows.length) {
      renderCurrentHoldingsTable(safeDate, [], holdingsCurrentView);
      renderHoldingsHistory();
      return;
    }
    renderCurrentHoldingsTable(safeDate, rows, holdingsCurrentView);
    renderHoldingsHistory();
  }

  function renderDailyHoldings(holdingsData) {
    currentDailyHoldings = holdingsData && typeof holdingsData === 'object' ? holdingsData : null;
    if (currentDailyHoldings) currentDailyHoldingsStatusMessage = '';
    const targetDate = resolveInitialHoldingsFocusDate(currentDailyHoldings);
    const targetIndex = currentChartData?.dates?.length ? currentChartData.dates.indexOf(targetDate) : -1;
    if (targetIndex >= 0 && targetDate !== resolveFocusDate()) {
      syncCrosshairToIndex(targetIndex);
      return;
    }
    renderDailyHoldingsForDate(targetDate);
  }

  function syncDailyHoldingsToIndex(index) {
    if (!currentChartData?.dates?.length) return;
    const safeIndex = clamp(index, 0, currentChartData.dates.length - 1);
    renderDailyHoldingsForDate(currentChartData.dates[safeIndex]);
  }

  function shiftHoldingsFocus(step) {
    if (!currentChartData?.dates?.length) return;
    const baseIndex = focusDataIndex >= 0 ? focusDataIndex : currentChartData.dates.length - 1;
    const nextIndex = clamp(baseIndex + Number(step || 0), 0, currentChartData.dates.length - 1);
    syncCrosshairToIndex(nextIndex);
  }

  function setHoldingsFocusDate(value) {
    const safeDate = String(value || '').trim();
    if (!safeDate) return;
    const dates = currentChartData?.dates?.length ? currentChartData.dates : resolveHoldingsDateList();
    const nextIndex = dates.indexOf(safeDate);
    if (nextIndex >= 0 && currentChartData?.dates?.length) {
      syncCrosshairToIndex(nextIndex);
      return;
    }
    if (!dates.includes(safeDate)) {
      window.alert(`所选日期 ${safeDate} 不在当前回测交易日范围内。`);
      renderHoldingsDateSelector(resolveFocusDate());
      return;
    }
    renderDailyHoldingsForDate(safeDate);
  }

  function updateHoldingsSearch(value) {
    holdingsSearchValue = String(value || '');
    renderHoldingsHistory();
  }

  function setHoldingsDisplayMode(value) {
    holdingsDisplayMode = normalizeHoldingsDisplayMode(value);
    renderDailyHoldingsForDate(resolveFocusDate());
  }

  function setHoldingsCurrentView(value) {
    holdingsCurrentView = normalizeHoldingsCurrentView(value);
    renderDailyHoldingsForDate(resolveFocusDate());
  }

  function setHoldingsSlotFilter(value) {
    holdingsSlotFilterValue = normalizeHoldingsSlotFilterValue(value);
    renderHoldingsHistory();
  }

  function setHoldingsDirectionFilter(value) {
    holdingsDirectionFilterValue = normalizeHoldingsDirectionFilterValue(value);
    renderHoldingsHistory();
  }

  function clearHoldingsFilters() {
    holdingsSearchValue = '';
    holdingsSlotFilterValue = 'all';
    holdingsDirectionFilterValue = 'all';
    renderHoldingsHistory();
  }

  function updateCrosshairStats(index) {
    if (!currentChartData?.dates?.length) {
      hideCrosshairStats();
      return;
    }

    const safeIndex = clamp(index, 0, currentChartData.dates.length - 1);
    focusDataIndex = safeIndex;
    syncDailyHoldingsToIndex(safeIndex);
    const panel = document.getElementById('crosshair-stats');
    const note = document.getElementById('crosshair-stats-note');
    const date = document.getElementById('crosshair-date');
    const netValue = document.getElementById('crosshair-net-value');
    const excessValue = document.getElementById('crosshair-excess-value');
    const benchmarkValue = document.getElementById('crosshair-benchmark-value');
    if (!panel || !note || !date || !netValue || !excessValue || !benchmarkValue) return;

    const benchmarkLabel = currentChartData.benchmarkLabel || '-';
    const benchmarkSeries = Array.isArray(currentChartData.benchmarkValues) ? currentChartData.benchmarkValues : [];
    const excessSeries = Array.isArray(currentChartData.excessValues) ? currentChartData.excessValues : [];
    note.textContent = `指数基准：${benchmarkLabel}`;
    date.textContent = currentChartData.dates[safeIndex] || '-';
    netValue.textContent = formatCrosshairValue(currentChartData.values[safeIndex]);
    excessValue.textContent = formatCrosshairValue(excessSeries[safeIndex]);
    benchmarkValue.textContent = formatCrosshairValue(benchmarkSeries[safeIndex]);
    panel.classList.add('visible');
  }

  function showSelectionBox(payload, anchorX, anchorY) {
    const box = document.getElementById('selection-box');
    const wrap = document.getElementById('chart-wrap');
    if (!box || !wrap) return;

    box.innerHTML = `
      <p class="selection-title">框选区间</p>
      <div class="selection-row"><span class="selection-label">时间区间</span><span class="selection-value">${esc(payload.dateRange)}</span></div>
      <div class="selection-row"><span class="selection-label">净值范围</span><span class="selection-value">${esc(payload.valueRange)}</span></div>
      <div class="selection-row"><span class="selection-label">区间收益</span><span class="selection-value ${valueClass(payload.returnRate)}">${esc(pct(payload.returnRate))}</span></div>
      <div class="selection-row"><span class="selection-label">最大回撤</span><span class="selection-value">${esc(drawdownPct(Math.abs(payload.maxDrawdown)))}</span></div>`;
    box.classList.add('visible');

    const margin = 12;
    const maxLeft = wrap.clientWidth - box.offsetWidth - margin;
    const maxTop = wrap.clientHeight - box.offsetHeight - margin;
    const left = clamp(anchorX + 16, margin, Math.max(margin, maxLeft));
    const top = clamp(anchorY - 16, margin, Math.max(margin, maxTop));
    box.style.left = `${left}px`;
    box.style.top = `${top}px`;
  }

  function setChartCursor() {
    const dom = document.getElementById('chart-nv');
    if (dom) dom.style.cursor = 'crosshair';
    if (!nvChart) return;
    const zr = nvChart.getZr();
    if (zr && typeof zr.setCursorStyle === 'function') {
      zr.setCursorStyle('crosshair');
    }
  }

  function hideCrosshair() {
    const lineX = document.getElementById('crosshair-line-x');
    const lineY = document.getElementById('crosshair-line-y');
    if (lineX) lineX.classList.remove('visible');
    if (lineY) lineY.classList.remove('visible');
  }

  function updateCrosshair(x, y) {
    const wrap = document.getElementById('chart-wrap');
    const lineX = document.getElementById('crosshair-line-x');
    const lineY = document.getElementById('crosshair-line-y');
    if (!wrap || !lineX || !lineY) return;

    const safeX = clamp(x, 0, wrap.clientWidth);
    const safeY = clamp(y, 0, wrap.clientHeight);
    lineX.style.left = `${safeX}px`;
    lineY.style.top = `${safeY}px`;
    lineX.classList.add('visible');
    lineY.classList.add('visible');
  }

  function syncTooltipToIndex(index) {
    if (!nvChart || !currentChartData?.dates?.length || typeof nvChart.dispatchAction !== 'function') return;
    const safeIndex = clamp(index, 0, currentChartData.dates.length - 1);
    nvChart.dispatchAction({
      type: 'showTip',
      seriesIndex: 0,
      dataIndex: safeIndex,
    });
  }

  function syncCrosshairToPixel(x, y) {
    if (!currentChartData?.dates?.length) {
      hideCrosshair();
      hideCrosshairStats();
      return;
    }

    const wrap = document.getElementById('chart-wrap');
    const safeIndexDefault = focusDataIndex >= 0 ? focusDataIndex : currentChartData.dates.length - 1;
    updateCrosshair(x, y);
    if (!nvChart || typeof nvChart.convertFromPixel !== 'function' || !wrap) {
      updateCrosshairStats(safeIndexDefault);
      return;
    }

    const safeX = clamp(x, 0, wrap.clientWidth);
    const rawIndex = nvChart.convertFromPixel({ xAxisIndex: 0 }, safeX);
    const resolvedIndex = resolveDataIndex(rawIndex, currentChartData.dates);
    const focusIndex = resolvedIndex >= 0 ? resolvedIndex : safeIndexDefault;
    updateCrosshairStats(focusIndex);
    syncTooltipToIndex(focusIndex);
  }

  function selectionPixels(selection) {
    if (!nvChart || !currentChartData || typeof nvChart.convertToPixel !== 'function') {
      return null;
    }

    const startDate = currentChartData.dates[selection.startIndex];
    const endDate = currentChartData.dates[selection.endIndex];
    const leftRaw = Number(nvChart.convertToPixel({ xAxisIndex: 0 }, startDate));
    const rightRaw = Number(nvChart.convertToPixel({ xAxisIndex: 0 }, endDate));
    const topRaw = Number(nvChart.convertToPixel({ yAxisIndex: 0 }, selection.yMax));
    const bottomRaw = Number(nvChart.convertToPixel({ yAxisIndex: 0 }, selection.yMin));
    if (![leftRaw, rightRaw, topRaw, bottomRaw].every(Number.isFinite)) {
      return null;
    }

    const step = selection.endIndex > selection.startIndex
      ? Math.abs(rightRaw - leftRaw) / Math.max(1, selection.endIndex - selection.startIndex)
      : 16;
    const xPadding = Math.max(8, step / 2);
    return {
      left: leftRaw - xPadding,
      right: rightRaw + xPadding,
      top: topRaw,
      bottom: bottomRaw,
    };
  }

  function syncSelectionBand(selection) {
    const pixels = selectionPixels(selection);
    if (!pixels) {
      hideSelectionBand();
      return;
    }
    updateSelectionBand(pixels.left, pixels.top, pixels.right, pixels.bottom);
  }

  function resolveSelectionValueRange(startIndex, endIndex) {
    if (!currentChartData) return null;
    const slice = currentChartData.values
      .slice(startIndex, endIndex + 1)
      .map(Number)
      .filter(Number.isFinite);
    if (!slice.length) return null;

    let yMin = Math.min(...slice);
    let yMax = Math.max(...slice);
    const spread = yMax - yMin;
    const padding = spread > 0
      ? spread * 0.08
      : Math.max(Math.abs(yMax || 1) * 0.02, 0.01);
    yMin -= padding;
    yMax += padding;
    return { yMin, yMax };
  }

  function buildSelectionPayload(selection) {
    if (!currentChartData) return null;
    const sliceMetrics = computeSliceMetrics(currentChartData.values, selection.startIndex, selection.endIndex);
    if (!sliceMetrics) return null;
    return {
      dateRange: `${currentChartData.dates[selection.startIndex]} ~ ${currentChartData.dates[selection.endIndex]}`,
      valueRange: `${selection.yMin.toFixed(4)} ~ ${selection.yMax.toFixed(4)}`,
      returnRate: sliceMetrics.returnRate,
      maxDrawdown: sliceMetrics.maxDrawdown,
    };
  }

  function applySelectionState(selection, focusIndex = selection.endIndex) {
    const payload = buildSelectionPayload(selection);
    if (!payload) return;

    activeSelection = { ...selection };
    applySelectionMarkArea(selection);
    syncSelectionBand(selection);

    const pixels = selectionPixels(selection);
    const anchorX = pixels ? pixels.right : 24;
    const anchorY = pixels ? pixels.top : 24;
    showSelectionBox(payload, anchorX, anchorY);
    syncCrosshairToIndex(focusIndex);
  }

  function buildDefaultSelection() {
    if (!currentChartData || currentChartData.dates.length < 2) return null;

    const endIndex = currentChartData.dates.length - 1;
    const span = currentChartData.dates.length <= 12
      ? currentChartData.dates.length
      : Math.min(20, Math.max(8, Math.round(currentChartData.dates.length * 0.18)));
    const startIndex = Math.max(0, endIndex - span + 1);
    const valueRange = resolveSelectionValueRange(startIndex, endIndex);
    if (!valueRange) return null;
    return { startIndex, endIndex, ...valueRange };
  }

  function syncCrosshairToIndex(index) {
    const wrap = document.getElementById('chart-wrap');
    if (!currentChartData?.dates?.length) {
      hideCrosshair();
      hideCrosshairStats();
      return;
    }

    const safeIndex = clamp(index, 0, currentChartData.dates.length - 1);
    focusDataIndex = safeIndex;

    if (!nvChart || typeof nvChart.convertToPixel !== 'function') {
      if (wrap) {
        updateCrosshair(wrap.clientWidth / 2, wrap.clientHeight / 2);
      }
      return;
    }

    const x = Number(nvChart.convertToPixel({ xAxisIndex: 0 }, currentChartData.dates[safeIndex]));
    const y = Number(nvChart.convertToPixel({ yAxisIndex: 0 }, currentChartData.values[safeIndex]));
    if (Number.isFinite(x) && Number.isFinite(y)) {
      updateCrosshair(x, y);
    } else if (wrap) {
      updateCrosshair(wrap.clientWidth / 2, wrap.clientHeight / 2);
    }
    updateCrosshairStats(safeIndex);
    syncTooltipToIndex(safeIndex);
  }

  function showDefaultChartState() {
    if (!currentChartData?.dates?.length) {
      hideCrosshair();
      return;
    }

    const selection = buildDefaultSelection();
    if (selection) {
      applySelectionState(selection, selection.endIndex);
      return;
    }
    syncCrosshairToIndex(currentChartData.dates.length - 1);
  }

  function normalizeRangeValue(value) {
    if (value === 'all' || value == null || value === '' || value === 0) return 'all';
    const num = Number(value);
    return Number.isFinite(num) && num > 0 ? Math.round(num) : 'all';
  }

  function rangeButtonKey(value) {
    return normalizeRangeValue(value) === 'all' ? 'all' : String(normalizeRangeValue(value));
  }

  function setActiveRangeButtons(containerId, value) {
    const wrap = document.getElementById(containerId);
    if (!wrap) return;
    const target = rangeButtonKey(value);
    wrap.querySelectorAll('[data-range-value]').forEach(button => {
      button.classList.toggle('active', String(button.dataset.rangeValue || '') === target);
    });
  }

  function resolveRangeIndices(dates, value) {
    if (!Array.isArray(dates) || !dates.length) return null;
    const normalized = normalizeRangeValue(value);
    const endIndex = dates.length - 1;
    const startIndex = normalized === 'all'
      ? 0
      : Math.max(0, endIndex - normalized + 1);
    return { startIndex, endIndex };
  }

  function usesFixedDetailAxisRange(value) {
    const normalized = normalizeRangeValue(value);
    return normalized === 20 || normalized === 60;
  }

  function resolveDetailAxisRange(value) {
    if (!currentChartData?.dates?.length || !usesFixedDetailAxisRange(value)) return null;
    const range = resolveRangeIndices(currentChartData.dates, value);
    if (!range) return null;
    const slice = currentChartData.values
      .slice(range.startIndex, range.endIndex + 1)
      .map(Number)
      .filter(Number.isFinite);
    if (!slice.length) return null;
    return {
      min: Math.min(...slice) - 0.1,
      max: Math.max(...slice) + 0.1,
    };
  }

  function buildDetailYAxisOption(value) {
    const fixedRange = resolveDetailAxisRange(value);
    if (fixedRange) {
      return {
        min: fixedRange.min,
        max: fixedRange.max,
      };
    }
    return {
      min: axis => Math.min(0.8, Number(axis.min || 0.8)),
      max: null,
    };
  }

  function applyZoomRange(chart, dates, value, zoomIds) {
    if (!chart || !Array.isArray(dates) || !dates.length) return;
    const range = resolveRangeIndices(dates, value);
    if (!range) return;
    const startValue = dates[range.startIndex];
    const endValue = dates[range.endIndex];
    chart.setOption({
      dataZoom: [
        { id: zoomIds.inside, startValue, endValue },
        { id: zoomIds.slider, startValue, endValue },
      ],
    });
  }

  function buildSelectionForRange(value) {
    if (!currentChartData?.dates?.length) return null;
    const range = resolveRangeIndices(currentChartData.dates, value);
    if (!range) return null;
    const fixedRange = resolveDetailAxisRange(value);
    const valueRange = fixedRange
      ? { yMin: fixedRange.min, yMax: fixedRange.max }
      : resolveSelectionValueRange(range.startIndex, range.endIndex);
    if (!valueRange) return null;
    return { ...range, ...valueRange };
  }

  function setDetailRange(value) {
    detailRangeValue = normalizeRangeValue(value);
    setActiveRangeButtons('detail-range-controls', detailRangeValue);
    if (!nvChart || !currentChartData?.dates?.length) return;
    nvChart.setOption({ yAxis: buildDetailYAxisOption(detailRangeValue) });
    applyZoomRange(nvChart, currentChartData.dates, detailRangeValue, {
      inside: 'detail-zoom-inside',
      slider: 'detail-zoom-slider',
    });
    resetSelectionState();
    const fallbackIndex = focusDataIndex >= 0 ? focusDataIndex : currentChartData.dates.length - 1;
    syncCrosshairToIndex(fallbackIndex);
  }

  function setCompareRange(value) {
    compareRangeValue = normalizeRangeValue(value);
    setActiveRangeButtons('compare-range-controls', compareRangeValue);
    if (!currentCompareData?.dates?.length) return;
    applyZoomRange(compareNetChart, currentCompareData.dates, compareRangeValue, {
      inside: 'compare-net-zoom-inside',
      slider: 'compare-net-zoom-slider',
    });
    applyZoomRange(compareExcessChart, currentCompareData.dates, compareRangeValue, {
      inside: 'compare-excess-zoom-inside',
      slider: 'compare-excess-zoom-slider',
    });
  }

  function applySelectionMarkArea(selection) {
    if (!nvChart || !currentChartData) return;
    const dates = currentChartData.dates;
    nvChart.setOption({
      series: [{
        id: 'net-value-series',
        markArea: {
          silent: true,
          itemStyle: { color: 'rgba(37, 99, 235, 0.10)' },
          data: [[
            { xAxis: dates[selection.startIndex], yAxis: selection.yMax },
            { xAxis: dates[selection.endIndex], yAxis: selection.yMin },
          ]],
        },
      }],
    });
  }

  function clearTradeHighlights() {
    const wrap = document.getElementById('trades-wrap');
    if (tradeHighlightTimer) {
      clearTimeout(tradeHighlightTimer);
      tradeHighlightTimer = null;
    }
    if (!wrap) return;
    wrap.querySelectorAll('.trade-row-highlight').forEach(row => row.classList.remove('trade-row-highlight'));
  }

  function highlightTradeRows(rowIndexes) {
    const wrap = document.getElementById('trades-wrap');
    if (!wrap) return;
    clearTradeHighlights();
    const normalized = [...new Set((Array.isArray(rowIndexes) ? rowIndexes : [])
      .map(value => Number(value))
      .filter(Number.isInteger))];
    const rows = normalized
      .map(index => wrap.querySelector(`[data-trade-row="${index}"]`))
      .filter(Boolean);
    if (!rows.length) return;
    rows.forEach(row => row.classList.add('trade-row-highlight'));
    rows[0].scrollIntoView({ behavior: 'smooth', block: 'center' });
    tradeHighlightTimer = setTimeout(clearTradeHighlights, 2600);
  }

  function buildTradeMarkerTooltip(params) {
    const data = params?.data || {};
    const heading = data.kind === 'sell' ? '卖出信号' : '买入信号';
    const codes = Array.isArray(data.codes) && data.codes.length ? data.codes.join('、') : '未提供股票代码';
    return `
      <div style="font-weight:700;margin-bottom:4px">${heading}</div>
      <div>${esc(data.dateLabel || '')}</div>
      <div>${esc(codes)}</div>
    `;
  }

  function collectTradeMarkerData(records, columns, dateColumn, kind, dateIndexByKey) {
    const buckets = new Map();
    for (let rowIndex = 0; rowIndex < records.length; rowIndex += 1) {
      const row = records[rowIndex];
      const dateKey = signalDateKey(row?.[dateColumn]);
      const index = dateIndexByKey.get(dateKey);
      if (index == null) continue;
      const chartValue = Number(currentChartData?.values?.[index]);
      if (!Number.isFinite(chartValue)) continue;
      const code = String(row?.[columns.code] || '').trim();
      const name = columns.name ? String(row?.[columns.name] || '').trim() : '';
      if (!buckets.has(index)) {
        buckets.set(index, {
          index,
          rowIndexes: [],
          codes: [],
          dateLabel: currentChartData.dates[index],
        });
      }
      const bucket = buckets.get(index);
      bucket.rowIndexes.push(rowIndex);
      if (code) {
        bucket.codes.push(name ? `${code} ${name}` : code);
      }
    }

    return Array.from(buckets.values())
      .sort((a, b) => a.index - b.index)
      .map(bucket => ({
        value: [currentChartData.dates[bucket.index], currentChartData.values[bucket.index]],
        rowIndexes: bucket.rowIndexes,
        codes: bucket.codes.slice(0, 4),
        dateLabel: bucket.dateLabel,
        kind,
        symbolSize: 12 + Math.min(10, bucket.rowIndexes.length * 2),
      }));
  }

  function buildTradeMarkerSeries(tradesData) {
    const records = Array.isArray(tradesData?.records) ? tradesData.records : [];
    if (!records.length || !currentChartData?.dates?.length) return [];
    const columns = resolveTradeColumns(records, tradesData?.columns);
    if (!columns.code || (!columns.buyDate && !columns.sellDate)) return [];

    const dateIndexByKey = new Map(currentChartData.dates.map((date, index) => [signalDateKey(date), index]));
    const series = [];

    if (columns.buyDate) {
      const data = collectTradeMarkerData(records, columns, columns.buyDate, 'buy', dateIndexByKey);
      if (data.length) {
        series.push({
          id: 'trade-buy-markers',
          name: '买入点',
          type: 'scatter',
          data,
          symbol: 'triangle',
          symbolOffset: [0, -12],
          encode: { x: 0, y: 1 },
          itemStyle: {
            color: '#c2410c',
            borderColor: '#ffffff',
            borderWidth: 1.5,
          },
          emphasis: { scale: true },
          tooltip: { formatter: buildTradeMarkerTooltip },
          z: 6,
        });
      }
    }

    if (columns.sellDate) {
      const data = collectTradeMarkerData(records, columns, columns.sellDate, 'sell', dateIndexByKey);
      if (data.length) {
        series.push({
          id: 'trade-sell-markers',
          name: '卖出点',
          type: 'scatter',
          data,
          symbol: 'triangle',
          symbolRotate: 180,
          symbolOffset: [0, 12],
          encode: { x: 0, y: 1 },
          itemStyle: {
            color: '#15803d',
            borderColor: '#ffffff',
            borderWidth: 1.5,
          },
          emphasis: { scale: true },
          tooltip: { formatter: buildTradeMarkerTooltip },
          z: 6,
        });
      }
    }

    return series;
  }

  function attachTradeMarkerHandlers() {
    if (!nvChart || typeof nvChart.on !== 'function') return;
    if (typeof nvChart.off === 'function') {
      nvChart.off('click');
    }
    nvChart.on('click', params => {
      const seriesId = String(params?.seriesId || '');
      if (seriesId !== 'trade-buy-markers' && seriesId !== 'trade-sell-markers') return;
      highlightTradeRows(params?.data?.rowIndexes || []);
    });
  }

  function resetSelectionState() {
    activeSelection = null;
    hideSelectionBand();
    hideSelectionBox();
    dragState = null;
    if (!nvChart) return;
    nvChart.setOption({ series: [{ id: 'net-value-series', markArea: { data: [] } }] });
  }

  function clearSelection() {
    resetSelectionState();
    if (!currentChartData?.dates?.length) return;
    const fallbackIndex = focusDataIndex >= 0 ? focusDataIndex : currentChartData.dates.length - 1;
    syncCrosshairToIndex(fallbackIndex);
  }

  function attachSelectionHandlers() {
    if (!nvChart || !currentChartData) return;
    const zr = nvChart.getZr();

    zr.off('mousedown');
    zr.off('mousemove');
    zr.off('mouseup');
    zr.off('globalout');

    zr.on('mousedown', event => {
      const pointerEvent = event.event;
      if (pointerEvent && pointerEvent.button !== 0) return;
      if (!nvChart.containPixel({ gridIndex: 0 }, [event.offsetX, event.offsetY])) return;
      if (activeSelection) {
        resetSelectionState();
      }
      syncCrosshairToPixel(event.offsetX, event.offsetY);
      dragState = {
        startX: event.offsetX,
        startY: event.offsetY,
        currentX: event.offsetX,
        currentY: event.offsetY,
      };
      updateSelectionBand(event.offsetX, event.offsetY, event.offsetX, event.offsetY);
    });

    zr.on('mousemove', event => {
      if (nvChart.containPixel({ gridIndex: 0 }, [event.offsetX, event.offsetY])) {
        syncCrosshairToPixel(event.offsetX, event.offsetY);
      }
      if (!dragState) return;
      dragState.currentX = event.offsetX;
      dragState.currentY = event.offsetY;
      updateSelectionBand(dragState.startX, dragState.startY, dragState.currentX, dragState.currentY);
    });

    zr.on('mouseup', event => {
      if (!dragState || !currentChartData) return;
      const moved = Math.max(
        Math.abs(dragState.currentX - dragState.startX),
        Math.abs(dragState.currentY - dragState.startY),
      );
      if (moved < 6) {
        dragState = null;
        hideSelectionBand();
        if (activeSelection) {
          syncSelectionBand(activeSelection);
          syncCrosshairToIndex(activeSelection.endIndex);
          return;
        }
        return;
      }

      const leftPixel = Math.min(dragState.startX, dragState.currentX);
      const rightPixel = Math.max(dragState.startX, dragState.currentX);
      const topPixel = Math.min(dragState.startY, dragState.currentY);
      const bottomPixel = Math.max(dragState.startY, dragState.currentY);
      let startIndex = resolveDataIndex(nvChart.convertFromPixel({ xAxisIndex: 0 }, leftPixel), currentChartData.dates);
      let endIndex = resolveDataIndex(nvChart.convertFromPixel({ xAxisIndex: 0 }, rightPixel), currentChartData.dates);
      dragState = null;

      if (startIndex < 0 || endIndex < 0) return;
      startIndex = clamp(startIndex, 0, currentChartData.dates.length - 1);
      endIndex = clamp(endIndex, 0, currentChartData.dates.length - 1);
      if (endIndex <= startIndex) return;

      const yTopRaw = Number(nvChart.convertFromPixel({ yAxisIndex: 0 }, topPixel));
      const yBottomRaw = Number(nvChart.convertFromPixel({ yAxisIndex: 0 }, bottomPixel));
      if (!Number.isFinite(yTopRaw) || !Number.isFinite(yBottomRaw)) return;

      const yMin = Math.min(yTopRaw, yBottomRaw);
      const yMax = Math.max(yTopRaw, yBottomRaw);
      applySelectionState({ startIndex, endIndex, yMin, yMax }, endIndex);
    });

    zr.on('globalout', () => {
      if (!dragState) return;
      dragState = null;
      if (activeSelection) {
        syncSelectionBand(activeSelection);
        syncCrosshairToIndex(activeSelection.endIndex);
        return;
      }
      hideSelectionBand();
    });
  }

  function renderNetValueChart(entry, nvData) {
    const note = document.getElementById('chart-note');
    const dom = document.getElementById('chart-nv');
    if (!note || !dom) return;

    resetSelectionState();
    clearTradeHighlights();
    if (!nvData?.dates?.length || !nvData?.net_value?.length) {
      note.textContent = '暂无回测数据';
      dom.innerHTML = '<div class="empty">当前策略还没有可展示的净值曲线。</div>';
      currentChartData = null;
      return;
    }
    if (typeof echarts === 'undefined') {
      dom.innerHTML = '<div class="empty">图表库未加载成功。</div>';
      currentChartData = null;
      return;
    }

    const benchmarkSeries = Array.isArray(nvData?.benchmark_net_value) ? nvData.benchmark_net_value.map(Number) : [];
    const excessSeries = Array.isArray(nvData?.excess_net_value) ? nvData.excess_net_value.map(Number) : [];
    const hasBenchmark = benchmarkSeries.length === nvData.dates.length && benchmarkSeries.every(Number.isFinite);
    const hasExcess = excessSeries.length === nvData.dates.length && excessSeries.every(Number.isFinite);
    const benchmarkLabel = nvData?.benchmark_label || '创业板指 399006.SH';
    note.textContent = resolveDetailChartNote(entry, hasBenchmark, hasExcess, benchmarkLabel);

    disposeChart();
    currentChartData = {
      dates: nvData.dates,
      values: nvData.net_value.map(Number),
      benchmarkValues: hasBenchmark ? benchmarkSeries : [],
      excessValues: hasExcess ? excessSeries : [],
      benchmarkLabel,
    };
    const series = [{
      id: 'net-value-series',
      name: '策略净值',
      type: 'line',
      data: nvData.net_value,
      showSymbol: false,
      lineStyle: { width: 2, color: '#2563eb' },
      itemStyle: { color: '#2563eb' },
      areaStyle: { color: 'rgba(37, 99, 235, 0.08)' },
      markLine: {
        silent: true,
        symbol: 'none',
        lineStyle: { color: 'rgba(132, 148, 168, 0.5)', type: 'dashed' },
        label: { color: '#8494a8', formatter: '1.00' },
        data: [{ yAxis: 1 }],
      },
    }];
    if (hasBenchmark) {
      series.push({ id: 'benchmark-series', name: benchmarkLabel, type: 'line', data: benchmarkSeries, showSymbol: false, lineStyle: { width: 1.7, color: '#64748b' }, itemStyle: { color: '#64748b' } });
    }
    if (hasExcess) {
      series.push({ id: 'excess-series', name: '超额曲线', type: 'line', data: excessSeries, showSymbol: false, lineStyle: { width: 1.9, color: '#0f766e' }, itemStyle: { color: '#0f766e' } });
    }

    nvChart = echarts.init(dom);
    nvChart.setOption({
      animation: false,
      legend: (hasBenchmark || hasExcess) ? { top: 2, left: 56, itemWidth: 18, itemHeight: 2, textStyle: { color: '#586a80', fontSize: 12 } } : undefined,
      tooltip: {
        trigger: 'axis',
        triggerOn: 'mousemove|click',
        alwaysShowContent: true,
        backgroundColor: 'rgba(15, 23, 42, 0.88)',
        borderColor: 'rgba(148, 163, 184, 0.24)',
        textStyle: { color: '#e2e8f0' },
        axisPointer: { type: 'cross', snap: true, crossStyle: { color: 'rgba(148, 163, 184, 0.45)' } },
        valueFormatter: formatChartTooltipValue,
      },
      grid: { left: 56, right: 24, top: (hasBenchmark || hasExcess) ? 56 : 28, bottom: 48 },
      xAxis: { type: 'category', data: nvData.dates, boundaryGap: false, axisLabel: { color: '#8494a8', rotate: 28 }, axisLine: { lineStyle: { color: '#d9e2ec' } } },
      yAxis: {
        type: 'value',
        ...buildDetailYAxisOption(detailRangeValue),
        axisLabel: { color: '#8494a8', formatter: value => Number(value).toFixed(2) },
        splitLine: { lineStyle: { color: '#edf2f8' } },
      },
      dataZoom: [
        { id: 'detail-zoom-inside', type: 'inside' },
        { id: 'detail-zoom-slider', type: 'slider', height: 12, bottom: 14, borderColor: '#d9e2ec', fillerColor: 'rgba(37, 99, 235, 0.14)', backgroundColor: 'rgba(217, 226, 236, 0.28)', textStyle: { color: '#8494a8' } },
      ],
      series,
    });

    attachSelectionHandlers();
    setChartCursor();
    detailRangeValue = 'all';
    if (typeof requestAnimationFrame === 'function') {
      requestAnimationFrame(() => setDetailRange(detailRangeValue));
    } else {
      setTimeout(() => setDetailRange(detailRangeValue), 0);
    }
  }

  function renderTrades(tradesData) {
    const note = document.getElementById('trades-note');
    const wrap = document.getElementById('trades-wrap');
    if (!note || !wrap) return;
    clearTradeHighlights();
    currentTradesData = tradesData && typeof tradesData === 'object' ? tradesData : null;
    const executionRecords = Array.isArray(tradesData?.execution_records) ? tradesData.execution_records : [];
    const orderRecords = Array.isArray(tradesData?.order_records) ? tradesData.order_records : [];
    const summaryRecords = Array.isArray(tradesData?.records) ? tradesData.records : [];
    renderLedgerViewButtons(tradesData);
    if (!executionRecords.length && !summaryRecords.length && !orderRecords.length) {
      currentTradeColumns = [];
      note.textContent = '暂无交易记录';
      wrap.innerHTML = '<div class="empty">当前策略还没有交易记录。</div>';
      renderTradeFilterButtons('execution');
      return;
    }

    if (currentLedgerView === 'orders' && !orderRecords.length) {
      currentLedgerView = 'execution';
    }
    const view = normalizeLedgerView(currentLedgerView);
    tradeFilterValue = normalizeTradeFilterValue(tradeFilterValue, view);
    renderTradeFilterButtons(view);

    const records = view === 'orders'
      ? orderRecords
      : (executionRecords.length ? executionRecords : summaryRecords);
    const columns = view === 'orders'
      ? (
        Array.isArray(tradesData?.order_columns) && tradesData.order_columns.length
          ? tradesData.order_columns
          : (records[0] ? Object.keys(records[0]).filter(key => !String(key || '').startsWith('_')) : [])
      )
      : executionRecords.length
        ? (
          Array.isArray(tradesData?.execution_columns) && tradesData.execution_columns.length
            ? tradesData.execution_columns
            : Object.keys(records[0])
        )
        : (
          Array.isArray(tradesData?.columns) && tradesData.columns.length
            ? tradesData.columns
            : Object.keys(records[0])
        );
    const executionMeta = tradesData?.execution_meta && typeof tradesData.execution_meta === 'object'
      ? tradesData.execution_meta
      : null;
    const orderMeta = tradesData?.order_meta && typeof tradesData.order_meta === 'object'
      ? tradesData.order_meta
      : null;
    const filteredRecords = records.filter(row => tradeRecordMatchesFilter(row, tradeFilterValue, view));
    currentTradeColumns = columns;
    if (view === 'orders') {
      const filledCount = Number(orderMeta?.filled_count || 0);
      const rejectedCount = Number(orderMeta?.rejected_count || 0);
      const skippedCount = Number(orderMeta?.skipped_count || 0);
      const cancelledCount = Number(orderMeta?.cancelled_count || 0);
      const riskCount = Number(orderMeta?.risk_count || 0);
      const parts = [];
      if (filledCount > 0) parts.push(`${filledCount} 条已成交`);
      if (rejectedCount > 0) parts.push(`${rejectedCount} 条已拒绝`);
      if (skippedCount > 0) parts.push(`${skippedCount} 条已跳过`);
      if (cancelledCount > 0) parts.push(`${cancelledCount} 条已取消`);
      if (riskCount > 0) parts.push(`${riskCount} 条风控订单`);
      note.textContent = parts.length
        ? `${filteredRecords.length}/${records.length} 条订单（${parts.join(' + ')}）`
        : `${filteredRecords.length}/${records.length} 条订单`;
    } else if (executionRecords.length) {
      const fillCount = Number(executionMeta?.fill_count || 0);
      const riskCount = Number(executionMeta?.risk_count || 0);
      if (fillCount > 0 && riskCount > 0) {
        note.textContent = `${filteredRecords.length}/${records.length} 条逐笔记录（${fillCount} 条买卖 + ${riskCount} 条风控）`;
      } else if (fillCount > 0) {
        note.textContent = `${filteredRecords.length}/${records.length} 条逐笔买卖记录`;
      } else if (riskCount > 0) {
        note.textContent = `${filteredRecords.length}/${records.length} 条风控记录`;
      } else {
        note.textContent = `${filteredRecords.length}/${records.length} 条逐笔记录`;
      }
    } else {
      note.textContent = `${filteredRecords.length}/${records.length} 条记录`;
    }
    if (!filteredRecords.length) {
      wrap.innerHTML = `<div class="empty">当前筛选条件下没有匹配的${view === 'orders' ? '订单记录' : '交易记录'}。</div>`;
      return;
    }
    wrap.innerHTML = `
      <table>
        <thead><tr>${columns.map(col => `<th>${esc(col)}</th>`).join('')}</tr></thead>
        <tbody>${filteredRecords.map((row, rowIndex) => `<tr data-trade-row="${rowIndex}">${columns.map(col => renderTradeCell(col, row[col])).join('')}</tr>`).join('')}</tbody>
      </table>`;
  }

  function buildCompareCurves(entries, payloads) {
    const allDates = new Set();
    for (const payload of payloads) {
      for (const date of Array.isArray(payload?.dates) ? payload.dates : []) {
        allDates.add(date);
      }
    }
    const dates = Array.from(allDates).sort();
    const palette = ['#2563eb', '#0f766e', '#c2410c', '#7c3aed'];
    const netSeries = [];
    const excessSeries = [];
    const benchmarkLabels = new Set();

    entries.forEach((entry, index) => {
      const payload = payloads[index] || {};
      const title = entry.title || prettyName(entry.name);
      const color = palette[index % palette.length];
      const netMap = new Map();
      const excessMap = new Map();
      const benchmarkMap = new Map();
      const rawDates = Array.isArray(payload?.dates) ? payload.dates : [];
      const rawNet = Array.isArray(payload?.net_value) ? payload.net_value : [];
      const rawExcess = Array.isArray(payload?.excess_net_value) ? payload.excess_net_value : [];
      const rawBenchmark = Array.isArray(payload?.benchmark_net_value) ? payload.benchmark_net_value : [];

      rawDates.forEach((date, dateIndex) => {
        netMap.set(date, Number(rawNet[dateIndex]));
        excessMap.set(date, Number(rawExcess[dateIndex]));
        benchmarkMap.set(date, Number(rawBenchmark[dateIndex]));
      });

      if (payload?.benchmark_label) benchmarkLabels.add(String(payload.benchmark_label));
      netSeries.push({
        name: title,
        type: 'line',
        data: dates.map(date => netMap.has(date) ? netMap.get(date) : null),
        showSymbol: false,
        connectNulls: false,
        lineStyle: { width: 2, color },
        itemStyle: { color },
      });
      excessSeries.push({
        name: title,
        type: 'line',
        data: dates.map(date => excessMap.has(date) ? excessMap.get(date) : null),
        showSymbol: false,
        connectNulls: false,
        lineStyle: { width: 2, color },
        itemStyle: { color },
      });
    });

    return {
      dates,
      netSeries,
      excessSeries,
      benchmarkLabel: Array.from(benchmarkLabels).join(' / ') || '创业板指 399006.SH',
    };
  }

  function buildCompareChartOption(title, dates, series, zoomIds) {
    return {
      animation: false,
      legend: {
        type: 'scroll',
        top: 0,
        itemWidth: 18,
        itemHeight: 2,
        textStyle: { color: '#586a80', fontSize: 12 },
      },
      tooltip: {
        trigger: 'axis',
        backgroundColor: 'rgba(15, 23, 42, 0.88)',
        borderColor: 'rgba(148, 163, 184, 0.24)',
        textStyle: { color: '#e2e8f0' },
        axisPointer: { type: 'cross', snap: true, crossStyle: { color: 'rgba(148, 163, 184, 0.45)' } },
        valueFormatter: formatChartTooltipValue,
      },
      grid: { left: 56, right: 24, top: 50, bottom: 48 },
      xAxis: {
        type: 'category',
        data: dates,
        boundaryGap: false,
        axisLabel: { color: '#8494a8', rotate: 28 },
        axisLine: { lineStyle: { color: '#d9e2ec' } },
      },
      yAxis: {
        type: 'value',
        min: value => Math.min(0.8, Number(value.min || 0.8)),
        axisLabel: { color: '#8494a8', formatter: value => Number(value).toFixed(2) },
        splitLine: { lineStyle: { color: '#edf2f8' } },
      },
      dataZoom: [
        { id: zoomIds.inside, type: 'inside' },
        { id: zoomIds.slider, type: 'slider', height: 12, bottom: 14, borderColor: '#d9e2ec', fillerColor: 'rgba(37, 99, 235, 0.14)', backgroundColor: 'rgba(217, 226, 236, 0.28)', textStyle: { color: '#8494a8' } },
      ],
      series,
    };
  }

  function renderCompareCharts(curves) {
    const netDom = document.getElementById('compare-chart-net');
    const excessDom = document.getElementById('compare-chart-excess');
    const note = document.getElementById('compare-note');
    if (!netDom || !excessDom || !note) return;

    disposeCompareCharts();
    currentCompareData = curves;
    if (!curves?.dates?.length) {
      netDom.innerHTML = '<div class="empty">暂无可对比的净值数据。</div>';
      excessDom.innerHTML = '<div class="empty">暂无可对比的超额数据。</div>';
      note.textContent = '未加载到可用曲线。';
      return;
    }

    netDom.innerHTML = '';
    excessDom.innerHTML = '';
    compareNetChart = echarts.init(netDom);
    compareNetChart.setOption(buildCompareChartOption('净值对比', curves.dates, curves.netSeries, {
      inside: 'compare-net-zoom-inside',
      slider: 'compare-net-zoom-slider',
    }));

    const hasExcessData = curves.excessSeries.some(series => Array.isArray(series.data) && series.data.some(value => Number.isFinite(value)));
    if (hasExcessData) {
      compareExcessChart = echarts.init(excessDom);
      compareExcessChart.setOption(buildCompareChartOption('超额对比', curves.dates, curves.excessSeries, {
        inside: 'compare-excess-zoom-inside',
        slider: 'compare-excess-zoom-slider',
      }));
    } else {
      excessDom.innerHTML = '<div class="empty">当前选中策略缺少超额曲线数据。</div>';
      compareExcessChart = null;
    }

    note.textContent = `基准指数：${curves.benchmarkLabel}。快捷范围会同时作用于净值和超额图。`;
    compareRangeValue = 'all';
    if (typeof requestAnimationFrame === 'function') {
      requestAnimationFrame(() => setCompareRange(compareRangeValue));
    } else {
      setTimeout(() => setCompareRange(compareRangeValue), 0);
    }
  }

  async function renderComparePage(names) {
    compareToken += 1;
    const token = compareToken;
    const compare = compareView();
    if (!compare) return;

    showComparePage();
    disposeChart();
    disposeCompareCharts();

    const validEntries = normalizeNameList(names)
      .map(name => strategies.find(item => item.name === name))
      .filter(Boolean);
    if (validEntries.length < 2) {
      compare.innerHTML = buildMissingCompare(names);
      document.title = '策略对比';
      return;
    }

    compareSelection = new Set(validEntries.map(item => item.name));
    saveCompareSelection();
    compare.innerHTML = buildComparePageShell(validEntries);
    document.title = `${validEntries.map(item => item.title || prettyName(item.name)).join(' / ')} - 策略对比`;

    const payloadResults = await Promise.allSettled(
      validEntries.map(item => api(`/api/library/${encodeURIComponent(item.name)}/net_value`)),
    );
    if (token !== compareToken) return;

    const loadedEntries = [];
    const payloads = [];
    payloadResults.forEach((result, index) => {
      if (result.status !== 'fulfilled') return;
      const payload = result.value;
      const dates = Array.isArray(payload?.dates) ? payload.dates : [];
      const values = Array.isArray(payload?.net_value) ? payload.net_value : [];
      if (dates.length < 2 || dates.length !== values.length) return;
      if (!values.every(value => Number.isFinite(Number(value)))) return;
      loadedEntries.push(validEntries[index]);
      payloads.push(payload);
    });
    if (loadedEntries.length < 2) {
      compare.innerHTML = buildMissingCompare(names);
      document.title = '策略对比';
      return;
    }

    compareSelection = new Set(loadedEntries.map(item => item.name));
    saveCompareSelection();
    compare.innerHTML = buildComparePageShell(loadedEntries);
    document.title = `${loadedEntries.map(item => item.title || prettyName(item.name)).join(' / ')} - 策略对比`;
    renderCompareCharts(buildCompareCurves(loadedEntries, payloads));
  }

  function buildMissingDetail(name) {
    return `
      <div class="detail-page-shell">
        <div class="detail-page-nav"><a class="ghost-btn detail-back" href="/">返回策略卡片</a></div>
        <div class="empty detail-empty">未找到策略 ${esc(name)} 的详情数据。</div>
      </div>`;
  }

  async function renderDetailPage(name) {
    detailToken += 1;
    const token = detailToken;
    const detail = detailView();
    if (!detail) return;
    currentLedgerView = 'execution';
    tradeFilterValue = 'all';
    currentDailyHoldings = null;
    currentDailyHoldingsStatusMessage = '';
    holdingsCurrentView = 'stock';
    holdingsDisplayMode = 'simple';
    holdingsSearchValue = '';
    holdingsSlotFilterValue = 'all';
    holdingsDirectionFilterValue = 'all';

    showDetailPage();
    disposeChart();
    disposeCompareCharts();
    detail.innerHTML = '<div class="empty detail-empty">正在加载详情...</div>';

    const detailData = await api(`/api/library/${encodeURIComponent(name)}/detail`);
    const entry = mergeDetailEntry(detailData, detailData ? null : await loadCatalogEntry(name));
    if (token !== detailToken) return;
    if (!entry.name) {
      detail.innerHTML = buildMissingDetail(name);
      document.title = `策略详情 - ${name}`;
      return;
    }

    detail.innerHTML = buildDetailPageShell(entry);
    document.title = `${entry.title || prettyName(entry.name)} - 策略详情`;
    const [nvResult, tradesResult, holdingsResult] = await Promise.allSettled([
      api(`/api/library/${encodeURIComponent(name)}/net_value`),
      api(`/api/library/${encodeURIComponent(name)}/trades`),
      fetchHoldingsPayload(name),
    ]);
    if (token !== detailToken) return;

    const nvData = nvResult.status === 'fulfilled' ? nvResult.value : null;
    const tradesData = tradesResult.status === 'fulfilled' ? tradesResult.value : null;
    const holdingsPayload = holdingsResult.status === 'fulfilled'
      ? holdingsResult.value
      : { payload: null, statusMessage: '每日持仓缓存缺失或无效，请重新回测该策略以生成新版持仓缓存。' };

    const metrics = document.getElementById('detail-metrics');
    if (metrics) metrics.innerHTML = buildDetailMetrics(entry, nvData);
    renderLatestSignals(tradesData);
    renderTrades(tradesData);
    renderNetValueChart(entry, nvData);
    currentDailyHoldingsStatusMessage = String(holdingsPayload?.statusMessage || '').trim();
    renderDailyHoldings(holdingsPayload?.payload || null);
  }

  async function load() {
    restoreCompareSelection();
    restoreBacktestWindows();
    await refreshCatalog({ render: false });
    await refreshBacktestStatus();

    const compareNames = getCompareRouteNames();
    if (compareNames.length) {
      await renderComparePage(compareNames);
      return;
    }

    const detailName = getDetailRouteName();
    if (detailName) {
      await renderDetailPage(detailName);
      return;
    }
    showListPage();
    disposeChart();
    disposeCompareCharts();
    renderCards();
  }

  globalThis.buildCard = buildCard;
  globalThis.renderCards = renderCards;
  globalThis.handleCardKey = handleCardKey;
  globalThis.openDetail = openDetailPage;
  globalThis.toggleCompareSelection = toggleCompareSelection;
  globalThis.removeCompareSelection = removeCompareSelection;
  globalThis.clearCompareSelection = clearCompareSelection;
  globalThis.openComparePage = openComparePage;
  globalThis.updateBacktestDate = updateBacktestDate;
  globalThis.runSelectedStrategies = runSelectedStrategies;
  globalThis.runAllStrategies = runAllStrategies;
  globalThis.runSingleStrategy = runSingleStrategy;
  globalThis.closeDetail = closeDetail;
  globalThis.renderNetValueChart = renderNetValueChart;
  globalThis.renderTrades = renderTrades;
  globalThis.setTradeFilter = setTradeFilter;
  globalThis.setLedgerView = setLedgerView;
  globalThis.shiftHoldingsFocus = shiftHoldingsFocus;
  globalThis.setHoldingsFocusDate = setHoldingsFocusDate;
  globalThis.setHoldingsDisplayMode = setHoldingsDisplayMode;
  globalThis.setHoldingsCurrentView = setHoldingsCurrentView;
  globalThis.updateHoldingsSearch = updateHoldingsSearch;
  globalThis.setHoldingsSlotFilter = setHoldingsSlotFilter;
  globalThis.setHoldingsDirectionFilter = setHoldingsDirectionFilter;
  globalThis.clearHoldingsFilters = clearHoldingsFilters;
  globalThis.exportFocusedHoldings = exportFocusedHoldings;
  globalThis.clearSelection = clearSelection;
  globalThis.attachSelectionHandlers = attachSelectionHandlers;
  globalThis.setDetailRange = setDetailRange;
  globalThis.setCompareRange = setCompareRange;
  globalThis.load = load;
  window.addEventListener('resize', () => {
    setTimeout(() => {
      if (nvChart) {
        nvChart.resize();
        setChartCursor();
        if (activeSelection) {
          applySelectionState(activeSelection, activeSelection.endIndex);
        } else if (focusDataIndex >= 0) {
          syncCrosshairToIndex(focusDataIndex);
        }
      }
      if (compareNetChart) {
        compareNetChart.resize();
      }
      if (compareExcessChart) {
        compareExcessChart.resize();
      }
      if (currentCompareData?.dates?.length) {
        setCompareRange(compareRangeValue);
      }
    }, 0);
  });
}());

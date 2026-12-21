(() => {
  const CHATGPT_HOME = 'https://chatgpt.com';

  /**
   * 方法 1：全端通用书签一键自动化脚本
   * 支持 macOS / Windows / iOS / Android 浏览器同源执行
   */
  const BOOKMARKLET_SOURCE = [
    '(async()=>{',
    'const H="https://chatgpt.com";',
    'if(location.hostname!=="chatgpt.com"){',
    'alert("当前不在 ChatGPT 官网，即将自动跳转至 chatgpt.com。\\n进入官网后，再点一次书签即可一键导出 Session！");',
    'location.href=H;return;',
    '}',
    'try{',
    'const r=await fetch("/api/auth/session",{credentials:"include",cache:"no-store",headers:{Accept:"application/json"}});',
    'const t=(await r.text()).trim();',
    'let d=null;try{d=JSON.parse(t);}catch{}',
    'const ok=r.ok&&d&&typeof d==="object"&&!Array.isArray(d)&&Boolean(d.accessToken||(d.user&&(d.user.email||d.user.id||d.user.name)));',
    'if(!ok){alert("检测到您尚未登录 ChatGPT 官网，即将自动跳转至 chatgpt.com");location.href=H;return;}',
    'const n=new Date(),p=v=>String(v).padStart(2,"0");',
    'const fn=`chatgpt-session-${n.getFullYear()}${p(n.getMonth()+1)}${p(n.getDate())}-${p(n.getHours())}${p(n.getMinutes())}${p(n.getSeconds())}.txt`;',
    'const u=URL.createObjectURL(new Blob([t],{type:"text/plain;charset=utf-8"}));',
    'const a=document.createElement("a");a.href=u;a.download=fn;document.body.appendChild(a);a.click();a.remove();',
    'setTimeout(()=>URL.revokeObjectURL(u),1000);',
    'setTimeout(()=>alert("获取并导出成功！\\n\\nsession信息请勿轻易转发他人"),180);',
    '}catch(e){alert("获取 Session 失败，请刷新页面后重试："+(e&&e.message?e.message:e));}',
    '})();'
  ].join('');

  const BOOKMARKLET_HREF = `javascript:${encodeURIComponent(BOOKMARKLET_SOURCE)}`;

  const PLATFORMS = ['macos', 'windows', 'ios', 'android'];
  const PLATFORM_CONFIG = {
    macos: {
      label: 'macOS',
      mode: 'desktop',
      shortcut: '⌘ ⇧ B',
      dragLabel: '按住下方胶囊，直接拖到 Safari / Chrome 书签栏'
    },
    windows: {
      label: 'Windows',
      mode: 'desktop',
      shortcut: 'Ctrl + Shift + B',
      dragLabel: '按住下方胶囊，直接拖到 Chrome / Edge 书签栏'
    },
    ios: {
      label: 'iOS',
      mode: 'mobile'
    },
    android: {
      label: 'Android',
      mode: 'mobile'
    }
  };

  // DOM 引用
  const dynamicIsland = document.getElementById('dynamicIsland');
  const islandText = document.getElementById('islandText');
  const themeToggle = document.getElementById('themeToggle');
  const themeLabel = document.getElementById('themeLabel');

  const platformBar = document.getElementById('platformBar');
  const segThumb = document.getElementById('segThumb');
  const segButtons = Array.from(document.querySelectorAll('.seg-btn'));

  const methodsGrid = document.getElementById('methodsGrid');
  const method1Card = document.getElementById('method1Card');
  const method2Card = document.getElementById('method2Card');
  const desktopDragPanel = document.getElementById('desktopDragPanel');
  const dragTopLabel = document.getElementById('dragTopLabel');
  const bookmarkletLink = document.getElementById('bookmarkletLink');
  const shortcutKey = document.getElementById('shortcutKey');
  const copyScriptBtnDesktop = document.getElementById('copyScriptBtnDesktop');

  const manualInput = document.getElementById('manualInput');
  const pasteClipBtn = document.getElementById('pasteClipBtn');
  const clearInputBtn = document.getElementById('clearInputBtn');
  const manualStatus = document.getElementById('manualStatus');
  const manualExportBtn = document.getElementById('manualExportBtn');

  const noticeModal = document.getElementById('noticeModal');
  const modalFileName = document.getElementById('modalFileName');
  const shareFileBtn = document.getElementById('shareFileBtn');
  const closeModalBtn = document.getElementById('closeModalBtn');

  let currentPlatform = detectPlatform();
  let islandTimer = null;
  let redirectTimer = null;
  let lastExportFile = null;

  function detectPlatform() {
    const ua = navigator.userAgent || '';
    const platform = navigator.platform || '';
    if (/iPhone|iPad|iPod/i.test(ua) || (platform === 'MacIntel' && navigator.maxTouchPoints > 1)) {
      return 'ios';
    }
    if (/Android/i.test(ua)) {
      return 'android';
    }
    if (/Win/i.test(platform) || /Windows/i.test(ua)) {
      return 'windows';
    }
    return 'macos';
  }

  // 顶部灵动岛反馈
  function notifyIsland(text, tone = 'default', durationMs = 2800) {
    if (islandTimer) {
      clearTimeout(islandTimer);
      islandTimer = null;
    }
    dynamicIsland.dataset.tone = tone;
    islandText.textContent = text;
    dynamicIsland.classList.remove('pulse');
    void dynamicIsland.offsetWidth;
    dynamicIsland.classList.add('pulse');

    if (durationMs > 0) {
      islandTimer = setTimeout(() => {
        dynamicIsland.classList.remove('pulse');
        dynamicIsland.dataset.tone = 'default';
        islandText.textContent = `${PLATFORM_CONFIG[currentPlatform].label} · 纯本地运行`;
      }, durationMs);
    }
  }

  // 主题切换（浅色 / Apple 发布会黑）
  const savedTheme = localStorage.getItem('gpt-session-theme');
  const prefersDark = window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches;
  const themeMeta = document.querySelector('meta[name="theme-color"]');

  function applyTheme(theme, announce = false) {
    document.documentElement.setAttribute('data-theme', theme);
    localStorage.setItem('gpt-session-theme', theme);
    themeLabel.textContent = theme === 'dark' ? '浅色外观' : '深色外观';
    if (themeMeta) {
      themeMeta.setAttribute('content', theme === 'dark' ? '#000000' : '#fbfbfd');
    }
    if (announce) {
      notifyIsland(theme === 'dark' ? '已切换至深色外观' : '已切换至浅色外观', 'default', 1800);
    }
  }

  applyTheme(savedTheme || (prefersDark ? 'dark' : 'light'));
  themeToggle.addEventListener('click', () => {
    const next = document.documentElement.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
    applyTheme(next, true);
  });

  // 四端液态玻璃分段栏：支持点击切换 + 按住平滑拖拽 + 速度弹性拉伸 + 橡皮筋边缘阻尼
  const BAR_PADDING = 5;
  let glideTimer = null;

  function getTrackMetrics() {
    const rect = platformBar.getBoundingClientRect();
    const innerWidth = Math.max(rect.width - BAR_PADDING * 2, 1);
    const slotWidth = innerWidth / PLATFORMS.length;
    const maxOffset = slotWidth * (PLATFORMS.length - 1);
    return { rect, innerWidth, slotWidth, maxOffset };
  }

  function updateSelectedVisual(idx) {
    segButtons.forEach((btn, i) => {
      btn.setAttribute('aria-selected', String(i === idx));
    });
  }

  function moveThumbToIndex(idx, withGlide = false) {
    const { slotWidth } = getTrackMetrics();
    const targetX = idx * slotWidth;
    segThumb.style.setProperty('--glint-x', '50%');

    if (withGlide) {
      if (glideTimer) clearTimeout(glideTimer);
      platformBar.classList.add('is-gliding');
      segThumb.style.transform = `translate3d(${targetX}px, 0, 0) scale(1.06, 1.09)`;
      glideTimer = setTimeout(() => {
        segThumb.style.transform = `translate3d(${targetX}px, 0, 0) scale(1, 1)`;
        platformBar.classList.remove('is-gliding');
      }, 170);
    } else {
      segThumb.style.transform = `translate3d(${targetX}px, 0, 0) scale(1, 1)`;
    }
  }

  // 首屏入场动画结束后清理 .reveal，避免 forwards 锁定 transform/opacity
  document.querySelectorAll('.reveal').forEach((el) => {
    el.addEventListener('animationend', () => el.classList.remove('reveal'), { once: true });
  });

  const prefersReducedMotion =
    window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const isStackedViewport = () => window.matchMedia('(max-width: 840px)').matches;

  let settleTimer = null;
  let cachedCenterShift = 0;

  // 预计算方法 2 从右栏滑到正中央所需的精确水平像素偏移（纯 GPU translate3d，零重排）
  function measureCenterShift() {
    if (isStackedViewport()) {
      cachedCenterShift = 0;
      return;
    }
    const gridW = methodsGrid.clientWidth;
    const cardW = method2Card.offsetWidth;
    const targetLeft = (gridW - cardW) / 2;
    cachedCenterShift = targetLeft - method2Card.offsetLeft;
  }

  /**
   * 按连续进度 progress ∈ [0, 1] 驱动卡片：
   *   0 = 桌面双卡（方法 1 + 方法 2）
   *   1 = 移动单卡（方法 1 渐隐收起，方法 2 精准居中）
   */
  function applyCardMorph(progress, animate) {
    const p = Math.max(0, Math.min(1, progress));
    method1Card.classList.remove('reveal');
    method2Card.classList.remove('reveal');

    if (settleTimer) {
      clearTimeout(settleTimer);
      settleTimer = null;
    }

    if (isStackedViewport()) {
      methodsGrid.classList.remove('is-settling');
      method2Card.style.transform = '';
      method1Card.style.transform = '';
      method1Card.style.opacity = '';
      const hideM1 = p >= 0.5;
      method1Card.classList.toggle('is-mobile-collapsed', hideM1);
      method1Card.classList.toggle('is-inactive', hideM1);
      return;
    }

    method1Card.classList.remove('is-mobile-collapsed');

    if (animate && !prefersReducedMotion) {
      methodsGrid.classList.add('is-settling');
    } else {
      methodsGrid.classList.remove('is-settling');
    }

    // 动画或实时拖拽期间先保持可见以便流畅渐隐/浮现
    if (p < 0.999) {
      method1Card.classList.remove('is-inactive');
    }

    const m1Opacity = Math.max(0, 1 - p * 1.15);
    const m1Scale = 1 - p * 0.055;
    const m1ShiftX = -p * 26;
    const m2ShiftX = cachedCenterShift * p;

    method1Card.style.opacity = m1Opacity.toFixed(3);
    method1Card.style.transform = `translate3d(${m1ShiftX.toFixed(1)}px, 0, 0) scale(${m1Scale.toFixed(4)})`;
    method2Card.style.transform = `translate3d(${m2ShiftX.toFixed(1)}px, 0, 0)`;

    if (p >= 0.999) {
      if (animate && !prefersReducedMotion) {
        settleTimer = setTimeout(() => {
          method1Card.classList.add('is-inactive');
          methodsGrid.classList.remove('is-settling');
        }, 330);
      } else {
        method1Card.classList.add('is-inactive');
      }
    } else if (animate && !prefersReducedMotion) {
      settleTimer = setTimeout(() => {
        methodsGrid.classList.remove('is-settling');
      }, 330);
    }
  }

  function applyDesktopCopy(cfg) {
    if (cfg.mode !== 'desktop') return;
    if (shortcutKey.textContent !== cfg.shortcut) shortcutKey.textContent = cfg.shortcut;
    if (dragTopLabel.textContent !== cfg.dragLabel) dragTopLabel.textContent = cfg.dragLabel;
  }

  function setPlatform(platformKey, announce = false, withGlide = false) {
    const idx = PLATFORMS.indexOf(platformKey);
    if (idx === -1) return;
    const changed = currentPlatform !== platformKey;
    currentPlatform = platformKey;
    const cfg = PLATFORM_CONFIG[platformKey];

    updateSelectedVisual(idx);
    moveThumbToIndex(idx, withGlide && changed);
    applyDesktopCopy(cfg);
    applyCardMorph(cfg.mode === 'mobile' ? 1 : 0, announce);

    if (announce && changed) {
      notifyIsland(`已切换至 ${cfg.label} 指引`, 'default', 1800);
    } else if (!announce) {
      islandText.textContent = `${cfg.label} · 纯本地运行`;
    }
  }

  // 指针拖拽引擎（rAF 合帧 + 1:1 实时卡片联动，锁满高刷帧率）
  let dragState = null;
  let rafId = null;
  let pendingPointer = null;

  platformBar.addEventListener('dragstart', (e) => e.preventDefault());

  function commitDrag(state, useVelocity = false) {
    if (!state) return;
    dragState = null;
    pendingPointer = null;
    if (rafId) {
      cancelAnimationFrame(rafId);
      rafId = null;
    }

    try {
      if (platformBar.hasPointerCapture(state.pointerId)) {
        platformBar.releasePointerCapture(state.pointerId);
      }
    } catch {
      // 忽略已释放的 pointer capture
    }
    platformBar.classList.remove('is-dragging');

    const { rect, slotWidth } = state.metrics;
    if (!state.dragging) {
      const localX = state.lastX - rect.left - BAR_PADDING;
      const clickedIdx = Math.max(0, Math.min(PLATFORMS.length - 1, Math.floor(localX / slotWidth)));
      setPlatform(PLATFORMS[clickedIdx], true, true);
      return;
    }

    const basePos = useVelocity ? state.currentX + state.vx * 45 : state.currentX;
    const targetIdx = Math.max(0, Math.min(PLATFORMS.length - 1, Math.round(basePos / slotWidth)));
    setPlatform(PLATFORMS[targetIdx], true, false);
  }

  function renderDragFrame() {
    rafId = null;
    if (!dragState || !pendingPointer) return;

    const e = pendingPointer;
    pendingPointer = null;

    const now = performance.now();
    const dt = Math.max(now - dragState.lastTime, 4);
    const instantVx = (e.clientX - dragState.lastX) / dt;
    dragState.vx = dragState.vx * 0.55 + instantVx * 0.45;
    dragState.lastX = e.clientX;
    dragState.lastTime = now;

    const { rect, slotWidth, maxOffset } = dragState.metrics;
    const rawX = e.clientX - rect.left - BAR_PADDING - dragState.grabOffset;

    let clampedX = rawX;
    if (rawX < 0) {
      clampedX = Math.max(-4, rawX * 0.12);
    } else if (rawX > maxOffset) {
      clampedX = Math.min(maxOffset + 4, maxOffset + (rawX - maxOffset) * 0.12);
    }
    dragState.currentX = clampedX;

    // 1. 滑块实时液态位移
    const speed = Math.min(Math.abs(dragState.vx), 1.6);
    const scaleX = (1.05 + speed * 0.06).toFixed(3);
    const scaleY = (1.08 - speed * 0.035).toFixed(3);
    const glintPct = Math.max(15, Math.min(85, 50 + dragState.vx * 24));

    segThumb.style.setProperty('--glint-x', `${glintPct.toFixed(1)}%`);
    segThumb.style.transform = `translate3d(${clampedX.toFixed(1)}px, 0, 0) scale(${scaleX}, ${scaleY})`;

    // 2. 实时同步高亮页签 + macOS/Windows 文案即时更新
    const floatIdx = clampedX / slotWidth;
    const hoverIdx = Math.max(0, Math.min(PLATFORMS.length - 1, Math.round(floatIdx)));
    if (hoverIdx !== dragState.activeIdx) {
      dragState.activeIdx = hoverIdx;
      updateSelectedVisual(hoverIdx);
      applyDesktopCopy(PLATFORM_CONFIG[PLATFORMS[hoverIdx]]);
    }

    // 3. 桌面端 1:1 实时卡片联动：滑块在 Windows(1) -> iOS(2) 之间移动时，下方卡片同步实时变形居中
    if (!isStackedViewport()) {
      const morphProgress = Math.max(0, Math.min(1, floatIdx - 1));
      applyCardMorph(morphProgress, false);
    }
  }

  platformBar.addEventListener('pointerdown', (e) => {
    if (e.button !== 0 && e.pointerType === 'mouse') return;
    if (glideTimer) {
      clearTimeout(glideTimer);
      platformBar.classList.remove('is-gliding');
    }

    measureCenterShift();
    const metrics = getTrackMetrics();
    const curIdx = PLATFORMS.indexOf(currentPlatform);
    const localX = e.clientX - metrics.rect.left - BAR_PADDING;
    const thumbLeft = curIdx * metrics.slotWidth;
    const onThumb = localX >= thumbLeft && localX <= thumbLeft + metrics.slotWidth;

    try {
      platformBar.setPointerCapture(e.pointerId);
    } catch {
      // 某些移动浏览器不支持 pointer capture 时依赖 window 监听兜底
    }

    dragState = {
      pointerId: e.pointerId,
      startX: e.clientX,
      lastX: e.clientX,
      lastTime: performance.now(),
      vx: 0,
      grabOffset: onThumb ? localX - thumbLeft : metrics.slotWidth / 2,
      currentX: thumbLeft,
      dragging: false,
      activeIdx: curIdx,
      metrics
    };

    if (onThumb) {
      platformBar.classList.add('is-dragging');
      segThumb.style.transform = `translate3d(${thumbLeft}px, 0, 0) scale(1.05, 1.08)`;
    }
  });

  function handlePointerMove(e) {
    if (!dragState || e.pointerId !== dragState.pointerId) return;

    if (e.pointerType === 'mouse' && (e.buttons & 1) === 0) {
      commitDrag(dragState, false);
      return;
    }

    const dxTotal = e.clientX - dragState.startX;
    if (!dragState.dragging && Math.abs(dxTotal) > 3) {
      dragState.dragging = true;
      platformBar.classList.add('is-dragging');
      methodsGrid.classList.remove('is-settling');
    }
    if (!dragState.dragging) return;

    pendingPointer = e;
    if (!rafId) {
      rafId = requestAnimationFrame(renderDragFrame);
    }
  }

  function handlePointerEnd(e) {
    if (!dragState || e.pointerId !== dragState.pointerId) return;
    dragState.lastX = e.clientX;
    commitDrag(dragState, true);
  }

  window.addEventListener('pointermove', handlePointerMove, { passive: true });
  window.addEventListener('pointerup', handlePointerEnd);
  window.addEventListener('pointercancel', handlePointerEnd);
  platformBar.addEventListener('lostpointercapture', () => {
    if (dragState) commitDrag(dragState, false);
  });
  window.addEventListener('blur', () => {
    if (dragState) commitDrag(dragState, false);
  });

  // 键盘无障碍左右切换支持
  segButtons.forEach((btn, idx) => {
    btn.addEventListener('keydown', (e) => {
      if (e.key === 'ArrowRight') {
        e.preventDefault();
        const next = (idx + 1) % PLATFORMS.length;
        setPlatform(PLATFORMS[next], true, true);
        segButtons[next].focus();
      } else if (e.key === 'ArrowLeft') {
        e.preventDefault();
        const prev = (idx - 1 + PLATFORMS.length) % PLATFORMS.length;
        setPlatform(PLATFORMS[prev], true, true);
        segButtons[prev].focus();
      } else if (e.key === 'Enter' || e.key === ' ') {
        e.preventDefault();
        setPlatform(PLATFORMS[idx], true, true);
      }
    });
  });

  window.addEventListener('resize', () => {
    measureCenterShift();
    moveThumbToIndex(PLATFORMS.indexOf(currentPlatform), false);
    applyCardMorph(PLATFORM_CONFIG[currentPlatform].mode === 'mobile' ? 1 : 0, false);
  });

  measureCenterShift();
  setPlatform(currentPlatform, false, false);
  requestAnimationFrame(() => {
    measureCenterShift();
    moveThumbToIndex(PLATFORMS.indexOf(currentPlatform), false);
    applyCardMorph(PLATFORM_CONFIG[currentPlatform].mode === 'mobile' ? 1 : 0, false);
  });

  // 桌面端卡片镜面微光跟随
  const supportsHover = window.matchMedia && window.matchMedia('(hover: hover)').matches;
  if (supportsHover) {
    document.querySelectorAll('.card-spotlight').forEach((card) => {
      card.addEventListener('pointermove', (e) => {
        const rect = card.getBoundingClientRect();
        card.style.setProperty('--mx', `${e.clientX - rect.left}px`);
        card.style.setProperty('--my', `${e.clientY - rect.top}px`);
      });
    });
  }

  // 方法 1：书签脚本绑定与拖拽交互
  bookmarkletLink.setAttribute('href', BOOKMARKLET_HREF);

  bookmarkletLink.addEventListener('dragstart', () => {
    desktopDragPanel.classList.add('dragging');
    dragTopLabel.textContent = '继续向上拖，松手放入书签栏';
    notifyIsland('松手即可放入浏览器书签栏', 'default', 2400);
  });

  bookmarkletLink.addEventListener('dragend', () => {
    desktopDragPanel.classList.remove('dragging');
    dragTopLabel.textContent = PLATFORM_CONFIG[currentPlatform].dragLabel;
  });

  bookmarkletLink.addEventListener('click', (event) => {
    event.preventDefault();
    notifyIsland('请按住胶囊直接「拖拽」到浏览器书签栏', 'warn', 3200);
  });

  async function copyBookmarkletCode() {
    try {
      await navigator.clipboard.writeText(BOOKMARKLET_HREF);
      notifyIsland('已复制书签代码，粘贴到书签网址即可', 'ok', 3200);
    } catch {
      window.prompt('请手动复制以下书签脚本代码：', BOOKMARKLET_HREF);
    }
  }

  copyScriptBtnDesktop.addEventListener('click', copyBookmarkletCode);

  // 方法 2：实时解析、剪贴板粘贴与导出
  function clearRedirectTimer() {
    if (redirectTimer) {
      clearInterval(redirectTimer);
      redirectTimer = null;
    }
  }

  function parseSessionPayload(raw) {
    const trimmed = (raw || '').trim();
    if (!trimmed) return { state: 'empty' };

    let data;
    try {
      data = JSON.parse(trimmed);
    } catch {
      return { state: 'invalid_json' };
    }

    if (!data || typeof data !== 'object' || Array.isArray(data)) {
      return { state: 'not_logged_in' };
    }

    const hasUser = Boolean(data.user && (data.user.email || data.user.id || data.user.name));
    const hasToken = Boolean(data.accessToken);
    if (!hasUser && !hasToken) {
      return { state: 'not_logged_in' };
    }

    return {
      state: 'logged_in',
      raw: trimmed,
      email: data.user?.email || data.user?.name || ''
    };
  }

  function showLiveStatus(kind, text, withCancel = false) {
    manualStatus.className = `live-status ${kind}`;
    manualStatus.textContent = '';

    const span = document.createElement('span');
    span.textContent = text;
    manualStatus.appendChild(span);

    if (withCancel) {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'inline-cancel';
      btn.textContent = '取消';
      btn.addEventListener('click', () => {
        clearRedirectTimer();
        showLiveStatus('warn', '已取消自动跳转，请登录后再试。');
        notifyIsland('已取消自动跳转', 'default', 2000);
      });
      manualStatus.appendChild(btn);
    }

    manualStatus.classList.remove('hidden');
  }

  function startNotLoggedInRedirect() {
    clearRedirectTimer();
    let sec = 3;
    const render = () => {
      showLiveStatus('warn', `未登录 ChatGPT 官网，${sec} 秒后自动跳转 chatgpt.com`, true);
      notifyIsland(`未登录官网 · ${sec} 秒后跳转 chatgpt.com`, 'warn', 0);
    };
    render();

    redirectTimer = setInterval(() => {
      sec -= 1;
      if (sec <= 0) {
        clearRedirectTimer();
        window.location.href = CHATGPT_HOME;
      } else {
        render();
      }
    }, 1000);
  }

  function updateInputPreview() {
    clearRedirectTimer();
    const val = manualInput.value;
    clearInputBtn.classList.toggle('hidden', !val.trim());

    const res = parseSessionPayload(val);
    if (res.state === 'empty') {
      manualStatus.classList.add('hidden');
      return;
    }
    if (res.state === 'logged_in') {
      const msg = res.email
        ? `已识别有效 Session（${res.email}），可立即导出`
        : '已识别有效 Session，点击下方按钮即可导出';
      showLiveStatus('ok', msg);
      notifyIsland('已检测到有效 Session', 'ok', 2200);
      return;
    }
    if (res.state === 'not_logged_in') {
      showLiveStatus('warn', '内容显示尚未登录（{}），点击下方按钮或前往登录');
      notifyIsland('检测到未登录状态', 'warn', 2200);
      return;
    }
    showLiveStatus('warn', '内容不是完整的 JSON，请确认已全选复制接口页内容');
  }

  manualInput.addEventListener('input', updateInputPreview);

  pasteClipBtn.addEventListener('click', async () => {
    try {
      if (!navigator.clipboard || !navigator.clipboard.readText) {
        throw new Error('unsupported');
      }
      const text = await navigator.clipboard.readText();
      if (!text) {
        notifyIsland('剪贴板为空，请先复制 Session 内容', 'warn', 2600);
        return;
      }
      manualInput.value = text;
      updateInputPreview();
    } catch {
      manualInput.focus();
      notifyIsland('浏览器限制读取剪贴板，请在输入框内手动粘贴', 'warn', 3000);
    }
  });

  clearInputBtn.addEventListener('click', () => {
    clearRedirectTimer();
    manualInput.value = '';
    clearInputBtn.classList.add('hidden');
    manualStatus.classList.add('hidden');
    manualInput.focus();
  });

  function formatTimestamp(date) {
    const pad = (n) => String(n).padStart(2, '0');
    return `${date.getFullYear()}${pad(date.getMonth() + 1)}${pad(date.getDate())}-${pad(date.getHours())}${pad(date.getMinutes())}${pad(date.getSeconds())}`;
  }

  function createSessionFile(rawText) {
    const fileName = `chatgpt-session-${formatTimestamp(new Date())}.txt`;
    const blob = new Blob([rawText], { type: 'text/plain;charset=utf-8' });
    let file = null;
    try {
      file = new File([blob], fileName, { type: 'text/plain;charset=utf-8' });
    } catch {
      file = null;
    }
    return { fileName, blob, file };
  }

  function triggerDownload(fileName, blob) {
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = fileName;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1200);
  }

  manualExportBtn.addEventListener('click', () => {
    clearRedirectTimer();
    const res = parseSessionPayload(manualInput.value);

    if (res.state === 'empty') {
      showLiveStatus('warn', '请先打开 Session 页面并复制全部内容粘贴到这里。');
      manualInput.focus();
      notifyIsland('请先粘贴 Session 内容', 'warn', 2400);
      return;
    }

    if (res.state === 'invalid_json') {
      showLiveStatus('warn', '内容不是有效的 JSON，请确认已完整复制 https://chatgpt.com/api/auth/session 页面内容。');
      notifyIsland('JSON 格式无效，请重新复制', 'warn', 2600);
      return;
    }

    if (res.state === 'not_logged_in') {
      startNotLoggedInRedirect();
      return;
    }

    const { fileName, blob, file } = createSessionFile(res.raw);
    lastExportFile = file;
    triggerDownload(fileName, blob);

    const canNativeShare = Boolean(
      file &&
      navigator.canShare &&
      navigator.canShare({ files: [file] }) &&
      (currentPlatform === 'ios' || currentPlatform === 'android')
    );
    shareFileBtn.classList.toggle('hidden', !canNativeShare);

    modalFileName.textContent = fileName;
    noticeModal.classList.remove('hidden');
    notifyIsland('导出成功 · session信息请勿轻易转发他人', 'ok', 4500);
  });

  shareFileBtn.addEventListener('click', async () => {
    if (!lastExportFile || !navigator.share) return;
    try {
      await navigator.share({
        title: 'ChatGPT Session',
        files: [lastExportFile]
      });
    } catch {
      // 用户取消分享时静默忽略
    }
  });

  closeModalBtn.addEventListener('click', () => {
    noticeModal.classList.add('hidden');
  });
  noticeModal.addEventListener('click', (e) => {
    if (e.target === noticeModal) {
      noticeModal.classList.add('hidden');
    }
  });
})();

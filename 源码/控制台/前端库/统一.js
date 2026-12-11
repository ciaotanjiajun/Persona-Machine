/* 统一前端层 | 本项目自带的一份（内联进自己的页面；两个控制台各有一份独立副本，互不依赖）
 *
 * 这一层只做「跟页面内容无关、两个控制台必须一致」的事：
 *   1. 版本化状态 + 跨标签页/多屏广播（BroadcastChannel，兜底 storage 事件）
 *   2. 展示选项持久化（视图密度、日志/事件展示项、条数、筛选…刷新后沿用）
 *   3. M3E 动效两档：标准档 / 表现力档，兼容系统「减弱动效」
 *   4. 莫奈取色：默认开启、预设种子、自定义色、一键恢复默认
 *   5. 多行输入自适应高度（先重置再读实际高度，带最大高度上限，超出内部滚动）
 *   6. 人格优先上下文（当前人格 + 平台二级筛选，单一真值；别处改的只跟着走不回声）
 *   7. 跨端同步：两个控制台在**不同端口**（浏览器按源隔离），共用的那一份落在
 *      `$XDG_STATE_HOME/persona/两端状态.json`，本端只轮询自己的服务，不发跨域请求
 *   8. 提示条 / 确认框的兜底实现（页面自己有 #toast / #ask 时优先复用，绝不用原生弹窗）
 *
 * 怎么进页面：改完这个文件跑一次
 *   python3 本项目的 同步统一.py
 * 它会把内容写进两个 index.html 里「统一前端层：开始 … 结束」那一段。
 * 两个工程的页面仍然各自独立，只共用这一个源。
 * 页面里通过 window.统一 取用；本文件不依赖框架、不主动改 DOM 结构，
 * 只在自己被调用时动手。唯一会发请求的是跨端那一跳（`/api/同步`，同源、几字节）。
 *
 * 注意：本文件会被原样内联进 <script> 里，注释和字符串里都别再出现结束标签的字面量。
 */
(function () {
  'use strict';
  if (window.统一) return;

  /* ============================================================
     0 | 基础
     ============================================================ */

  // 每个控制台一份独立的偏好命名空间：同一浏览器同时开两个控制台时互不覆盖。
  const 域 = (location.port || '0') + '-' + (location.pathname || '/').replace(/[^\w]/g, '');
  const 前缀 = '统一:' + 域 + ':';
  const 本页 = Math.random().toString(36).slice(2, 8);   // 用来忽略自己发的广播

  const 听 = [];                        // 本地订阅者 [{ 事件, 回调, 一次 }]
  let 通道 = null;
  try {
    if (typeof BroadcastChannel === 'function') 通道 = new BroadcastChannel('统一:' + 域);
  } catch (e) { 通道 = null; }
  if (通道) {
    通道.onmessage = function (e) { 收报(e.data); };
  } else {
    // 兜底：storage 事件（同源标签页之间也能通，只是没有 BroadcastChannel 快）
    window.addEventListener('storage', function (e) {
      if (!e.key || e.key.indexOf(前缀 + '报:') !== 0) return;
      try { 收报(JSON.parse(e.newValue)); } catch (err) { /* 坏包丢掉 */ }
    });
  }

  function 收报(包) {
    if (!包 || 包.自 === 本页) return;
    发本地(包.事件, 包.数据, 包.自);
  }

  function 发本地(事件, 数据, 来自) {
    听.slice().forEach(function (订) {
      if (订.事件 !== '*' && 订.事件 !== 事件) return;
      try { 订.回调(数据, { 事件: 事件, 来自: 来自 || '' }); } catch (e) {
        console.warn('[统一] 订阅回调出错', 事件, e);
      }
      if (订.一次) {
        const i = 听.indexOf(订);
        if (i >= 0) 听.splice(i, 1);
      }
    });
  }

  /* 发一个事件：本地订阅者先收到，再广播给别的标签页/屏幕。
     `版本` 是全局单调递增的序号，接收方可以据此丢弃过期/乱序包。 */
  let 版本 = 0;
  function 发(事件, 数据) {
    版本 += 1;
    const 包 = { 事件: 事件, 数据: 数据, 版本: 版本, 自: 本页, 时: Date.now() };
    发本地(事件, 数据, 本页);
    try { if (通道) 通道.postMessage(包); } catch (e) { /* 通道关了就算了 */ }
    return 包;
  }

  function 订阅(事件, 回调, 一次) {
    const 订 = { 事件: 事件, 回调: 回调, 一次: !!一次 };
    听.push(订);
    return function () {
      const i = 听.indexOf(订);
      if (i >= 0) 听.splice(i, 1);
    };
  }

  /* ============================================================
     0.5 | 远程访问的令牌 + 写操作的 CSRF 令牌
     ============================================================ */
  // —— 访问令牌（只在「监听非回环 + 配了访问令牌」时有意义）：
  //   页面用 `?令牌=…` 打开一次，记进 sessionStorage，之后每个同源 fetch
  //   自动补一个 `X-Console-Token` 头 —— 页面代码一行都不用改。
  //   本机访问永远不要访问令牌，所以「自己把自己锁在门外」不会发生。
  // —— CSRF 令牌（**本机也要**）：网页里藏一段 fetch 就能以 127.0.0.1 的身份
  //   POST（/api/plugins/import = RCE）。写操作一律要 X-CSRF-Token，
  //   那把在页面加载时由服务端塞进 <meta name="csrf">，这里自动带给每个 fetch。

  const 牌键 = '控制台令牌';
  function 记令牌() {
    const m = /[?&](?:令牌|token)=([^&#]*)/.exec(String(location.search || ''));
    if (!m) return '';
    let 值 = m[1];
    try { 值 = decodeURIComponent(值); } catch (e) { /* 原样 */ }
    try { sessionStorage.setItem(牌键, 值); } catch (e) { /* 隐私模式：只在这次内存里 */ }
    return 值;
  }
  const 内存牌 = { 值: 记令牌() };
  function 取令牌() {
    if (内存牌.值) return 内存牌.值;
    try { return sessionStorage.getItem(牌键) || ''; } catch (e) { return ''; }
  }
  function 取写令牌() {
    try {
      const 标 = document.querySelector('meta[name="csrf"]');
      if (标 && 标.content) return 标.content;
    } catch (e) { /* 没有 document 就算了 */ }
    return (typeof window !== 'undefined' && window.__CSRF__) || '';
  }
  if (typeof window.fetch === 'function') {
    const 原取 = window.fetch;
    window.fetch = function (址, 选) {
      const 头 = Object.assign({}, (选 && 选.headers) || {});
      // 头名必须是 ASCII（中文头名服务端不认），值可以是任意字
      const 访牌 = 取令牌();
      if (访牌) 头['X-Console-Token'] = 访牌;
      const 写牌 = 取写令牌();
      if (写牌) 头['X-CSRF-Token'] = 写牌;
      if (!Object.keys(头).length) return 原取.apply(this, arguments);
      const 新选 = Object.assign({}, 选 || {}, {headers: 头});
      return 原取.call(this, 址, 新选);
    };
  }

  /* 顶栏那颗「谁在连」的小标签。页面只要放一个空元素给它，别的不用管。
     三档：本机 / 局域网 / 远程；要不要令牌、有没有配令牌也一起说出来 ——
     这一行的用处就是「我是不是正把控制台暴露在网里」。 */
  async function 贴访问标识(元素id) {
    let 框 = null;
    try { 框 = document.getElementById(元素id || '访问chip'); } catch (e) { 框 = null; }
    if (!框) return null;
    let 信 = null;
    try {
      const 回 = await window.fetch('/api/访问', {cache: 'no-store'});
      信 = 回 && 回.ok ? await 回.json() : null;
    } catch (e) { 信 = null; }
    if (!信 || !信.ok) { 框.textContent = ''; return null; }
    const 险 = 信.访问 !== '本机' && !信.要令牌;
    const 牌 = 信.访问 === '本机' ? '' : (信.要令牌 ? ' · 要令牌' : (信.有令牌 ? '' : ' · 没有鉴权'));
    框.textContent = 信.访问 + 牌;
    框.classList.toggle('warn', 险);
    框.dataset.话 = 信.说明 || '';
    return 信;
  }

  /* ============================================================
     1 | 持久化偏好（展示选项）
     ============================================================ */

  // 键 → [回调]：别的标签页/屏改了某个偏好，本页能跟着做事（重摆段组、重量宽度…）
  const 偏好听 = {};
  const 偏好 = {
    取(键, 默认值) {
      try {
        const 原 = localStorage.getItem(前缀 + 键);
        if (原 === null) return 默认值;
        return JSON.parse(原);
      } catch (e) { return 默认值; }
    },
    存(键, 值, 静默) {
      try { localStorage.setItem(前缀 + 键, JSON.stringify(值)); } catch (e) { /* 满了就算了 */ }
      if (!静默) 发('偏好', { 键: 键, 值: 值 });
      return 值;
    },
    清(键) {
      try { localStorage.removeItem(前缀 + 键); } catch (e) { /* ignore */ }
      发('偏好', { 键: 键, 值: null });
    },
    /* 订阅一个键。返回退订函数。
       多屏同步就靠它：另一块屏改了「动效档」，这块屏跟着变，不用刷新。 */
    订阅(键, 回调) {
      if (!键 || typeof 回调 !== 'function') return function () {};
      (偏好听[键] = 偏好听[键] || []).push(回调);
      return function () { 偏好听[键] = (偏好听[键] || []).filter((f) => f !== 回调); };
    },
  };

  /* 另一个标签页改了偏好：先把它落进本页的 localStorage（否则本页下一次
     `偏好.取` 读回来的还是老值，界面上就出现「看着变了、刷新又回去」），
     再挨个叫本页的订阅者。**不回声**：消费方不许在这里再 存/发 一遍。 */
  function 偏好被改(数据) {
    if (!数据 || typeof 数据.键 !== 'string') return;
    try {
      if (数据.值 === null) localStorage.removeItem(前缀 + 数据.键);
      else localStorage.setItem(前缀 + 数据.键, JSON.stringify(数据.值));
    } catch (e) { /* 满了就算了 */ }
    (偏好听[数据.键] || []).slice().forEach(function (f) {
      try { f(数据.值); } catch (e) { console.warn('[统一] 偏好订阅回调出错', 数据.键, e); }
    });
  }

  /* 把「某个控件当前选中什么」记下来，下次打开自动恢复。
     值统一按字符串存（分段按钮/下拉的 data-v 本来就是字符串）。 */
  function 记控件(键, 取当前, 应用) {
    const 存过 = 偏好.取(键, null);
    if (存过 !== null) {
      try { 应用(String(存过)); } catch (e) { console.warn('[统一] 恢复展示选项失败', 键, e); }
    }
    return function (值) {
      偏好.存(键, String(值));
      return 值;
    };
  }

  // 别的标签页/屏改了偏好：本页跟着落地（先写 localStorage，再叫订阅者）
  订阅('偏好', function (数据, 信息) {
    if (信息 && 信息.来自 === 本页) return;      // 自己存的那一份，本地订阅者已经收到过了
    偏好被改(数据);
  });

  /* ============================================================
     2 | 动效两档
     ============================================================ */

  const 档表 = {
    标准: {
      动: '.2s', 出: '.1s',
      缓: 'cubic-bezier(.2,0,0,1)',      // 减速曲线，无过冲
      弹: 'cubic-bezier(.2,0,0,1)',      // 标准档不回弹
      距: '8px',                          // 位移幅度
      标: 'standard',
    },
    表现力: {
      动: '.34s', 出: '.16s',
      缓: 'cubic-bezier(.2,0,0,1)',
      弹: 'cubic-bezier(.34,1.28,.64,1)', // 轻微过冲，只给「进出场」用
      距: '16px',
      标: 'expressive',
    },
  };

  const 弱动效 = window.matchMedia ? window.matchMedia('(prefers-reduced-motion: reduce)') : null;

  const 动效 = {
    档: 偏好.取('动效档', '标准'),
    取() { return this.档; },
    设档(新档) {
      this.档 = 档表[新档] ? 新档 : '标准';
      偏好.存('动效档', this.档);
      动效.应用();
      发('动效档', this.档);
      推外观();                 // 另一个控制台（另一个端口）也跟着换档
      return this.档;
    },
    应用() {
      const 根 = document.documentElement;
      const 弱 = !!(弱动效 && 弱动效.matches);
      const 表 = 档表[this.档] || 档表.标准;
      const 动 = 弱 ? '1ms' : 表.动;
      const 出 = 弱 ? '1ms' : 表.出;
      根.style.setProperty('--动', 动);
      根.style.setProperty('--出', 出);
      根.style.setProperty('--缓', 弱 ? 'linear' : 表.缓);
      根.style.setProperty('--弹', 弱 ? 'linear' : 表.弹);
      根.style.setProperty('--距', 弱 ? '0px' : 表.距);
      根.dataset.动效 = 弱 ? '弱' : this.档;
      return this.档;
    },
  };
  if (弱动效 && 弱动效.addEventListener) 弱动效.addEventListener('change', function () { 动效.应用(); });
  // 另一块屏把档位拨了：本页跟着变（动效不该两块屏两个脾气）
  偏好.订阅('动效档', function (值) {
    if (档表[值] && 值 !== 动效.档) { 动效.档 = 值; 动效.应用(); }
  });

  /* ============================================================
     3 | 莫奈取色
     ============================================================ */

  const 夹 = (v, a, b) => Math.min(b, Math.max(a, v));
  function 读色(hex) {
    const m = /^#?([0-9a-f]{6})$/i.exec(String(hex || '').trim());
    if (!m) return null;
    const n = parseInt(m[1], 16);
    return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
  }
  const 写色 = (r, g, b) => '#' + [r, g, b]
    .map((v) => Math.round(夹(v, 0, 255)).toString(16).padStart(2, '0')).join('').toUpperCase();
  const 线 = (c) => { const v = c / 255; return v <= 0.04045 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
  const 反线 = (v) => (v <= 0.0031308 ? 12.92 * v : 1.055 * Math.pow(v, 1 / 2.4) - 0.055);
  const 白点 = [0.95047, 1, 1.08883];
  const f = (t) => (t > 0.008856 ? Math.cbrt(t) : 7.787 * t + 16 / 116);
  const f反 = (t) => (t > 0.2069 ? t * t * t : (t - 16 / 116) / 7.787);

  function 到Lab(色) {
    const R = 线(色[0]), G = 线(色[1]), B = 线(色[2]);
    const x = (R * 0.4124 + G * 0.3576 + B * 0.1805) / 白点[0];
    const y = (R * 0.2126 + G * 0.7152 + B * 0.0722) / 白点[1];
    const z = (R * 0.0193 + G * 0.1192 + B * 0.9505) / 白点[2];
    const fx = f(x), fy = f(y), fz = f(z);
    return { L: 116 * fy - 16, a: 500 * (fx - fy), b: 200 * (fy - fz) };
  }
  function 到Rgb(lab) {
    const fy = (lab.L + 16) / 116, fx = lab.a / 500 + fy, fz = fy - lab.b / 200;
    const x = f反(fx) * 白点[0], y = f反(fy) * 白点[1], z = f反(fz) * 白点[2];
    const R = 反线(x * 3.2406 + y * -1.5372 + z * -0.4986);
    const G = 反线(x * -0.9689 + y * 1.8758 + z * 0.0415);
    const B = 反线(x * 0.0557 + y * -0.204 + z * 1.057);
    const 出 = [R, G, B];
    if (出.some((v) => v < -0.002 || v > 1.002)) return null;
    return 出.map((v) => 夹(v, 0, 1) * 255);
  }
  function 到Lch(lab) {
    const C = Math.hypot(lab.a, lab.b);
    let h = (Math.atan2(lab.b, lab.a) * 180) / Math.PI;
    if (h < 0) h += 360;
    return { L: lab.L, C: C, h: h };
  }
  function 调(L, C, h) {
    const 弧 = (h * Math.PI) / 180;
    let c = C;
    for (let i = 0; i < 40; i++) {
      const rgb = 到Rgb({ L: L, a: c * Math.cos(弧), b: c * Math.sin(弧) });
      if (rgb) return 写色(rgb[0], rgb[1], rgb[2]);
      c *= 0.88;
    }
    const 灰 = 到Rgb({ L: L, a: 0, b: 0 }) || [128, 128, 128];
    return 写色(灰[0], 灰[1], 灰[2]);
  }

  const 浅档 = {
    primary: 40, onPrimary: 100, primaryContainer: 90, onPrimaryContainer: 10,
    secondary: 40, onSecondary: 100, secondaryContainer: 90, onSecondaryContainer: 10,
    tertiary: 40, onTertiary: 100, tertiaryContainer: 90, onTertiaryContainer: 10,
    surface: 98, surfaceLow: 96, surfaceC: 94, surfaceHigh: 92, surfaceHighest: 90,
    onSurface: 10, onSurfaceVariant: 30, outline: 50, outlineVariant: 80,
    inverseSurface: 20, inverseOnSurface: 95, inversePrimary: 80,
  };
  const 深档 = {
    primary: 80, onPrimary: 20, primaryContainer: 30, onPrimaryContainer: 90,
    secondary: 80, onSecondary: 20, secondaryContainer: 30, onSecondaryContainer: 90,
    tertiary: 80, onTertiary: 20, tertiaryContainer: 30, onTertiaryContainer: 90,
    surface: 6, surfaceLow: 10, surfaceC: 12, surfaceHigh: 17, surfaceHighest: 22,
    onSurface: 90, onSurfaceVariant: 80, outline: 60, outlineVariant: 30,
    inverseSurface: 90, inverseOnSurface: 20, inversePrimary: 40,
  };
  const 错浅 = { error: '#B3261E', onError: '#FFFFFF', errorContainer: '#F9DEDC', onErrorContainer: '#410E0B' };
  const 错深 = { error: '#F2B8B5', onError: '#601410', errorContainer: '#8C1D18', onErrorContainer: '#F9DEDC' };

  /* 一个种子色 → 一整套 M3 角色（照 m3e-canvas 的 lib/color.ts：色相跟种子、彩度按角色分档） */
  function 种子配色(种子, 深色) {
    const 色 = 读色(种子) || [103, 80, 164];
    const lch = 到Lch(到Lab(色));
    const h = lch.h;
    const 主彩 = Math.max(36, Math.min(lch.C, 60));
    const 次彩 = 主彩 / 3, 三彩 = 主彩 / 2, 三h = (h + 60) % 360;
    const k = 深色 ? 深档 : 浅档;
    const P = (L) => 调(L, 主彩, h), S = (L) => 调(L, 次彩, h), T = (L) => 调(L, 三彩, 三h);
    const N = (L) => 调(L, 3, h), NV = (L) => 调(L, 7, h);
    return Object.assign({
      primary: P(k.primary), onPrimary: P(k.onPrimary),
      primaryContainer: P(k.primaryContainer), onPrimaryContainer: P(k.onPrimaryContainer),
      secondary: S(k.secondary), onSecondary: S(k.onSecondary),
      secondaryContainer: S(k.secondaryContainer), onSecondaryContainer: S(k.onSecondaryContainer),
      tertiary: T(k.tertiary), onTertiary: T(k.onTertiary),
      tertiaryContainer: T(k.tertiaryContainer), onTertiaryContainer: T(k.onTertiaryContainer),
      surface: N(k.surface), surfaceLow: N(k.surfaceLow), surfaceC: N(k.surfaceC),
      surfaceHigh: N(k.surfaceHigh), surfaceHighest: N(k.surfaceHighest),
      onSurface: N(k.onSurface), onSurfaceVariant: NV(k.onSurfaceVariant),
      outline: NV(k.outline), outlineVariant: NV(k.outlineVariant),
      inverseSurface: N(k.inverseSurface), inverseOnSurface: N(k.inverseOnSurface),
      inversePrimary: P(k.inversePrimary),
    }, 深色 ? 错深 : 错浅);
  }

  /* 页面里的 CSS 变量 ← 配色表里的键 */
  const 角色 = {
    '--primary': 'primary', '--on-primary': 'onPrimary',
    '--primary-container': 'primaryContainer', '--on-primary-container': 'onPrimaryContainer',
    '--secondary': 'secondary', '--on-secondary': 'onSecondary',
    '--secondary-container': 'secondaryContainer', '--on-secondary-container': 'onSecondaryContainer',
    '--tertiary': 'tertiary', '--on-tertiary': 'onTertiary',
    '--tertiary-container': 'tertiaryContainer', '--on-tertiary-container': 'onTertiaryContainer',
    '--error': 'error', '--on-error': 'onError',
    '--error-container': 'errorContainer', '--on-error-container': 'onErrorContainer',
    '--surface': 'surface',
    '--surface-container-low': 'surfaceLow', '--surface-container': 'surfaceC',
    '--surface-container-high': 'surfaceHigh', '--surface-container-highest': 'surfaceHighest',
    '--on-surface': 'onSurface', '--on-surface-variant': 'onSurfaceVariant',
    '--outline': 'outline', '--outline-variant': 'outlineVariant',
    '--inverse-surface': 'inverseSurface', '--inverse-on-surface': 'inverseOnSurface',
    '--inverse-primary': 'inversePrimary',
  };

  /* 预设种子：都是 M3 基线上能出全套角色、对比度够的色相 */
  const 预设 = [
    { 名: '莫奈紫', 色: '#6750A4', 注: 'M3 基线' },
    { 名: '海蓝', 色: '#0B57D0', 注: '' },
    { 名: '青碧', 色: '#00696D', 注: '' },
    { 名: '松绿', 色: '#386A20', 注: '' },
    { 名: '沙金', 色: '#7A5900', 注: '' },
    { 名: '暖橙', 色: '#A8580A', 注: '' },
    { 名: '朱红', 色: '#B3261E', 注: '' },
    { 名: '藕荷', 色: '#7D5260', 注: '' },
  ];

  const 深色偏好 = window.matchMedia ? window.matchMedia('(prefers-color-scheme: dark)') : null;

  const 取色 = {
    开: 偏好.取('莫奈开', true),       // 默认开启（规格 §9）
    手动: 偏好.取('莫奈种子', ''),      // 用户自己选的色；空串＝没手动选过
    壁纸: '',                          // 服务端 /api/monet 给的两个种子
    壁纸浅: '',
    壁纸深: '',
    源: '',                            // 「壁纸」/「浏览器强调色」/「自定义」

    有效种子() {
      const 深 = !!(深色偏好 && 深色偏好.matches);
      if (this.手动) return this.手动;
      const 壁 = 深 ? (this.壁纸深 || this.壁纸) : (this.壁纸浅 || this.壁纸);
      return 壁 || '';
    },

    /* 状态一句话：界面上的「当前是什么色、为什么」全靠它，别各处自己拼文案 */
    说明() {
      if (!this.开) return '关闭 · 默认紫';
      if (this.手动) return '自定义 · ' + String(this.手动).toUpperCase();
      if (this.壁纸 || this.壁纸浅) return '跟随壁纸';
      return '跟随壁纸 · 未取到';
    },

    设开(开) {
      this.开 = !!开;
      偏好.存('莫奈开', this.开);
      this.应用();
      发('取色', { 开: this.开, 手动: this.手动 });
      推外观();
      return this.开;
    },

    设种子(hex) {
      const 净 = String(hex || '').trim();
      if (净 && !读色(净)) return false;
      this.手动 = 净 ? 写色.apply(null, 读色(净)) : '';
      偏好.存('莫奈种子', this.手动);
      if (this.手动) this.开 = true;      // 选自定义色 = 顺带把莫奈打开，不然点了没反应
      if (this.手动) 偏好.存('莫奈开', true);
      this.应用();
      发('取色', { 开: this.开, 手动: this.手动 });
      推外观();
      return true;
    },

    /* 服务端给的壁纸种子。手动色优先，不会被它盖掉 */
    收壁纸(数据) {
      this.壁纸 = (数据 && 数据.种子) || '';
      this.壁纸浅 = (数据 && 数据.种子浅) || this.壁纸;
      this.壁纸深 = (数据 && 数据.种子深) || this.壁纸;
      this.源 = (数据 && 数据.源) || '';
      this.应用();
    },

    恢复默认() {
      this.手动 = '';
      this.开 = true;
      偏好.存('莫奈种子', '');
      偏好.存('莫奈开', true);
      this.应用();
      发('取色', { 开: this.开, 手动: this.手动 });
      推外观();
    },

    应用() {
      const 根 = document.documentElement;
      const 深 = !!(深色偏好 && 深色偏好.matches);
      const 用 = this.有效种子();
      if (!this.开 || !用) {
        Object.keys(角色).forEach((k) => 根.style.removeProperty(k));   // 退回 :root 那套紫
      } else {
        const 表 = 种子配色(用, 深);
        Object.keys(角色).forEach((k) => 根.style.setProperty(k, 表[角色[k]]));
      }
      根.dataset.莫奈 = this.开 ? (this.手动 ? '自定义' : '壁纸') : '关';
    },
  };
  if (深色偏好 && 深色偏好.addEventListener) {
    深色偏好.addEventListener('change', function () { 取色.应用(); });
  }
  // 另一块屏换了色 / 关了莫奈：本页跟着换（同一台机器上的两块屏不该一紫一绿）
  偏好.订阅('莫奈开', function (值) {
    if (typeof 值 === 'boolean' && 值 !== 取色.开) { 取色.开 = 值; 取色.应用(); }
  });
  偏好.订阅('莫奈种子', function (值) {
    const 新 = String(值 || '');
    if (新 !== 取色.手动) { 取色.手动 = 新; 取色.应用(); }
  });

  /* ============================================================
     4 | 多行输入自适应高度
     ============================================================ */

  const 量布 = document.createElement('canvas').getContext('2d');

  function 字体式(式) {
    return 式.fontStyle + ' ' + 式.fontWeight + ' ' + 式.fontSize + ' ' + 式.fontFamily;
  }
  function 字宽(文, 字体) {
    量布.font = 字体;
    return 量布.measureText(文).width;
  }

  /* 单行/多行都吃：多行按内容长高，到上限就内部滚动，不会只有两个字却撑一大块，
     也不会几千字把整张卡顶出视口。收起来（量不到）的元素直接跳过，展开时再量一次。 */
  function 自适高(el, 选) {
    if (!el || !el.offsetParent) return;
    const 设 = 选 || {};
    const 最小 = 设.最小 || 44;
    const 最大 = 设.最大 || 260;
    const 式 = getComputedStyle(el);
    const 上下 = parseFloat(式.borderTopWidth) + parseFloat(式.borderBottomWidth);

    if (el.localName === 'textarea') {
      if (el.rows !== 1) el.rows = 1;          // rows=2 时「自动高度」= 两行，空框也撑两块高
      el.style.height = 'auto';                // 先重置，再读真实内容高度
      const 需 = el.scrollHeight + 上下;
      const 高 = 夹(需, 最小, 最大);
      el.style.height = 高 + 'px';
      el.style.overflowY = 需 > 最大 ? 'auto' : 'hidden';
      el.dataset.自适应 = 需 > 最大 ? '封顶' : '';
      return;
    }

    /* 单行：宽度跟着字走，窄到放不下就自己收窄 */
    const 左右 = parseFloat(式.paddingLeft) + parseFloat(式.paddingRight) + 上下;
    const 行 = el.closest('.pitem') || el.closest('.field');
    const 上限 = 行 ? Math.max(180, 行.clientWidth - 232) : 320;
    let 最 = 0;
    String(el.value || el.placeholder || '').split('\n').forEach(function (行文) {
      最 = Math.max(最, 字宽(行文, 字体式(式)));
    });
    el.style.width = Math.max(设.最小宽 || 88, Math.min(上限, Math.ceil(最 + 左右 + 12))) + 'px';
  }

  /* 铺一片区域里的所有多行框；页面加了自己的选择器也能一起传进来 */
  function 铺自适高(根, 选择器) {
    (根 || document).querySelectorAll(
      选择器 || 'textarea, .pform .pin, .pform .pnum, .pform .ptext'
    ).forEach(function (el) { 自适高(el); });
  }

  /* ============================================================
     5 | 提示条 / 确认框（页面有现成就复用，绝不弹原生框）
     ============================================================ */

  let 兜底条 = null;
  function 提示(话, 错) {
    if (typeof window.提示 === 'function' && window.提示 !== 提示) {
      return window.提示(话, 错);          // 页面自己的实现（有 #toast）
    }
    if (!兜底条) {
      兜底条 = document.createElement('div');
      兜底条.className = '统一提示条';
      兜底条.setAttribute('role', 'status');
      兜底条.style.cssText = [
        'position:fixed', 'left:50%', 'bottom:24px', 'transform:translateX(-50%)',
        'max-width:min(560px,calc(100vw - 32px))', 'padding:12px 20px', 'border-radius:12px',
        'background:var(--inverse-surface,#322F35)', 'color:var(--inverse-on-surface,#F5EFF7)',
        'box-shadow:var(--sh2,0 2px 6px rgba(0,0,0,.2))', 'font-size:14px', 'line-height:1.5',
        'z-index:9999', 'opacity:0', 'pointer-events:none',
        'transition:opacity .18s cubic-bezier(.2,0,0,1)',
      ].join(';');
      (document.body || document.documentElement).appendChild(兜底条);
    }
    兜底条.textContent = String(话 || '');
    兜底条.style.opacity = '1';
    clearTimeout(兜底条.__钟);
    兜底条.__钟 = setTimeout(function () { 兜底条.style.opacity = '0'; }, 2600);
    return undefined;
  }

  function 确认(标题, 正文, 选项) {
    if (typeof window.问 === 'function') {
      return window.问(标题, 正文, 选项);   // 页面自己有 #ask 弹层
    }
    // 没有就别硬编一个一次性弹层：退回「界面内提示条 + 拒绝执行」，绝不用原生 confirm
    提示('这个操作需要确认，但当前页面没有确认弹层：' + String(标题 || ''), true);
    return Promise.resolve(false);
  }

  /* ============================================================
     6 | 人格优先上下文（当前人格 + 平台二级筛选）
     ============================================================
     「人格」是两层界面的第一层：选了她，再选她的平台/账号。
     所以这层状态必须是**单一真值** —— 页面上那几个下拉只是它的视图，不许各自存一份。

     真值从哪来，按顺序：
       ① 服务器上两端共用的那一份（`$XDG_STATE_HOME/persona/两端状态.json`，见下面第 7 段）——
          这样 8000 上切成谁，8100 那边下一轮就跟着走；
       ② 本机 localStorage（服务端那版还没有时，打开页面先按上次的来，不闪）；
       ③ 页面给的默认值（后端说「现在跑着的是谁」）。

     2026-11-24 起**只有机器人控制台用这套**：连接控制台摊平了，它不分人格，
     所以它既不读也不写「当前人格」（那边只跟外观那几项同步）。
     机器人侧的人格清单来自 机器/数据/；「另一端选的人我这儿没有」照旧按降级处理，
     **绝不把共享的那一份改回去** —— 改了就是两边来回改、人格自己跳（`对齐` 里的 降级）。
     ============================================================ */

  const 人格 = {
    当前: 偏好.取('当前人格', ''),    // 两端共享的「现在看的是谁」（''=还没人选过）
    平台: 偏好.取('当前平台', '全部'), // 人格内部的二级筛选（只在本端有意义，不跨端）
    版: 0,
    可选: [],        // 本端认得的人格（页面通过 对齐() 交进来）
    有效: '',        // 落到本端真正能用的那个（正常＝当前，本端没有时＝降级值）
    降级: '',        // 不为空＝另一端要的人本端没有，值是那个名字

    /* 本地发起的切换：改真值 → 通知同端口的所有标签页 → 推给另一个控制台 */
    设(新人格, 来源) {
      const 值 = String(新人格 || '');
      if (值 === this.当前) return false;
      落地(值, '全部', false);
      发('人格', { 人格: 值, 平台: '全部', 版: this.版, 来源: 来源 || '本页' });
      跨端.推({ 当前人格: 值, 平台: '全部' });
      return true;
    },

    /* 别处（另一个标签页 / 另一个控制台）发起的切换：跟着走，但**不再推回去**，
       推回去就是两个端互相打乒乓，人格会自己抖。 */
    接受(数据, 来源) {
      const 源 = 数据 || {};
      const 值 = String(源.人格 == null ? '' : 源.人格);
      if (值 === this.当前) return false;
      落地(值, String(源.平台 || '全部') || '全部', false);
      发('人格', { 人格: 值, 平台: this.平台, 版: this.版, 来源: 来源 || '别处' });
      return true;
    },

    /* 页面拿到「本端有哪些人格」之后调一次。返回 { 值, 降级 }：
         值   —— 本端该显示/该查的那个人格
         降级 —— 非空表示「共享里选的是它，但本端没有」，界面该说一句

       当前值为空（还没人选过）时按本端默认来，**但不写共享** ——
       打开页面就往共享文件里写一笔，两个端会互相盖，还会让「跟随运行中」失效。 */
    对齐(名们, 默认值) {
      const 表 = (名们 || []).map(String);
      this.可选 = 表;
      const 想 = String(this.当前 || '');
      const 退 = 表.indexOf(String(默认值 || '')) >= 0 ? String(默认值) : (表[0] || '');
      if (!想) {
        this.有效 = 退;
        this.降级 = '';
        return { 值: 退, 降级: '' };
      }
      if (表.indexOf(想) >= 0) {
        this.有效 = 想;
        this.降级 = '';
        return { 值: 想, 降级: '' };
      }
      this.有效 = 退;
      this.降级 = 想;
      return { 值: 退, 降级: 想 };
    },

    设平台(新平台) {
      const 值 = String(新平台 || '全部') || '全部';
      if (值 === this.平台) return false;
      this.平台 = 值;
      偏好.存('当前平台', 值);
      发('平台', { 人格: this.当前, 平台: 值 });
      return true;
    },

    /* 订阅「人格变了」。回调拿到 (数据, 信息)，页面只负责**重新取数/重画**，
       绝不要在回调里再调 设() —— 那就成了自己订阅自己的回声。 */
    订阅回调(回调) {
      const 撤1 = 订阅('人格', 回调);
      const 撤2 = 订阅('平台', 回调);
      return function () { 撤1(); 撤2(); };
    },
  };

  /* 把真值落到本对象上。静默=true 时连 localStorage 的广播也不发（同步用）。 */
  function 落地(值, 平台, 静默) {
    人格.当前 = 值;
    人格.版 += 1;
    偏好.存('当前人格', 值, 静默);
    // 换人格一律把平台二级筛选复位：平台只在「当前人格」内部有意义，跨人格串台就是这里漏了
    人格.平台 = 平台 || '全部';
    偏好.存('当前平台', 人格.平台, 静默);
  }

  /* 同一个端口下的另一个标签页改了人格：本地状态跟上（页面回调在后面另接）。
     自己发出去的那一份不处理 —— 状态本来就是自己改的。 */
  订阅('人格', function (数据, 信息) {
    if (!数据 || 信息.来自 === 本页) return;
    const 值 = String(数据.人格 == null ? '' : 数据.人格);
    if (值 === 人格.当前) return;
    落地(值, 数据.平台, true);
  });

  /* ============================================================
     7 | 跨端（另一个控制台是另一个端口，只能走服务器上那一份）
     ============================================================
     浏览器把 localStorage / BroadcastChannel 按「源」隔离，而源是含端口的三元组：
     8000 和 8100 在浏览器看来是两个完全不同的站，互相看不见。
     所以「这边切成谁，那边也切成谁」只能落一次服务器 ——
     两个服务都读同一个文件（$XDG_STATE_HOME/persona/两端状态.json），谁变了谁的版本号就涨。
     本端只轮询**自己这个**服务（不发跨域请求，不用 CORS），1.5 秒一次，几字节。
     ============================================================ */

  const 跨端 = {
    端: '',         // 本端自称，写进「来源」，界面上能说清是谁改的
    开: null,       // 本端服务有没有 /api/同步：null=还没探到，true=有，false=老服务没有
    版: 0,          // 服务端最后见到的那一版
    钟: null,
    间隔: 1500,

    起(名) {
      this.端 = String(名 || '');
      // 返回 Promise：页面可以 await 它，等「两端共用的那份」落地之后再定人格，
      // 首帧就不会先按本机缓存画一遍再跳。老服务没这个接口时 resolve(不 reject)。
      return fetch('/api/同步?自=0', { cache: 'no-store' })
        .then(function (r) { return r.ok ? r.json() : null; })
        .then(function (包) {
          if (!包 || typeof 包.版本 !== 'number') { 跨端.开 = false; return; }  // 老服务：安静地不启用
          跨端.开 = true;
          跨端.收(包);
          if (跨端.钟) clearInterval(跨端.钟);
          跨端.钟 = setInterval(function () { 跨端.拉(); }, 跨端.间隔);
        })
        .catch(function () { 跨端.开 = false; /* 服务端没这个接口，不吵人 */ });
    },

    推(数据) {
      // 探测还没回来（null）也照推：页面一打开用户就切人格是常事，
      // 不能因为那几十毫秒把这一笔丢了。只有**确认**服务端没有这个接口才不发。
      if (this.开 === false) return;
      try {
        fetch('/api/同步', {
          method: 'POST', cache: 'no-store',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(Object.assign({}, 数据, { 来源: this.端 })),
        }).then(function (r) { return r.ok ? r.json() : null; })
          .then(function (包) {
            if (包 && typeof 包.版本 === 'number') 跨端.版 = Math.max(跨端.版, 包.版本);
          })
          .catch(function () { /* 网络一抖就算了，下一轮轮询会补上 */ });
      } catch (e) { /* ignore */ }
    },

    拉() {
      // 只报版本号：服务端说「没变」就几个字节，界面不用重画
      fetch('/api/同步?自=' + this.版, { cache: 'no-store' })
        .then(function (r) { return r.ok ? r.json() : null; })
        .then(function (包) { if (包) 跨端.收(包); })
        .catch(function () { /* 服务在重启/断网：下一轮再来 */ });
    },

    收(包) {
      if (!包 || typeof 包.版本 !== 'number') return;
      if (包.版本 <= this.版) return;                  // 过期包/重复包
      this.版 = 包.版本;
      if (!包.变) return;
      const 来源 = String(包.来源 || '');
      if (来源 === this.端) return;                    // 自己刚写进去的，别听回声
      人格.接受({ 人格: 包.当前人格, 平台: 包.平台 }, 来源 || '另一端');
      /* 外观三项也在这份共享状态里：档位 / 莫奈开关 / 自定义色。
         两边看起来得是一套东西 —— 在 8000 上换成表现力档，8100 那边不该还是老样子。
         落法跟人格不一样：走 偏好.存（不静默），本页的偏好订阅接着应用一次，
         另一块屏也收到同一条广播 —— 这一页 / 同端口别的标签 / 另一个控制台，一条路。 */
      const 档 = String(包.动效档 || '');
      if (档 && 档表[档] && 档 !== 动效.档) 偏好.存('动效档', 档);
      const 开 = String(包.莫奈开 || '');
      if (开 && (开 === '开') !== !!取色.开) 偏好.存('莫奈开', 开 === '开');
      const 色 = String(包.莫奈色 || '');
      if (色 && 色 !== String(取色.手动 || '')) 偏好.存('莫奈种子', 色);
    },
  };

  /* 把外观三项推给另一个控制台。几十字节，跟人格那条路走同一个文件和同一个接口。 */
  function 推外观() {
    try {
      跨端.推({ 动效档: 动效.档, 莫奈开: 取色.开 ? '开' : '关', 莫奈色: 取色.手动 });
    } catch (e) { /* 跨端还没起来（老服务）：不影响本页 */ }
  }

  /* ============================================================
     8 | 收口导出
     ============================================================ */

  const 统一 = {
    域: 域,
    版: function () { return 版本; },
    发: 发, 订阅: 订阅,
    偏好: 偏好, 记控件: 记控件,
    动效: 动效,
    取色: 取色, 预设: 预设, 种子配色: 种子配色, 读色: 读色, 写色: 写色,
    自适高: 自适高, 铺自适高: 铺自适高,
    提示: 提示, 确认: 确认,
    访问: { 贴: 贴访问标识, 取令牌: 取令牌 },
    人格: 人格, 跨端: 跨端,
    就绪: function (回调) {
      // 动效/取色必须在页面第一帧之前定下来，不然会看到一次闪色
      动效.应用();
      取色.应用();
      if (回调) 回调(统一);
    },
  };
  window.统一 = 统一;

  /* 页面自己没写「提示」的话，补一个界面内提示条（绝不弹原生 alert）。
     页面后来自己声明了 提示()，函数声明会盖掉这个 —— 那正是我们要的：优先用页面的。 */
  if (typeof window.提示 !== 'function') window.提示 = 提示;

  // 立刻应用（脚本在 <head> 或 body 开头引入时，样式变量先落地，页面不闪）
  动效.应用();
  取色.应用();

  /* 页面里所有多行框：内容一改就重量一遍。用事件委托，新增的框自动被管。 */
  document.addEventListener('input', function (e) {
    const 框 = e.target;
    if (框 && 框.localName === 'textarea') 自适高(框);
  }, true);
  /* 展开一个折叠组时，里面收着的框量不到宽高，展开后补量一次 */
  document.addEventListener('toggle', function (e) {
    const 组 = e.target;
    if (组 && 组.open) {
      requestAnimationFrame(function () {
        组.querySelectorAll('textarea').forEach(function (框) { 自适高(框); });
      });
    }
  }, true);
})();

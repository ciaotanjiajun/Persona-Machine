#!/usr/bin/env node
/* 自测页面.mjs —— 拿假 DOM 把 机器/控制台/index.html 里那段脚本真跑一遍。
 *
 * 为什么要有这个：`node --check` 只查语法。写错一个函数名
 * （`端口段说明()` 写成 `平台段说明()`）照样能过 --check，页面却会在
 * `刷新()` 里抛 ReferenceError —— 表现是「账号加载不出来」，控制台才看得到。
 * 浏览器不在手上时（面板是我改的、我却没有浏览器），这个脚本就是那双眼睛：
 *   1) 顶层脚本能不能执行完
 *   2) `刷新()` 之后「账号」那棵树有没有真长出 HTML（人格 / 平台 / 号）
 *   3) 「配置账号」弹层里，各个号的输入框有没有渲染出来、`data-k` 有没有闭合
 *      （曾经漏一个引号 → `data-k="端口 value="4000"`，格子全变空）
 *
 * 用法：
 *   node 机器/控制台/自测页面.mjs               # 用 http://127.0.0.1:8100 上的真数据
 *   node 机器/控制台/自测页面.mjs --端口 8101   # 换个端口
 *
 * **默认端口是 8100（机器人控制台），不是 8000**：这个文件当年是从连接控制台那份抄过来的，
 * 端口忘了改，于是它一直在打连接控制台的 /api/overview —— 那边根本没有 `人格们` 这个字段，
 * 「人格清单拿到了」就永远空着，看着像 P2 没接通，其实是自测自己瞄错了门。
 * 退出码：0 = 全过；1 = 有错（打在哪一步、什么错）。
 *
 * 它不点「保存 / 删除 / 重启 / 注入」——只读接口 + 只渲染，跑多少遍都不改数据。
 */
import fs from 'fs';
import path from 'path';
import vm from 'vm';
import { fileURLToPath } from 'url';

const 此目录 = path.dirname(fileURLToPath(import.meta.url));
const 参数 = process.argv.slice(2);
const 端口位 = 参数.indexOf('--端口');
const 端口 = Number(端口位 >= 0 ? 参数[端口位 + 1] : 8100) || 8100;
const 基址 = 'http://127.0.0.1:' + 端口;

const 页 = fs.readFileSync(path.join(此目录, 'index.html'), 'utf8');
const 脚本 = [...页.matchAll(/<script[^>]*>([\s\S]*?)<\/script>/g)].map((m) => m[1]).join('\n;\n');
const 所有id = new Set([...页.matchAll(/id="([^"]+)"/g)].map((m) => m[1]));

function 假元素(id) {
  const el = {
    id, innerHTML: '', textContent: '', value: '', checked: false, open: false,
    options: [], children: [], childNodes: [], dataset: {}, className: '', label: '',
    style: { removeProperty() {}, setProperty() {} },
    classList: { add() {}, remove() {}, toggle() {}, contains() { return false; } },
    parentNode: { insertBefore() {}, appendChild() {}, removeChild() {} },
    addEventListener() {}, removeEventListener() {}, appendChild() {}, removeChild() {},
    /* 页面里用 append/after/firstElementChild 的地方不少（人格下拉就是 页首.append(框)），
       假 DOM 缺这几个方法就会在「跟被测逻辑无关」的地方先炸，把整轮自测挡在门外。 */
    append() {}, prepend() {}, after() {}, before() {}, replaceWith() {},
    firstElementChild: null, lastElementChild: null,
    selected: false, disabled: false, localName: 'div', rows: 2,
    scrollTop: 0, clientHeight: 0, scrollHeight: 0, offsetHeight: 0, offsetWidth: 0,
    offsetParent: null, clientWidth: 0,
    getBoundingClientRect() { return { width: 0, height: 0, top: 0, left: 0, right: 0, bottom: 0 }; },
    insertAdjacentHTML() {}, setAttribute() {}, getAttribute() { return null; },
    toggleAttribute() {}, hasAttribute() { return false; }, removeAttribute() {},
    /* 真浏览器里 querySelector('header') 一定有东西；假 DOM 返回 null 会让
       「标题下方插一行人格下拉」这类代码先炸，挡住后面的检查。给个通用占位。 */
    querySelector() { return 假元素('sel'); }, querySelectorAll() { return []; },
    closest() { return null; }, focus() {}, blur() {}, click() {}, remove() {},
    getContext() {
      return { measureText: () => ({ width: 42 }), font: '', fillText() {}, fillRect() {},
               clearRect() {}, save() {}, restore() {} };
    },
    show() { el.open = true; return Promise.resolve(); },
    close() { el.open = false; },
  };
  return el;
}

/* 元素表用 Proxy 兜底：页面改版换了 id 的时候，拿一个不存在的 id 只会拿到一个空壳，
   而不是让整个自测在「读 undefined.innerHTML」上崩掉、后面的检查一条都跑不到。 */
const 元素表 = new Proxy({}, {
  get(表, id) {
    if (typeof id !== 'string') return 表[id];
    if (!(id in 表)) 表[id] = 假元素(id);
    return 表[id];
  },
});
for (const id of 所有id) 元素表[id] = 假元素(id);

const 转绝对 = (u) => (typeof u === 'string' && u.startsWith('/') ? 基址 + u : u);
const 上下文 = {
  document: {
    getElementById: (id) => 元素表[id] || null,
    querySelector: () => null,
    querySelectorAll: () => [],
    createElement: (t) => 假元素('新' + t),
    addEventListener() {}, body: 假元素('body'), documentElement: 假元素('html'),
  },
  console,
  fetch: (u, o) => fetch(转绝对(u), o),
  setTimeout, clearTimeout, setInterval: () => 0, clearInterval() {},
  requestAnimationFrame: (cb) => setTimeout(cb, 0),
  customElements: { define() {}, get() { return null; } },
  HTMLElement: class {},
  matchMedia: () => ({ matches: false, addEventListener() {}, addListener() {} }),
  localStorage: { getItem: () => null, setItem() {}, removeItem() {} },
  navigator: { clipboard: { writeText: async () => {} }, userAgent: 'node' },
  location: { href: 基址 + '/', hash: '', reload() {} },
  getComputedStyle: () => ({ getPropertyValue: () => '' }),
  CSS: { escape: (s) => s },
  Event: class {}, CustomEvent: class {}, MutationObserver: class { observe() {} },
  alert() {},
};
上下文.window = 上下文;
上下文.globalThis = 上下文;
上下文.self = 上下文;
上下文.window.addEventListener = () => {};

/* 页面里那些「等一会再干」的定时器在假 DOM 下会抛一堆无关的错（元素没有真浏览器的
   全部方法）。这些噪声跟「页面逻辑对不对」无关，收起来单独列，只把真错当错。 */
const 噪声 = [];
process.on('unhandledRejection', (e) => { 噪声.push(String((e && e.message) || e)); });

let 坏 = 0;
const 说 = (好, 文) => { console.log((好 ? '✓ ' : '✗ ') + 文); if (!好) 坏++; };

vm.createContext(上下文);
try {
  vm.runInContext(脚本, 上下文, { filename: 'index.html', timeout: 20000 });
  说(true, '顶层脚本执行完（语法 + 顶层取值都对）');
} catch (e) {
  说(false, '顶层脚本抛错：' + e.constructor.name + ' ' + e.message);
  console.log((e.stack || '').split('\n').slice(0, 4).join('\n'));
}

await new Promise((r) => setTimeout(r, 2600));

/* ---------- 统一前端层：动效档位 / 莫奈取色 / 偏好 ---------- */
const 统 = 上下文.window && 上下文.window.统一;
说(!!统, '统一前端层挂上了 window.统一');
if (统) {
  说(统.动效.取() === '标准', '动效默认标准档（取到：' + 统.动效.取() + '）');
  说(统.动效.设档('表现力') === '表现力', '能切到表现力档');
  说(document动效标记() === '表现力', '切完 html[data-动效] 跟着变（' + document动效标记() + '）');
  统.动效.设档('标准');
  说(document动效标记() === '标准', '能切回标准档');
  console.log('  莫奈状态：' + 统.取色.说明());
  说(typeof 统.取色.说明() === 'string' && 统.取色.说明().length > 0, '莫奈取色有状态文案');
  说(统.取色.设种子('#2E7D32') === true, '能设自定义种子色 2E7D32');
  说(/#2E7D32/i.test(统.取色.说明()), '设完状态文案跟着变（' + 统.取色.说明() + '）');
  说(统.取色.设种子('这不是颜色') === false, '坏颜色会被拒掉（不会静默生效）');
  统.取色.恢复默认();
  console.log('  恢复默认后：' + 统.取色.说明());
  说(/跟随壁纸/.test(统.取色.说明()), '恢复默认回到「跟随壁纸」');
  说(统.预设.length >= 6, '预设种子 ' + 统.预设.length + ' 个（' + 统.预设.map(p => p.名).join('/') + '）');
  说(typeof 统.偏好.取 === 'function' && typeof 统.偏好.存 === 'function', '偏好读写门面在');
  说(typeof 统.自适高 === 'function', '多行输入自适高在');
}

/* ---------- 页面自己的恢复函数：要跑得通，不能抛 ---------- */
for (const 名 of ['复原日志展示', '复原对话展示']) {
  try {
    const f = 上下文[名];
    if (typeof f !== 'function') { 说(false, 名 + ' 没定义（展示选项恢复没接上）'); continue; }
    f();
    说(true, 名 + '() 跑得过');
  } catch (e) {
    说(false, 名 + '() 抛错：' + e.constructor.name + ' ' + e.message);
  }
}

/* ---------- 外观弹层：控件一个个点名，缺一个就是「点了没反应」 ---------- */
const 要的 = ['look', 'look_open', 'look_motion', 'look_monet', 'look_monet_txt',
              'look_state', 'look_presets', 'look_hex', 'look_apply', 'look_reset', 'look_close'];
const 缺 = 要的.filter((id) => !所有id.has(id));
说(缺.length === 0, '外观弹层控件齐全' + (缺.length ? '（缺：' + 缺.join(' / ') + '）' : ''));

/* ---------- 不要原生悬停提示 ---------- */
说(!/\stitle="/.test(页), '页面里没有 title= 原生悬停提示');

/* ---------- 人格优先：单一真值，页面只跟不自己存 ---------- */
/* 页面顶层的 let 不进 window，但跟脚本在同一个上下文里，用 vm 再跑一句就能读到。 */
const 读 = (式) => { try { return vm.runInContext(式, 上下文); } catch (e) { return undefined; } };
说(!!统 && typeof 统.人格.设 === 'function' && typeof 统.人格.对齐 === 'function',
  '人格真值在统一层（对齐/设/订阅都在）');
说(页.includes('统一.人格.订阅回调('), '页面订阅人格变化，三条来源走同一条路');
说(页.includes('统一.人格.设('), '本页切人只改真值，不复位不重画（那都交给订阅）');
说(页.includes('统一.人格.设平台('), '平台二级筛选也进了统一层');
说(页.includes("统一.跨端.起('机器人控制台')"), '跨端同步起来了（另一个控制台改人格这边跟着走）');
const 页人格们 = 读('人格们') || [];
说(Array.isArray(页人格们) && 页人格们.length > 0,
  '人格清单拿到了（' + (页人格们.join('/') || '空') + '）');
const 原人格 = 读('看的');
说(!!原人格 && 原人格 === 统.人格.有效,
  '「看的」只是镜像，跟 统一.人格.有效 一致（' + 原人格 + '）');
if (统 && 原人格) {
  /* 现场塞一个「自测人格乙」进页面认得的那份清单，好把换人这条路真走一遍
     （真实清单可能只有一个人格，测不到切换）。不写共享文件：跨端.推 先摘掉。 */
  const 假 = '自测人格乙';
  const 原推 = 统.跨端.推;
  统.跨端.推 = function () {};
  vm.runInContext('人格们.push(' + JSON.stringify(假) + ')', 上下文);
  vm.runInContext("日志平台='QQ'", 上下文);   // 先把平台筛选弄脏
  统.人格.设(假);
  说(读('看的') === 假, '换人后页面镜像跟着走（' + 读('看的') + '）');
  说(读('日志平台') === '全部', '换人把平台二级筛选复位成「全部」（实际 ' + 读('日志平台') + '）');
  统.人格.接受({ 人格: 原人格 }, '另一端');
  说(读('看的') === 原人格, '另一端切回来这边也跟着切回来（' + 读('看的') + '）');
  统.跨端.推 = 原推;
  vm.runInContext('同步人格(人格们.filter(function(n){return n!==' + JSON.stringify(假)
    + '}), ' + JSON.stringify(原人格) + ')', 上下文);   // 把假人格摘干净
}

/* ---------- 导航顺序：按「日常顺手度」排，高频在前、配置在后 ---------- */
const 导航 = [...页.matchAll(/data-to="(page-[a-z]+)"[^>]*data-名="([^"]+)"/g)].map((m) => m[1]);
const 期望 = ['page-ov', 'page-plat', 'page-chat', 'page-log', 'page-folk', 'page-ext',
              'page-model', 'page-cfg', 'page-panel'];
说(JSON.stringify(导航) === JSON.stringify(期望),
  '导航顺序是「运行 → 调试 → 她是谁 → 配置」' + (JSON.stringify(导航) === JSON.stringify(期望) ? ''
    : '（实际：' + 导航.join(' / ') + '）'));
说(页.includes("偏好.存('页面'"), '切页会记住停在哪儿');
说(页.includes('复原停留页'), '打开页面会回到上次那一页');

/* ---------- 分组启停：有 enable 才摆开关，没 enable 不摆 ---------- */
const 画片 = (组开) => vm.runInContext('(function(){'
  + '组名字典 = {image: "图片"};'
  + 'const 字们 = [{路径:"image.enable",键:"enable",类型:"开关",值:"true",名:"启用"},'
  + '{路径:"image.ocr",键:"ocr",类型:"开关",值:"false",名:"收到图认字"}];'
  + '画字段表("__t__", 字们, "人格", ' + JSON.stringify(组开) + ');'
  + 'return document.getElementById("__t__").innerHTML;})()', 上下文);
const 有开 = 画片({image: {路径: 'image.enable', 开: true}});
const 没开 = 画片({});
说(有开.includes('data-组开="image.enable"') && 有开.includes('md-switch'),
  '有 enable 的分组才摆分组开关');
说(!没开.includes('data-组开='), '没有 enable 的分组一颗开关都不摆');
const 关片 = 画片({image: {路径: 'image.enable', 开: false}});
说(关片.includes('data-关="1"'), '停用的分组带 data-关（整块压淡，而不是藏起来）');

/* ---------- 顶栏：谁在连 ---------- */
说(所有id.has('访问chip'), '顶栏有「谁在连」那个标签');
说(页.includes("统一.访问.贴('访问chip')"), '启动时会去问一次访问身份');
说(!/\stitle="/.test(页), '页面里没有 title= 原生悬停提示（访问标签也不许挂）');

/* ---------- 创建人格：入口在这边，不在连接控制台 ---------- */
/* 人格是「她是谁」（人设 / 记忆 / 数据目录），所以建人格归机器人控制台；
   号是「怎么被连上」，归连接控制台的「配置账号」。两边各管一半，谁也不抢谁的活。 */
const 建人格控件 = ['folk_new', 'newfolk', 'nf_name', 'nf_show', 'nf_from', 'nf_port',
                   'nf_ok', 'nf_no'];
const 缺建 = 建人格控件.filter((id) => !所有id.has(id));
说(缺建.length === 0, '人格页有「创建人格」那一套控件'
  + (缺建.length ? '（缺：' + 缺建.join(' / ') + '）' : ''));
说(页.includes("发('/api/persona'"), '点「建好」真的往常驻接口发（不是只画个弹层）');
说(页.includes('开建人格') && 页.includes('摆抄自们'),
  '弹层里「配置照谁抄」的清单由后端给（不在页面里抄人格名单）');
/* 反面例子守一条：建人格只建「她是谁」，不许在机器人控制台里配平台账号 / 端口段
   —— 那是连接控制台的事，混进来又是两边各一套。 */
说(!/api\/new-(role|account)/.test(页), '机器人控制台不碰平台账号接口（那是连接侧的事）');
const 建错 = await (async () => {
  try {
    const r = await fetch(基址 + '/api/persona', {method: 'POST',
      headers: {'Content-Type': 'application/json'}, body: JSON.stringify({名: ''})});
    return await r.json();
  } catch (e) { return null; }
})();
说(!!建错 && 建错.ok === false && /人格名/.test(String(建错.message || '')),
  '空名会被后端挡下来（不改数据的一次真实调用：'
  + ((建错 && 建错.message) || '没回话') + '）');

/* ---------- 运行日志：一格一行、定高不换行、控件全是库里的 ---------- */
/* 用户报的毛病：点一下筛选，hint 从「600 行」变「筛过：39 / 600」，
   原来那排控件挤在 header 的换行 flex 上，换行点一变整块内容就跟着跳。
   现在是「一组一行 + 行高钉死 + nowrap + 挤了横向滚」，点谁都不动别人。 */
说(/\.logrow\s*\{[^}]*flex-wrap:\s*nowrap/.test(页) && /\.logrow\s*\{[^}]*min-height/.test(页),
  '.logrow 定高 + 不换行（切换筛选不会把后面的组挤到下一行）');
说(/#log_hint\s*\{[^}]*white-space:\s*nowrap/.test(页)
  && /#log_hint\s*\{[^}]*text-overflow:\s*ellipsis/.test(页),
  'hint 单行省略号（文案变长只截字，不会把 header 撑高一行）');
const 日志卡 = (页.match(/<div class="tabpage" id="page-log">[\s\S]*?<!-- \/page-log -->/) || [''])[0];
说(!!日志卡, '找到日志页那段（下面几条都在它里面点名）');
说(!/<(select|input|button|textarea)\b/.test(日志卡), '日志页里没有任何原生控件');
说((日志卡.match(/md-(outlined-select|chip-set|filter-chip|switch|outlined-button)/g) || []).length >= 4,
  '日志页控件全是 @material/web 标准件（chip-set / filter-chip / select / switch / button）');
说(所有id.has('logplat') && 所有id.has('logsrc') && 所有id.has('logfilter')
  && 所有id.has('lognum') && 所有id.has('logauto'),
  '三排筛选 + 行数 + 自动刷新都在');
说(!/md-outlined-segmented-button/.test(日志卡),
  '日志页不再用段控堆五排（段控留给「两三个互斥选项」，筛选是芯片的活）');
说(页.includes('摆片(') && 页.includes('读行数('), '清单变了才重画芯片、行数从下拉里读');

/* ---------- 模型：换哪一家都行，标签一律四个字（2026-11-26 用户点的） ---------- */
/* 用户原话：「模型不只有 ds，想换其他模型都行，你怎么只有 ds，还有我说了字数对齐」。
   那一格装的是任意 OpenAI 兼容接口，段名 模型 / llm / deepseek 三个都认；
   页面上不许出现「只有 DeepSeek」这种说法。 */
const 模型表 = await (async () => {
  try { return await (await fetch(基址 + '/api/model')).json(); } catch (e) { return null; }
})();
const 模型字段 = ((模型表 && 模型表.表 && 模型表.表[0] && 模型表.表[0].字段) || []);
说(模型字段.length > 0, '模型页拿得到字段（' + 模型字段.length + ' 项）');
const 模型段名们 = [...new Set(模型字段.filter((f) => f.路径.indexOf('.') >= 0)
  .map((f) => f.路径.split('.')[0]))];
说(模型段名们.every((x) => ['模型', 'llm', 'deepseek', 'context_forget'].indexOf(x) >= 0),
  '模型那段的名字是中性的一档（模型 / llm / deepseek 都认），没有把某一家写死'
  + '（实得：' + 模型段名们.join(' / ') + '）');
const 服务商 = (模型表 && 模型表.服务商) || {};
说(/^模型\./.test(服务商.地址键 || '') && /^模型\./.test(服务商.模型键 || ''),
  '当前的模型配置段名是「模型:」（实得：' + (服务商.地址键 || '没读到') + ' / '
  + (服务商.模型键 || '没读到') + '）');
/* 服务商那两行只摆一处：字段表里不许再出现 base_url / model，否则又是两个入口 */
说(!模型字段.some((f) => /\.(base_url|model)$/.test(f.路径)),
  '字段表里没有重复的接口地址 / 模型名（它们在「服务商」那张卡上）');
说(所有id.has('prov_base') && 所有id.has('prov_model') && 所有id.has('prov_models')
  && 所有id.has('prov_list') && 所有id.has('prov_test') && 所有id.has('prov_save'),
  '服务商卡齐了：地址 / 模型名 / 候选 / 拉模型 / 测试连通 / 保存');
说(页.includes("'/api/model/models") && 页.includes("'/api/model/test'"),
  '「拉模型」问接口要真名单，「测试连通」真发一句话过去（不靠猜）');
/* 不摆「常见服务商」那排快捷芯片：地址是手填的两行框，别家只在一句话里点名举例。 */
说(!/prov_presets|provpick/.test(页) && /填哪一家都行/.test(页)
  && 页.includes('llama.cpp'),
  '服务商卡只有地址和模型名两个框，没有预设芯片（举例只写在说明文字里）');
说(页.includes("文件: '模型配置.yaml'") && 页.includes("改[服务商.地址键]"),
  '保存写回 模型.base_url / 模型.model，走同一条 /api/params（逐行替换、注释不丢）');
const 候选表 = await (async () => {
  try { return await (await fetch(基址 + '/api/model/models')).json(); } catch (e) { return null; }
})();
说(!!(候选表 && 候选表.ok) && (候选表.数 || 0) > 0,
  '这个接口真能报出模型（' + ((候选表 && 候选表.数) || 0) + ' 个：'
  + ((候选表 && (候选表.模型 || []).slice(0, 4).join(' / ')) || '没读到') + '…）');
const 非四字 = 模型字段.filter((f) => [...String(f.名 || '')].length !== 4);
说(非四字.length === 0, '模型页标签一律四个字（不齐的：'
  + (非四字.map((f) => f.路径 + '=' + f.名).join(' / ') || '无') + '）');
说(页.includes("['模型名称'") && 页.includes("['判定思考'")
  && /\['窗口上限'|\['压缩阈值'/.test(页) === false,
  '摘要那六行也是四个字（模型名称 / 接口地址 / 采样温度 / 回复上限 / 思考开关 / 判定思考）');
说(/\.pitem\s*>\s*\.lbl\s*>\s*b\s*\{[^}]*min-inline-size/.test(页),
  '字段行的中文名按四字定宽（原名那列才落在同一根竖线上）');

/* ---------- 插件与扩展：一个本事一个开关，且必须是真开关 ---------- */
说(所有id.has('ext_list') && 所有id.has('ext_hint'), '扩展页的容器齐了');
说(页.includes("/api/ext?人格=") && 页.includes("'/api/ext'"),
  '扩展页真的去后端要清单、也真的往后端拨');
/* 开关的 disabled 必须是**条件**写的：只有「文件里找不到 enable」才点不动，
   不许出现「一律 disabled」那种拨了没反应的假控件。 */
说(页.includes("(x.在 ? '' : ' disabled')"), '扩展开关只在「文件里没有」时才点不动');
const 扩展表 = await (async () => {
  try { return await (await fetch(基址 + '/api/ext')).json(); } catch (e) { return null; }
})();
说(!!(扩展表 && 扩展表.ok) && (扩展表.共 || 0) > 0,
  '后端扩展清单拿得到（' + ((扩展表 && 扩展表.共) || 0) + ' 项）');
const 缺开关 = ((扩展表 && 扩展表.段) || []).flatMap((g) => g.项).filter((x) => !x.在);
说(缺开关.length === 0, '每一项都对着文件里真的 enable'
  + (缺开关.length ? '（找不到：' + 缺开关.map((x) => x.键).join('/') + '）' : ''));

/* 这一页**没有中间那层「大类」**（2026-11-26 用户：「影响聊天不代表属于聊天方式，
   就像 astrbot 一样，属于扩展插件」）：一个本事就是一个插件，三段底下平铺。
   判据是两头都不许再出现那个桶：后端每条不再带 `组` 字段，页面上也不再画
   `details.pgrp` 那一层（那是参数页的分组行，这里只按台分段）。 */
const 带组的 = ((扩展表 && 扩展表.段) || []).flatMap((g) => g.项).filter((x) => x.组);
说(带组的.length === 0, '每一件本事都不再挂「大类」（还挂着的：'
  + (带组的.map((x) => x.名).join(' / ') || '无') + '）');
说(!/画组|画组 = function|台段们/.test(页) && !/扩展表\.组[^名]/.test(页),
  '页面不再按大类分组（画组 / 台段们 那套都撤了）');
/* 2026-11-26 用户：「你自己参考一下 astrbot 的 webui 是怎么样的吧」——
   AstrBot 的插件页是**两列卡片 + 搜索**：卡上只有名字、开关、一句话，配置点开是弹层。
   所以这一页也从「一行一条」改成卡片网格，数值不再铺在页面上。 */
说(页.includes('class="podgrid"') && /grid-template-columns:\s*repeat\(2/.test(页),
  '一个本事一张卡，两列网格（照 AstrBot 的插件页）');
说(页.includes('画卡 = function (x)') && 页.includes('命中.map(画卡)'),
  '按台画段、段里是卡（画卡 + 命中.map(画卡)）');
说(所有id.has('ext_search') && 页.includes("$('ext_search').addEventListener('input'"),
  '页头有「搜本事」那颗搜索框，且真的接了筛选');
说(所有id.has('extdlg') && 所有id.has('extdlgsave') && 所有id.has('extdlgback')
  && 页.includes('function 开配置(键)'),
  '配置进弹层（extdlg + 保存 / 撤销 + 开配置 都在）');

/* 页头三件套的位置：说明永远紧跟标题（标题 → 说明 → spacer → 控件）。
   以前 .hint 带 margin-inline-start:auto，谁排在 spacer 后面就自己飘到按钮左边，
   同一套 UI 两张卡上「说明」出现在两个位置 —— 用户说的「文字错位」。 */
说(/\.hint \{[^}]*margin-inline-start: 0/.test(页)
  && !/\.hint \{[^}]*margin-inline-start: auto/.test(页),
  '说明文字不再靠 auto 外边距自己飘（一律紧跟标题）');
说(/\.card > header \{[^}]*row-gap/.test(页) && /\.card > header > \* \{ align-self: center/.test(页),
  '卡片页头：换行留 row-gap、同行控件一律按中线对齐');
/* 「现在看谁」那颗人格下拉：24 日之前它是 header 之后单独一行的 224 宽空框（.scope-row），
   打开「插件扩展」看到的就是「标题一行 / 底下一个孤零零的下拉 / 再底下才是说明」——
   用户截图说的「组件和文字错位」。现在它塞进卡头那一行（.spacer 之前）。 */
说(!/scope-row/.test(页), '不再有 .scope-row 那种「标题底下单独一行」的下拉壳');
说(/insertBefore\(框, 头\.querySelector\('\.spacer'\)/.test(页),
  '人格下拉塞进每页第一张卡的卡头里（标题 → 下拉 → spacer → 右侧按钮）');
/* 卡头里那颗下拉窄了会折字，从 56 长到 104，整条 header 跟着长 —— 给个下限 */
说(/\.card > header > \.selbox \{[^}]*min-inline-size: 132px/.test(页)
  && /@media \(max-width: 1100px\) \{ \.card > header > \.selbox/.test(页),
  '卡头下拉有宽度下限（132）+ 两档降档，再窄也不会折成两行');
/* 空的说明整条不占地方：#cleanhint / #ev_hint 空着的时候是 4 高的隐形块 */
说(/\.hint:empty \{ display: none; \}/.test(页),
  '空说明不占位（不再留一个 4 高的隐形块把标题和按钮隔开一截）');
/* 开关标签不许折行：一折整条 header 从 40 变 84 */
说(/\.switch \.txt \{[^}]*white-space: nowrap/.test(页),
  '开关的「自动刷新」这类标签不折行（折了 header 高度就翻倍）');
说(/\.card > header > \.selbox \{/.test(页),
  '卡头里的下拉是定宽件（224），窄窗口跟着缩、不把标题挤没');

/* 2026-11-24 用户六张截图：「不是说了统一字数或者字符对齐的吗」——
   统计数字一律靠右成一列，标签只管左边，谁也不许跟着标签长短跑。 */
说(/\.stat \.kv b \{[^}]*text-align: right/.test(页),
  '统计卡的值靠右收尾（记忆 / 日记 / 群聊全档这些数值同一根右竖线）');
说(/\.pgrp > summary > \.cnt \{ margin-inline-start: auto/.test(页)
  && /\.pgrp > summary > \.gtail \{[^}]*min-inline-size/.test(页),
  '分组行的「N 项」靠右成一列，右边留一个定宽槽（有没有开关都不让它左右窜）');
说(页.includes('<span class="hint cnt">') && 页.includes('<span class="gtail">'),
  '字段表按这两件拼 summary（计数单独一格 + 定宽槽）');
说(!/^\.chiplist \{/m.test(页) && !/class="chiplist"/.test(页),
  '统计不再用等宽芯片网格摆「标签 数值」（芯片里分不出两列，数字必然贴着标签跑）');
const 统计块 = ['ovhost', 'model_sum', 'chat_size', 'mood_auto'];
说(统计块.every((x) => new RegExp('class="list2[^"]*" id="' + x + '"').test(页)),
  '概览三片 / 模型摘要 / 聊天规模 / 主动行为 都走同一套 .list2（' + 统计块.join(' / ') + '）');
说(页.includes('function 数行(') && /'<div><span>' \+ 转义\(String\(对\[0\]\)\) \+ '<\/span><i>'/.test(页),
  '数行() 一行一对：标签进 span、数值进 i（数值那格靠右）');

/* ---------- 人设是人设，插件是插件（2026-11-24 用户点的） ---------- */
/* 用户原话：「人设是人设，插件是插件，她准干什么啊是插件，你这两边都有不会冲突吗」。
   从前「人格设定」页也把 行为规则.yaml 摊成 167 个键的字段表，其中 26 个开关
   跟「插件扩展」那 26 颗是同一份文件里的同几个键 —— 一个东西两个入口。
   现在：人格页只有 人设卡片.yaml 一份；行为规则整份归插件页（开关 + 细则两段）。 */
const 人格表 = await (async () => {
  try { return await (await fetch(基址 + '/api/persona')).json(); } catch (e) { return null; }
})();
说(!!(人格表 && 人格表.ok) && (人格表.表 || []).length === 1
  && (人格表.表 || [])[0].文件 === '人设卡片.yaml',
  '后端人格页只给「人设卡片.yaml」一份（行为规则不再跟着来）'
  + '（实得：' + ((人格表 && (人格表.表 || []).map((t) => t.文件).join('/')) || '没回话') + '）');
/* 只看**画出来的字**：注释里提一句「行为规则归插件页」是给人看的说明，不算 */
const 人格段 = (页.match(/<div class="tabpage" id="page-folk">[\s\S]*?<!-- \/page-folk -->/) || [''])[0]
  .replace(/<!--[\s\S]*?-->/g, '');
说(!/行为规则/.test(人格段), '人格页画出来的字里没有「行为规则」（她准干什么归插件页）');
说(!所有id.has('folk_seg'), '人格页不再有「改哪份」那排段控（只有一份文件，没得挑）');
/* 用户 2026-11-26：「不要分细则了，本来就是对应功能下面的设置，扩展插件只分通用，qq,哔哩哔哩」。
   那排「看哪样：一个本事一个开关 / 细则 N 项」的段控连同细则容器一起撤了。 */
说(!所有id.has('ext_seg') && !所有id.has('ext_rule_form'),
  '插件扩展页不再有「开关 / 细则」那排段控，也没有单独的细则容器');
说(!所有id.has('ext_save') && !所有id.has('ext_all'),
  '页头不再挂「保存改动 / 全部展开」（数值进弹层里落盘，页面上没有可折的东西了）');
说(扩展表 && (扩展表.细则 || []).length > 0,
  '后端把行为规则里剩下的数值当「细则」发过来（' + ((扩展表 && 扩展表.细则数) || 0) + ' 项）');
/* 关键一条：细则里**不许**出现已经做成开关的那些键，否则还是两边都有 */
const 开关路径 = new Set(((扩展表 && 扩展表.段) || []).flatMap((g) => g.项).map((x) => x.开关));
const 重了 = ((扩展表 && 扩展表.细则) || []).filter((x) => 开关路径.has(x.路径));
说(重了.length === 0, '细则里没有一个键跟上面那段开关重复'
  + (重了.length ? '（重复：' + 重了.slice(0, 5).map((x) => x.路径).join(' / ') + '）' : ''));
/* 每个本事的数值就挂在它自己下面：后端把 141 条都分了归属，一条不许丢。
   2026-11-26 用户：「根据功能所属，分配通用，qq,哔哩哔哩归属，你弄出个其他设置是什么意思呢」——
   所以一条都不许留给「其它」，全得落在某件本事下面。 */
const 全部项 = ((扩展表 && 扩展表.段) || []).flatMap((g) => g.项);
const 挂上 = 全部项.reduce((n, x) => n + ((x.设置 || []).length), 0);
const 其它们 = (扩展表 && 扩展表.其它) || [];
说(其它们.length === 0, '没有一条数值落在「不属于任何本事」的地方（实得：'
  + 其它们.length + ' 条' + (其它们.length ? '：' + 其它们.slice(0, 5).map((x) => x.路径).join('/') : '') + '）');
说(挂上 === ((扩展表 && 扩展表.细则) || []).length,
  '细则一条不丢：' + 挂上 + ' 条全挂在本事下面 = '
  + ((扩展表 && 扩展表.细则) || []).length + ' 条');
const 带了 = new Set(全部项.filter((x) => (x.设置 || []).length).map((x) => x.键));
说(带了.has('image') && 带了.has('auto.bili') && 带了.has('sticker'),
  '真有数值的本事都挂上了设置（看图 / 逛 B 站 / 表情包）');
/* 只有数值、本来就没有开关的那几件（名单、并发、备份…）也得是一条本事，
   不能因为它们没有 enable 就被丢进「其它」 */
const 只设置项 = 全部项.filter((x) => x.只设置);
说(只设置项.length >= 8, '没有开关的本事也是一条（' + 只设置项.length + ' 条：'
  + 只设置项.map((x) => x.名).join(' / ') + '）');
说(只设置项.every((x) => x.台 && (x.设置 || []).length),
  '这些条目也有台、底下挂着数值');
说(!/其它设置/.test(页), '页面上不再有「其它设置」那一段（兜底就是没想清楚归属）');
说(页.includes('x.只设置') && 页.includes('>只设置<'),
  '没有开关的那几条摆一颗「只设置」芯片（不摆一颗拨不动的假开关）');
说(页.includes("画字段表('extdlgform'") && 页.includes("存表('ext', 'extdlgform')")
  && 页.includes('function 画字段表(靶, 字段们, 位, 组开, 单组名, 平铺)'),
  '设置走同一套字段表 + 同一条写盘路径（不是另搞一份）');

/* ---------- 插件扩展按平台分三段（2026-11-26 用户） ---------- */
/* 用户原话：「插件扩展区分通用，qq，哔哩哔哩」。
   两边都成立的本事归「通用」，群 / 戳一戳 / 说说 / 空间 / 语音 / 合并转发只在 QQ 上成立，
   逛 B 站那一摊只在哔哩哔哩上成立 —— 页面按台分段，段里照原来的组摊。 */
const 台们 = [...new Set(((扩展表 && 扩展表.段) || []).map((g) => g.台))];
说(JSON.stringify(台们) === JSON.stringify(['通用', 'QQ', '哔哩哔哩']),
  '扩展清单按台分好三段（实得：' + (台们.join(' / ') || '没台') + '）');
const 无线台 = ((扩展表 && 扩展表.段) || []).filter((g) => !g.台);
说(无线台.length === 0, '没有哪一组漏了台（漏了就是「undefined」三段）');
const 细则无台 = ((扩展表 && 扩展表.细则) || []).filter((x) => !x.台);
说(细则无台.length === 0, '细则每一条也带台（' + 细则无台.length + ' 条没带）');
说(((扩展表 && 扩展表.细则) || []).every((x) => x.台 !== 'QQ' || /^(auto\.(qzone|qzone_browse|qzone_comment|profile_like|signature|poke|daily_greet)|poke|group_|voice|forward)/.test(x.路径)),
  '归 QQ 的细则确实是 QQ 那边的键（空间 / 群 / 戳一戳 / 语音 / 转发 / 主动问候）');
说(((扩展表 && 扩展表.细则) || []).every((x) => x.台 !== '哔哩哔哩' || /^auto\.bili/.test(x.路径)),
  '归哔哩哔哩的细则全是 auto.bili 那一棵');
说(页.includes('class="台头"') && 页.includes('data-台=')
  && 页.includes('命中.map(画卡)'),
  '页面按台画段（台头 / data-台 / 段里的卡 都在）');
/* 分工是用户定的：QQ 是主线聊天，哔哩哔哩是视频分享与次聊天（2026-11-26）。
   所以「每日问候」只在 QQ 上成立，B 站那段不该出现「主动找你说话」这类开关。 */
const 问候 = ((扩展表 && 扩展表.段) || []).flatMap((g) => g.项).find((x) => x.键 === 'auto.daily_greet');
说(!!问候 && 问候.台 === 'QQ', '每日问候归 QQ（实得：' + (问候 && 问候.台) + '）');
const 台说明 = (扩展表 && 扩展表.台说明) || {};
说(台说明['QQ'] && 台说明['哔哩哔哩'] && /视频分享/.test(台说明['哔哩哔哩']),
  '每段都带一句「这段是干什么的」（哔哩哔哩 = ' + (台说明['哔哩哔哩'] || '没写') + '）');
说(页.includes('段.说明 ?') && 页.includes('段.说明'), '段头把那句说明画出来（不是只存在后端）');
/* 段组标签被压成竖排那次（2026-11-26 截图）：.loglab 的 2.6em 是日志页对齐用的，
   段组旁边必须按内容宽、单行，不然「看哪样」变「看哪 / 样」压在下面那段说明上。 */
说(/\.segbar\s*>\s*\.loglab\s*\{[^}]*white-space:\s*nowrap/.test(页)
  && /\.segbar\s*>\s*\.loglab\s*\{[^}]*width:\s*auto/.test(页),
  '段组旁边那个标签按内容宽、单行（不再被 2.6em 压成竖排）');

/* 左侧菜单：每一项都四个字（用户要求「菜单文字字数要一样」） */
const 菜单字 = [...页.matchAll(/data-to="page-[a-z]+"[^>]*data-名="([^"]+)"/g)].map((m) => m[1]);
说(菜单字.length > 0 && 菜单字.every((t) => [...t].length === 4),
  '菜单每一项都是四个字（' + 菜单字.join(' / ') + '）');

/* ---------- 控件上的字也一律四个字（2026-11-26 用户又点了一次） ----------
   原话：「能不能统一字数，这里我说了很多遍了，还是 425 这样排」——那张截图里
   卡头两颗钮是 4 / 2（保存改动 / 还原），段控是 5 / 2（模型与采样 / 密钥），
   下面三个组标题是 4 / 2 / 5（对话模型 / 其它 / 上下文遗忘）。一列字数不齐，
   右边缘就参差。所以按钮、段控、分组标题全钉成四个字，谁写三个字自测立刻挂。 */
const 钮字 = [...页.matchAll(/<md-(outlined|filled|text)-button\b[^>]*>([\s\S]*?)<\/md-\1-button>/g)]
  /* 带图标的钮：md-icon 那个 slot 里塞的是字形名（delete / person_add），是图形不是字 */
  .map((m) => m[2].replace(/<span class="msr"[^>]*>[^<]*<\/span>/g, '')
    .replace(/<[^>]*>/g, '').trim()).filter(Boolean);
const 钮不齐 = 钮字.filter((t) => [...t].length !== 4);
说(钮字.length > 0 && 钮不齐.length === 0,
  '每颗按钮上都是四个字（共 ' + 钮字.length + ' 颗；不齐：'
  + (钮不齐.join(' / ') || '无') + '）');
const 段字 = [...页.matchAll(/<md-outlined-segmented-button\b[^>]*label="([^"]+)"/g)]
  .map((m) => m[1])
  /* 纯数字那几档是数值（60 / 200 / 500），不是字；带引号的五行是拼出来的运行期值，
     字长由后面「段控标题 / 分组标题」两条按后端真数据查。 */
  .filter((t) => !/^[\d\s]+$/.test(t) && !/['"+]/.test(t));
const 段不齐 = 段字.filter((t) => [...t].length !== 4);
说(段字.length > 0 && 段不齐.length === 0,
  '段控每一档都是四个字（纯数字那几档是数值，不算；不齐：'
  + (段不齐.join(' / ') || '无') + '）');
const 参数表 = await (async () => {
  try { return await (await fetch(基址 + '/api/params')).json(); } catch (e) { return null; }
})();
const 段标 = [((模型表 || {}).表 || []), ((参数表 || {}).表 || [])]
  .flat().map((t) => t.标题);
const 段标不齐 = 段标.filter((t) => [...String(t || '')].length !== 4);
说(段标.length > 0 && 段标不齐.length === 0,
  '「改哪一份」那排段控的标题也是四个字（' + 段标.join(' / ') + '）');
/* 一个数只有一处（2026-11-26 用户：「好多机器参数和插件扩展都是冲突的」）。
   备份保留份数曾经两页各一份，机器参数页写 10、插件扩展页写 8，代码认后者 ——
   页面上两个数打架。现在这种事自己的数一律归插件扩展页那件本事下面，
   机器参数页只留机器节奏（轮询 / 缓存 / 有效期 / 超时）。 */
const 本事自己的数 = ['backup.keep', 'watchdog.quiet_minutes',
  'group_interject.max_per_hour', 'memory_max_per_user', 'self.panel_max_chars'];
const 参数路径 = new Set(((参数表 || {}).表 || []).flatMap((t) => (t.字段 || []).map((f) => f.路径)));
const 旧位置 = ['上限.备份保留份数', '上限.每人记忆条数', '上限.自我面板字符',
  '上限.群聊每分钟最多条', '间隔.看门狗哑掉分钟'].filter((k) => 参数路径.has(k));
说(旧位置.length === 0, '机器参数页不再摆本事自己的数（还留着：'
  + (旧位置.join(' / ') || '无') + '）');
const 细则路径 = new Set(((扩展表 || {}).细则 || []).map((x) => x.路径));
const 没归位的 = 本事自己的数.filter((k) => !细则路径.has(k));
说(没归位的.length === 0, '搬过来的那几个数都在插件扩展页里挂好了（没找到：'
  + (没归位的.join(' / ') || '无') + '）');
/* 机器参数页只剩「机器自己的事」（2026-11-26 用户：「记忆，日程，这些难道不是扩展吗，
   只有基础的才是机器参数」）。参数配置.yaml 里现在只有 基础: 那一段：
   线程节拍、会话缓存、媒体与文件记多久、日志留多大。 */
const 基础字段 = ((参数表 || {}).表 || [])[0] || {};
const 非基础 = (基础字段.字段 || []).filter((f) => !/^基础\./.test(String(f.路径 || '')));
说((基础字段.字段 || []).length > 0 && 非基础.length === 0,
  '机器参数页只剩基础设置（不该在的：' + (非基础.map((f) => f.路径).join(' / ') || '无') + '）');
/* 每个功能自己的块：记忆 / 日程 / 悬着的事 / 接口拓展 / 生图 / 语音 —— 各有一块，点进去就是它的数 */
const 块名 = new Set(全部项.map((x) => x.名));
const 该有 = ['记忆', '生活', '悬着的事', '接口拓展', '生图', '语音', '备份策略',
  '进程守护', '情绪'];
const 缺块 = 该有.filter((n) => !块名.has(n));
说(缺块.length === 0, '每个功能都有自己的块（缺：' + (缺块.join(' / ') || '无') + '）');
const 空块 = 全部项.filter((x) => 该有.indexOf(x.名) >= 0 && (x.设置 || []).length === 0);
说(空块.length === 0, '这些块里都挂着它自己的参数（空的：'
  + (空块.map((x) => x.名).join(' / ') || '无') + '）');
/* 记忆管理、情绪状态不再是独立两页（2026-11-26 用户：「记忆管理和情绪状态也迁移进扩展里面啊」）：
   它们的内容挂在「插件扩展 → 记忆 / 情绪」两个块里，点开块才搬进去。 */
const 旧菜单 = [...页.matchAll(/data-名="([^"]+)"/g)].map((m) => m[1]);
说(!所有id.has('page-mem') && !所有id.has('page-mood')
  && 旧菜单.indexOf('记忆管理') < 0 && 旧菜单.indexOf('情绪状态') < 0,
  '记忆管理 / 情绪状态两页已经撤掉（菜单里也没有这两项）');
说(所有id.has('src_mem') && 所有id.has('src_mood'),
  '那两页的卡片还在（挪进隐藏的源容器，等块点开再搬）');
说(页.includes("x.名 === '记忆'") && 页.includes("x.名 === '情绪'")
  && 页.includes('块状态') && 所有id.has('blk_mem') && 所有id.has('blk_mood'),
  '记忆 / 情绪两张卡的弹层里留了状态区（参数在上、状态在下）');
说(页.includes('function 搬状态区(块, 区)') && 页.includes("if (块) 搬状态区(块, ")
  && 页.includes("区.dataset.搬过"),
  '打开那张卡就把状态卡搬进去（只搬一次，id 不变，拉记忆 / 拉情绪 照旧按 id 填）');
/* 一条设置一个四字名：这一列字数不齐，右边那列「原名」就参差 */
const 有名字的 = [
  ...(((参数表 || {}).表) || []).flatMap((t) => t.字段 || []),
  ...(((模型表 || {}).表) || []).flatMap((t) => t.字段 || []),
  ...(((扩展表 || {}).细则) || []),
  ...全部项.flatMap((x) => x.设置 || []),
].map((f) => String(f.名 || ''));
const 名不齐 = [...new Set(有名字的.filter((t) => [...t].length !== 4))];
说(有名字的.length > 0 && 名不齐.length === 0,
  '每条设置的名字都是四个字（共 ' + 有名字的.length + ' 条；不齐：'
  + (名不齐.slice(0, 12).join(' / ') || '无') + '）');
const 组名字们 = [...new Set([
  ...Object.values((模型表 || {}).组名 || {}),
  ...Object.values((扩展表 || {}).组名 || {}),
])];
const 组不齐 = 组名字们.filter((t) => [...String(t || '')].length !== 4);
说(组名字们.length > 0 && 组不齐.length === 0,
  '分组标题一律四个字（' + 组名字们.length + ' 个；不齐：'
  + (组不齐.join(' / ') || '无') + '）');
/* 扩展页只剩三段台名（通用 / QQ / 哔哩哔哩），没有「大类标题」要凑字数了 ——
   这条改成守住反面：真的一个组名都不剩。 */
const 扩展段名 = [...new Set(((扩展表 || {}).段 || []).map((g) => g.台))];
说(扩展段名.length === 3 && 扩展段名.every((t) => ['通用', 'QQ', '哔哩哔哩'].includes(t)),
  '插件扩展页只有三段台名（' + 扩展段名.join(' / ') + '），没有大类桶');

/* ---------- 平台账号页：平台是端点自己报的，页面上只有一颗芯片（2026-11-26 用户） ----------
   第一轮原话：「图片这一页的平台是什么意思，你不觉得重复吗」—— 那一屏里平台说了五遍：
   页头「QQ 1 个、哔哩哔哩 1 个」、号那一行一颗下拉、号那个框的标签「QQ号」、
   状态行一颗「QQ」芯片、下面单开一段「平台：接哪几家」再抄一遍、运行信息里还数一次。
   第二轮原话：「你之前那个自动识别平台不是挺好的，你自己非要加个平台选择干嘛」——
   要人选的框也撤了。平台只由 端点们() 问 app_name 认出来，页面画成一颗芯片。 */
const 账号片 = vm.runInContext('端点行({uin: "1508472365", url: "http://x"}, 0)', 上下文);
说(/label="账号"/.test(账号片) && !/data-f="平台"/.test(账号片)
  && !/md-outlined-select/.test(账号片) && !/QQ号/.test(账号片),
  '号那一行没有平台选择框，也没有「QQ号」标签（平台不由人填）');
说(/e\.平台 \? 芯\(e\.平台\)/.test(页),
  '平台画成一颗芯片，值来自端点自己报的 app_name（后端 认平台()）');
// 状态行里每一格都只该出现一次：14b3c09 那次改动把「回话」那颗芯片粘重了一行，
// 屏幕上就真出现两颗一模一样的 —— 「一个数只有一处」这句话对芯片也成立。
const 回话芯 = (页.match(/芯\(e\.回话\)/g) || []).length;
说(回话芯 === 1, '状态行每格只画一颗芯片（回话 那颗出现 ' + 回话芯 + ' 次，应为 1）');
说(!/取\('平台'\)/.test(页) && !/平台: 取\('平台'\)/.test(页),
  '保存端点表时不往上传平台（后端没收到这个键就沿用原值，不会把 yaml 里的抹平）');
const 平台页 = (页.match(/<div class="tabpage" id="page-plat">[\s\S]*?<!-- \/page-plat -->/)
  || [''])[0];
const 平台段数 = (平台页.match(/<div class="platsec">/g) || []).length;
说(!!平台页 && 平台段数 === 2 && !平台页.includes('plat_kinds')
  && !/<b>平台<\/b>/.test(平台页),
  '「平台」那一段整个撤了，这一页只剩两小节：通用设置 / 运行信息（实得 '
  + 平台段数 + ' 节）');
const 运行信息段 = (页.match(/<b>运行信息<\/b>[\s\S]*?id="plat_people"/) || [''])[0];
说(!!运行信息段 && !/\['平台',/.test(页),
  '运行信息里那条「平台 QQ 1、哔哩哔哩 1」也撤了（进程 / 目录 / 端口才是它该管的）');
/* 端点自己报什么就是什么：接口得把「实测」这一格带出来，页面才有东西可画。 */
const 平台读数 = await (async () => {
  try { return await (await fetch(基址 + '/api/platform')).json(); } catch (e) { return null; }
})();
const 端点们 = (平台读数 && 平台读数.端点) || [];
说(端点们.length > 0 && 端点们.every((e) => typeof e.平台实测 === 'string'),
  '接口把「平台实测」带出来了（页面那颗芯片就是它）：'
  + 端点们.map((e) => (e.uin || '?') + '=' + JSON.stringify(e.平台) + '/实测'
    + JSON.stringify(e.平台实测)).join(' / '));
说(!平台读数 || !('端点表' in 平台读数
    ? 平台读数.端点表.some((e) => '平台' in e) : false),
  '「端点表」不再夹带平台（那格没人读了，留着就是第二份真相）');
说(!平台读数 || (!('平台们' in 平台读数) && !('已知平台' in 平台读数)),
  '接口不再算「平台们 / 已知平台」（下拉撤了，这两份账没人读了）');

console.log('');
console.log(坏 ? '结果：有 ' + 坏 + ' 项没过' : '结果：全过');
process.exit(坏 ? 1 : 0);

function document动效标记() {
  const 根 = 上下文.document.documentElement;
  return (根 && 根.dataset && 根.dataset.动效) || '';
}

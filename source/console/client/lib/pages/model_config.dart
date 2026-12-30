/// 模型配置页 | 服务商接口、采样参数、试连通
///
/// 「她用哪个脑子」：接口地址 / 模型名 / 温度 / 回复上限 / 上下文 / 思考开关。
/// 存盘走 POST /api/params（模型配置.yaml 逐行替换、注释和顺序不动），
/// 试连通走 POST /api/model/test —— 页面上还没保存的地址/模型也能先试。
library;

import 'dart:async';

import 'package:flutter/material.dart';

import '../api.dart';
import '../main.dart' show Look;
import '../widgets.dart';

class ModelPage extends StatefulWidget {
  const ModelPage({super.key, required this.look});
  final Look look;

  @override
  State<ModelPage> createState() => _ModelPageState();
}

class _ModelPageState extends State<ModelPage> {
  String _persona = '';
  List<String> _personas = [];

  Map<String, dynamic>? _data;
  String _err = '';
  bool _dirty = false;
  bool _busy = false;
  Timer? _timer;

  // ---- 表单 ----
  final _addrCtrl = TextEditingController();
  final _maxCtrl = TextEditingController();
  final _ctxCtrl = TextEditingController();
  final _compressCtrl = TextEditingController();
  String _model = '';
  double _temp = 0.8;
  String _thinking = 'auto';
  String _quickThinking = 'disabled';
  // 压缩触发阈值：按比例 = 窗口 × warn_ratio（budget_chars 跟着窗口走）；
  // 固定词元 = budget_chars 绝对值、warn_ratio=1.0。_budgetChars 空表示按比例模式。
  double _warnRatio = 0.8;
  String _budgetChars = '';

  // 存盘用的真路径（模型配置.yaml 里的键：服务商回「地址键/模型键」，其余从字段表里认）
  String _addrKey = '模型.base_url';
  String _modelKey = '模型.model';
  String _tempPath = '模型.temperature';
  String _maxPath = '模型.max_tokens';
  String _ctxPath = 'context_window_tokens';
  String _warnRatioPath = 'context_warn_ratio';
  String _budgetCharsPath = 'context_budget_chars';
  String _thinkPath = '模型.thinking';
  String _quickThinkPath = '模型.quick_thinking';

  // 拉到手的原值：改没改跟它比，只把动过的发上去
  String _initAddr = '';
  String _initModel = '';
  String _initTemp = '0.8';
  String _initMax = '';
  String _initCtx = '';
  String _initWarnRatio = '0.8';
  String _initBudgetChars = '';
  String _initThink = 'auto';
  String _initQuickThink = 'disabled';

  // 模型下拉候选（GET /api/model/models，点「拉取」才去拉）
  List<String> _models = [];

  // ---- 生图：另一个服务商（网络梗库.yaml 的 image_gen）----
  // 大脑和生图在中转站里常是两个分组、两把 key、两个地址，模型表也各拉各的。
  // 所以这一块单独放状态，绝不跟上面那几个字段混。
  final _imgAddrCtrl = TextEditingController();
  String _imgModel = '';
  String _imgSize = '';
  String _imgAddrKey = '网络梗库.image_gen.base_url';
  String _imgModelKey = '网络梗库.image_gen.model';
  String _initImgAddr = '';
  String _initImgModel = '';
  bool _imgHasKey = false;
  List<String> _imgModels = [];
  bool _fetching = false;
  bool _imgFetching = false;

  // ---- 语音：独立的 OpenAI 兼容模型 TTS（行为规则.yaml 的 框架.voice）----
  // 语音是框架自带，地址、模型、音色和密钥独立配置；替换地址和模型即可接入同协议服务。
  final _vcAddrCtrl = TextEditingController();
  final _vcVoiceCtrl = TextEditingController();
  final _vcRefCtrl = TextEditingController();
  final _vcStyleCtrl = TextEditingController();
  final _vcFormatCtrl = TextEditingController();
  final _vcMaxCharsCtrl = TextEditingController();
  final _vcMaxPerDayCtrl = TextEditingController();
  String _vcModel = '';
  String _vcVoice = '';
  String _vcRef = '';
  String _vcAddrKey = '框架.voice.base_url';
  String _vcModelKey = '框架.voice.model';
  String _vcStyle = '';
  String _vcFormat = '';
  String _vcMaxChars = '';
  String _vcMaxPerDay = '';
  bool _vcEnable = true;
  bool _vcAllowGroup = false;
  String _vcVoicePath = '框架.voice.voice';
  String _vcRefPath = '框架.voice.参考音频';
  String _vcEnableKey = '框架.voice.enable';
  String _vcAllowGroupKey = '框架.voice.allow_group';
  String _vcStylePath = '框架.voice.style';
  String _vcFormatPath = '框架.voice.format';
  String _vcMaxCharsPath = '框架.voice.max_chars';
  String _vcMaxPerDayPath = '框架.voice.max_per_day';
  String _vcFile = '行为规则.yaml';
  String _initVcAddr = '';
  String _initVcModel = '';
  String _initVcVoice = '';
  String _initVcRef = '';
  String _initVcStyle = '';
  String _initVcFormat = '';
  String _initVcMaxChars = '';
  String _initVcMaxPerDay = '';
  bool _initVcEnable = true;
  bool _initVcAllowGroup = false;
  bool _vcHasKey = false;
  List<String> _vcModels = [];
  bool _vcFetching = false;

  // ---- 密钥设置（/api/model 的 表[1]：密钥配置.yaml，机器级，各人格共用）----
  List<Map<String, dynamic>> _keyFields = [];
  final Map<String, TextEditingController> _keyCtrls = {};
  // 密钥框默认按密码样式遮住；眼睛解开显示完整真值（初值记在 _keyMasks 里，用于「没动＝不改」）
  final Map<String, bool> _keyVisible = {};
  final Map<String, String> _keyMasks = {};

  // 试连通的结果：三张服务商卡各测各的，按「大脑/生图/语音」分开记，互不串台
  String _testingKind = '';
  final Map<String, String> _testLevel = {};
  final Map<String, String> _testText = {};

  @override
  void initState() {
    super.initState();
    _pull();
    _timer = Timer.periodic(const Duration(seconds: 5), (_) => _pull());
  }

  @override
  void dispose() {
    _timer?.cancel();
    _addrCtrl.dispose();
    _imgAddrCtrl.dispose();
    _vcAddrCtrl.dispose();
    _vcVoiceCtrl.dispose();
    _vcRefCtrl.dispose();
    _vcStyleCtrl.dispose();
    _vcFormatCtrl.dispose();
    _vcMaxCharsCtrl.dispose();
    _vcMaxPerDayCtrl.dispose();
    _maxCtrl.dispose();
    _ctxCtrl.dispose();
    _compressCtrl.dispose();
    for (final c in _keyCtrls.values) {
      c.dispose();
    }
    super.dispose();
  }

  Future<void> _pull() async {
    final d = await ConsoleApi.model(_persona);
    if (!mounted) return;
    if (d['ok'] != true) {
      if (_data == null) setState(() => _err = '${d['message'] ?? '拉不到'}');
      return;
    }
    setState(() {
      _err = '';
      // 模型表不在这里自动拉了：每 5 秒打一次服务商的 /models 既慢又费额度，
      // 拉表改成页面上的「拉取」按钮（2026-12-16 用户：要一个拉取按钮）。
      final names = ((d['人格们'] as List?) ?? const [])
          .map((e) => e.toString())
          .toList();
      if (names.isNotEmpty) _personas = names;
      if (_persona.isEmpty) _persona = '${d['看的'] ?? ''}';
      // 正在编辑就不覆盖表单，免得把没存的改动冲掉
      if (!_dirty) _apply(d);
      _data = d;
    });
  }

  void _switchPersona(String p) {
    if (p == _persona) return;
    setState(() {
      _persona = p;
      _dirty = false;
      _data = null;
      _err = '';
      _models = [];
      _imgModels = [];
      _vcModels = [];
      _testingKind = '';
      _testText.clear();
      _testLevel.clear();
      for (final c in _keyCtrls.values) {
        c.dispose();
      }
      _keyCtrls.clear();
    });
    _pull();
  }

  /// 把回包摊进表单（控制器文本不动就不重设，保住光标）
  void _apply(Map<String, dynamic> d) {
    final prov = ((d['服务商'] ?? const {}) as Map).cast<String, dynamic>();
    final sum = ((d['摘要'] ?? const {}) as Map).cast<String, dynamic>();
    final tables = (d['表'] as List? ?? []);
    final fields = [
      for (final f
          in (tables.isEmpty ? const [] : (tables[0]['字段'] as List? ?? [])))
        (f as Map),
    ];
    final keyFields = [
      for (final f
          in (tables.length > 1 ? (tables[1]['字段'] as List? ?? []) : const []))
        (f as Map).cast<String, dynamic>(),
    ];

    _addrKey = '${prov['地址键'] ?? _addrKey}';
    _modelKey = '${prov['模型键'] ?? _modelKey}';
    _tempPath = _findPath(fields, 'temperature', _tempPath);
    _maxPath = _findPath(fields, 'max_tokens', _maxPath);
    _ctxPath = _findPath(fields, 'context_window_tokens', _ctxPath);
    _warnRatioPath = _findPath(fields, 'context_warn_ratio', _warnRatioPath);
    _budgetCharsPath = _findPath(
      fields,
      'context_budget_chars',
      _budgetCharsPath,
    );
    _thinkPath = _findPath(fields, 'thinking', _thinkPath);
    _quickThinkPath = _findPath(fields, 'quick_thinking', _quickThinkPath);

    // 上下文那段在「模型」段外，摘要里是空的 —— 以字段表里的真值为准
    final addr = '${prov['地址'] ?? ''}';
    final model = '${prov['模型'] ?? ''}';
    final tempS = _fieldVal(fields, _tempPath) ?? '${sum['温度'] ?? ''}';
    final maxS = _fieldVal(fields, _maxPath) ?? '${sum['回复上限'] ?? ''}';
    final ctxS = _fieldVal(fields, _ctxPath) ?? '${sum['上下文'] ?? ''}';
    final thinkS = _fieldVal(fields, _thinkPath) ?? '${sum['思考'] ?? ''}';
    final quickThinkS =
        _fieldVal(fields, _quickThinkPath) ?? '${sum['判定思考'] ?? ''}';
    final warnS = _fieldVal(fields, _warnRatioPath) ?? '0.8';
    final budgetS = _fieldVal(fields, _budgetCharsPath) ?? '';
    final wr = (double.tryParse(warnS.trim()) ?? 0.8).clamp(0.05, 1.0);
    // 固定词元：warn_ratio=1.0 且 budget_chars ≠ 窗口；否则按比例
    final isFixed =
        wr >= 0.999 &&
        budgetS.trim().isNotEmpty &&
        budgetS.trim() != ctxS.trim();

    _setText(_addrCtrl, addr);
    _setText(_maxCtrl, maxS);
    _setText(_ctxCtrl, ctxS);
    _model = model;
    _temp = double.tryParse(tempS) ?? 0.8;
    _thinking = _normThink(thinkS);
    _quickThinking = _normThink(quickThinkS);
    _warnRatio = isFixed ? 0.8 : wr;
    _budgetChars = isFixed ? budgetS.trim() : '';
    _setText(_compressCtrl, isFixed ? budgetS.trim() : '${(wr * 100).round()}');
    _initAddr = addr;
    _initModel = model;
    _initTemp = _fmtTemp(_temp);
    _initMax = maxS.trim();
    _initCtx = ctxS.trim();
    _initWarnRatio = warnS.trim();
    _initBudgetChars = budgetS.trim();
    _initThink = _normThink(thinkS);
    _initQuickThink = _normThink(quickThinkS);
    // 密钥字段：后端下发真值，框里预填并按密码点遮住；点眼睛显示完整真值。
    // 留空或没动初值＝不改，用户敲了新值才算改动
    _keyFields = keyFields;
    _keyMasks.clear();
    _keyVisible.clear();
    for (final f in keyFields) {
      final p = '${f['路径'] ?? ''}';
      if (p.isEmpty) continue;
      final c = _keyCtrls.putIfAbsent(p, () => TextEditingController());
      final show = '${f['值'] ?? ''}'.trim();
      _keyMasks[p] = show;
      _keyVisible[p] = false;
      _setText(c, show);
    }
    // 生图服务商：跟大脑各一份，地址/模型/密钥状态都从 网络梗库.yaml + image_key 来
    final img = ((d['生图'] ?? const {}) as Map).cast<String, dynamic>();
    _imgAddrKey = '${img['地址键'] ?? _imgAddrKey}';
    _imgModelKey = '${img['模型键'] ?? _imgModelKey}';
    _imgSize = '${img['尺寸'] ?? ''}';
    _imgHasKey = img['密钥'] == true;
    final iAddr = '${img['地址'] ?? ''}';
    final iModel = '${img['模型'] ?? ''}';
    _setText(_imgAddrCtrl, iAddr);
    _imgModel = iModel;
    _initImgAddr = iAddr;
    _initImgModel = iModel;
    // 语音服务商：跟生图各一块，地址/模型/音色/密钥状态来自 行为规则.yaml 的 框架.voice + voice_key
    final vc = ((d['语音'] ?? const {}) as Map).cast<String, dynamic>();
    _vcFile = '${vc['文件'] ?? _vcFile}';
    _vcAddrKey = '${vc['地址键'] ?? _vcAddrKey}';
    _vcModelKey = '${vc['模型键'] ?? _vcModelKey}';
    _vcVoicePath = '${vc['音色键'] ?? _vcVoicePath}';
    _vcRefPath = '${vc['参考音频键'] ?? _vcRefPath}';
    _vcEnableKey = '${vc['启用键'] ?? _vcEnableKey}';
    _vcAllowGroupKey = '${vc['允许群聊键'] ?? _vcAllowGroupKey}';
    _vcStylePath = '${vc['风格键'] ?? _vcStylePath}';
    _vcFormatPath = '${vc['格式键'] ?? _vcFormatPath}';
    _vcMaxCharsPath = '${vc['最大字数键'] ?? _vcMaxCharsPath}';
    _vcMaxPerDayPath = '${vc['每天上限键'] ?? _vcMaxPerDayPath}';
    _vcVoice = '${vc['音色'] ?? ''}';
    _vcRef = '${vc['参考音频'] ?? ''}';
    _vcStyle = '${vc['风格'] ?? ''}';
    _vcEnable = vc['启用'] == true;
    _vcAllowGroup = vc['允许群聊'] == true;
    _vcFormat = '${vc['格式'] ?? ''}';
    _vcMaxChars = '${vc['最大字数'] ?? ''}';
    _vcMaxPerDay = '${vc['每天上限'] ?? ''}';
    _vcHasKey = vc['密钥'] == true;
    final vAddr = '${vc['地址'] ?? ''}';
    final vModel = '${vc['模型'] ?? ''}';
    _setText(_vcAddrCtrl, vAddr);
    _vcModel = vModel;
    _setText(_vcVoiceCtrl, _vcVoice);
    _setText(_vcRefCtrl, _vcRef);
    _setText(_vcStyleCtrl, _vcStyle);
    _setText(_vcFormatCtrl, _vcFormat);
    _setText(_vcMaxCharsCtrl, _vcMaxChars);
    _setText(_vcMaxPerDayCtrl, _vcMaxPerDay);
    _initVcAddr = vAddr;
    _initVcModel = vModel;
    _initVcVoice = _vcVoice;
    _initVcRef = _vcRef;
    _initVcStyle = _vcStyle;
    _initVcEnable = _vcEnable;
    _initVcAllowGroup = _vcAllowGroup;
    _initVcFormat = _vcFormat;
    _initVcMaxChars = _vcMaxChars;
    _initVcMaxPerDay = _vcMaxPerDay;
    _dirty = false;
  }

  void _setText(TextEditingController c, String v) {
    if (c.text == v) return;
    c.text = v;
    c.selection = TextSelection.collapsed(offset: v.length);
  }

  /// 字段表里认路径（末段同名就用它，认不到用默认）
  String _findPath(List<Map> fields, String tail, String fallback) {
    for (final f in fields) {
      final p = '${f['路径'] ?? ''}';
      if (p == tail || p.endsWith('.$tail')) return p;
    }
    return fallback;
  }

  String? _fieldVal(List<Map> fields, String path) {
    for (final f in fields) {
      if ('${f['路径'] ?? ''}' == path) return '${f['值'] ?? ''}';
    }
    return null;
  }

  /// 思考档位：关 / low / medium / high / max（对齐 reasoning_effort）。
  /// 旧值 auto/enabled 归一到 low（开思考）、disabled/none 归一到 disabled（关）。
  String _normThink(String v) {
    final x = v.trim().toLowerCase();
    if (x == 'disabled' || x == 'none' || x == 'off') return 'disabled';
    if (x == 'auto' || x == 'enabled') return 'low';
    return const {'low', 'medium', 'high', 'max'}.contains(x) ? x : 'disabled';
  }

  /// 滑杆值写成短数字：0.8 → 0.8、1 → 1.0（跟文件里的写法对得上）
  String _fmtTemp(double v) => ((v * 10).round() / 10).toString();

  /// 压缩比例写成 0.8 这种（两位小数内，1.0 保留成 1.0）
  String _fmtRatio(double v) =>
      (v * 100).round() == 100 ? '1.0' : ((v * 100).round() / 100).toString();

  void _edit(void Function() fn) {
    setState(() {
      fn();
      _dirty = true;
    });
  }

  @override
  Widget build(BuildContext context) {
    final s = Theme.of(context).colorScheme;
    if (_data == null) {
      return Center(
        child: _err.isEmpty
            ? const CircularProgressIndicator()
            : EmptyState('模型配置拉不到：$_err', icon: Icons.cloud_off_outlined),
      );
    }
    final prov = ((_data!['服务商'] ?? const {}) as Map).cast<String, dynamic>();
    final hasKey = prov['密钥'] == true;
    return ListView(
      padding: const EdgeInsets.all(16),
      children: [
        PageHeader(
          title: '模型配置',
          actions: [
            FilledButton(
              onPressed: (_dirty && !_busy) ? _save : null,
              child: Text(_dirty ? '保存' : '没改动'),
            ),
          ],
        ),
        const SizedBox(height: 8),
        PersonaBar(names: _personas, selected: _persona, onTap: _switchPersona),
        const SizedBox(height: 6),
        CardBox(
          title: '服务商',
          children: [
            // 顺序对齐 agent 模型配置：API地址 → API密钥 → 模型 → 思考档位
            _addrRow(_addrCtrl, note: '目前仅支持 openai 兼容协议'),
            const SizedBox(height: 12),
            _inlineKey(key: 'brain_key', has: hasKey, s: s),
            const SizedBox(height: 12),
            _modelField(),
            const SizedBox(height: 16),
            // 思考是大脑的推理档位，归这张卡
            _thinkRow(s),
            const SizedBox(height: 12),
            // 采样参数、上下文与压缩阈值都是大脑这一路的事，归这张卡
            Row(
              children: [
                SizedBox(
                  width: 72,
                  child: Text(
                    '温度',
                    style: TextStyle(fontSize: 13, color: s.onSurfaceVariant),
                  ),
                ),
                Expanded(
                  child: Slider(
                    value: _temp.clamp(0, 2),
                    min: 0,
                    max: 2,
                    divisions: 20,
                    label: _fmtTemp(_temp),
                    onChanged: (v) => _edit(() => _temp = v),
                  ),
                ),
                SizedBox(
                  width: 44,
                  child: Text(
                    _fmtTemp(_temp),
                    textAlign: TextAlign.right,
                    style: TextStyle(
                      fontSize: 13,
                      fontFeatures: const [FontFeature.tabularFigures()],
                    ),
                  ),
                ),
              ],
            ),
            const SizedBox(height: 6),
            TextField(
              controller: _maxCtrl,
              decoration: const InputDecoration(
                labelText: '回复上限',
                hintText: '300',
              ),
              keyboardType: TextInputType.number,
              onChanged: (_) => _edit(() {}),
            ),
            const SizedBox(height: 12),
            TextField(
              controller: _ctxCtrl,
              decoration: const InputDecoration(
                labelText: '上下文token容量',
                hintText: '模型容量，留空不改',
              ),
              keyboardType: TextInputType.number,
              onChanged: (_) => _edit(() {}),
            ),
            const SizedBox(height: 16),
            _compressRuleBlock(s),
            const SizedBox(height: 12),
            _testButton('大脑', s),
          ],
        ),
        const SizedBox(height: 12),
        _imageCard(s),
        const SizedBox(height: 12),
        _voiceCard(s),
      ],
    );
  }

  /// 某把机器级密钥的输入框，直接放进它对应的服务商卡里
  /// （大脑=brain_key / 生图=image_key / 语音=voice_key）。
  /// 样式对齐 agent：默认一排密码点，右侧眼睛解开显示完整真值。
  /// 留空或没动初值＝不改；敲了新值才算改动。
  Widget _inlineKey({
    required String key,
    required bool has,
    required ColorScheme s,
  }) {
    Map<String, dynamic>? hit;
    for (final f in _keyFields) {
      if ('${f['键'] ?? ''}' == key) {
        hit = f;
        break;
      }
    }
    final f = hit;
    if (f == null) {
      return Text(
        '密钥字段没拿到 · $key',
        style: TextStyle(fontSize: 12, color: s.onSurfaceVariant),
      );
    }
    final p = '${f['路径'] ?? ''}';
    final visible = _keyVisible[p] == true;
    return _agentRow(
      'API密钥',
      TextField(
        controller: _keyCtrls[p],
        onChanged: (_) => _edit(() {}),
        obscureText: !visible,
        enableSuggestions: false,
        autocorrect: false,
        decoration: InputDecoration(
          hintText: has ? null : '未配置',
          suffixIcon: IconButton(
            tooltip: visible ? '隐藏' : '显示',
            icon: Icon(
              visible ? Icons.visibility_rounded : Icons.visibility_off_rounded,
              size: 20,
            ),
            onPressed: () => _edit(() => _keyVisible[p] = !visible),
          ),
        ),
      ),
    );
  }

  /// 对齐 agent 的行式布局：左边标签、右边控件；地址框右侧带清除键，下方一句协议说明。
  Widget _agentRow(String label, Widget child) {
    final s = Theme.of(context).colorScheme;
    return Row(
      crossAxisAlignment: CrossAxisAlignment.center,
      children: [
        SizedBox(
          width: 88,
          child: Text(
            label,
            style: TextStyle(
              fontSize: 13,
              fontWeight: FontWeight.w500,
              color: s.onSurface,
            ),
          ),
        ),
        Expanded(child: child),
      ],
    );
  }

  Widget _addrRow(TextEditingController ctrl, {required String note}) {
    final s = Theme.of(context).colorScheme;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        _agentRow(
          'API地址',
          TextField(
            controller: ctrl,
            onChanged: (_) => _edit(() {}),
            decoration: InputDecoration(
              hintText: 'https://…/v1',
              suffixIcon: ctrl.text.isEmpty
                  ? null
                  : IconButton(
                      tooltip: '清空',
                      icon: const Icon(Icons.close, size: 18),
                      onPressed: () => _edit(() {
                        ctrl.clear();
                      }),
                    ),
            ),
          ),
        ),
        Padding(
          padding: const EdgeInsets.only(left: 88, top: 4),
          child: Text(
            note,
            style: TextStyle(fontSize: 11, color: s.onSurfaceVariant),
          ),
        ),
      ],
    );
  }

  /// 密钥框里用户真正敲进去的新值：留空或还是初值都算「没改」，返回空。
  String _keyInput(String keyName) {
    final v = (_keyCtrls[keyName]?.text ?? '').trim();
    if (v.isEmpty || v == (_keyMasks[keyName] ?? '')) return '';
    return v;
  }

  /// 模型名：有候选给下拉，一个都拉不到就退回文本框（别拿编的名单糊弄）。
  /// 右边那颗「拉取」按当前地址 + 当前那把密钥去问服务商要它自己的模型表：
  /// 大脑=brain_key、生图=image_key、语音=voice_key，三家地址也可能各不相同。
  Widget _modelField({String kind = '大脑'}) {
    final model = kind == '生图' ? _imgModel : (kind == '语音' ? _vcModel : _model);
    final models = kind == '生图'
        ? _imgModels
        : (kind == '语音' ? _vcModels : _models);
    final busy = kind == '生图'
        ? _imgFetching
        : (kind == '语音' ? _vcFetching : _fetching);
    void setModel(String t) {
      if (kind == '生图') {
        _imgModel = t;
      } else if (kind == '语音') {
        _vcModel = t;
      } else {
        _model = t;
      }
    }

    final items = <String>{if (model.isNotEmpty) model, ...models}.toList();
    final Widget field = items.isEmpty
        ? TextField(
            decoration: const InputDecoration(hintText: '点「拉取」拿模型表，拉不到就手填'),
            onChanged: (v) => _edit(() => setModel(v.trim())),
          )
        : InstantSelectField<String>(
            value: items.contains(model) ? model : null,
            isExpanded: true,
            labelText: '模型',
            options: [
              for (final m in items) SelectOption(value: m, label: m),
            ],
            onChanged: (v) {
              if (v == null) return;
              _edit(() => setModel(v));
            },
          );
    return _agentRow(
      '模型',
      Row(
        crossAxisAlignment: CrossAxisAlignment.end,
        children: [
          Expanded(child: field),
          const SizedBox(width: 8),
          SizedBox(
            height: 56,
            child: OutlinedButton.icon(
              onPressed: busy ? null : () => _fetchModels(kind),
              icon: busy
                  ? const SizedBox(
                      width: 14,
                      height: 14,
                      child: CircularProgressIndicator(strokeWidth: 2),
                    )
                  : const Icon(Icons.cloud_download_outlined, size: 18),
              label: Text(busy ? '拉取中' : '拉取'),
            ),
          ),
        ],
      ),
    );
  }

  /// 拉这个用途自己的模型表：地址用框里现在的（没保存也算），密钥用同一块里刚填的，
  /// 没填就交给后端读对应那一把（大脑=brain_key、生图=image_key、语音=voice_key）。
  Future<void> _fetchModels(String kind) async {
    final addr =
        (kind == '生图'
                ? _imgAddrCtrl.text
                : (kind == '语音' ? _vcAddrCtrl.text : _addrCtrl.text))
            .trim();
    if (addr.isEmpty) {
      _snack('先把地址填上，再拉模型表', false);
      return;
    }
    final keyName = kind == '生图'
        ? 'image_key'
        : (kind == '语音' ? 'voice_key' : 'brain_key');
    final key = _keyInput(keyName);
    setState(() {
      if (kind == '生图') {
        _imgFetching = true;
      } else if (kind == '语音') {
        _vcFetching = true;
      } else {
        _fetching = true;
      }
    });
    final r = await ConsoleApi.modelModels(
      _persona,
      kind: kind,
      addr: addr,
      key: key,
    );
    if (!mounted) return;
    setState(() {
      if (kind == '生图') {
        _imgFetching = false;
      } else if (kind == '语音') {
        _vcFetching = false;
      } else {
        _fetching = false;
      }
      if (r['ok'] == true) {
        final list = [for (final x in (r['模型'] as List? ?? [])) '$x'];
        if (kind == '生图') {
          _imgModels = list;
        } else if (kind == '语音') {
          _vcModels = list;
        } else {
          _models = list;
        }
      }
    });
    if (r['ok'] == true) {
      final n = r['数'] ?? ((r['模型'] as List?)?.length ?? 0);
      _snack('从 ${r['拉的'] ?? addr} 拉到 $n 个模型', true);
    } else {
      _snack('${r['message'] ?? '拉不到模型表'}', false);
    }
  }

  /// 生图那张卡：另一个服务商。地址/模型在 网络梗库.yaml 的 image_gen 里，
  /// 密钥是 image_key。尺寸、开关仍在「插件扩展」页，这里只提一句别做成两个入口。
  Widget _imageCard(ColorScheme s) {
    return CardBox(
      title: '生图',
      children: [
        // 顺序对齐 agent 模型配置：API地址 → API密钥 → 模型
        _addrRow(_imgAddrCtrl, note: 'OpenAI 兼容 · images'),
        const SizedBox(height: 12),
        _inlineKey(key: 'image_key', has: _imgHasKey, s: s),
        const SizedBox(height: 12),
        _modelField(kind: '生图'),
        const SizedBox(height: 12),
        if (_imgSize.isNotEmpty) ...[
          const SizedBox(height: 8),
          ListRow(label: '出图尺寸', value: _imgSize),
        ],
        const SizedBox(height: 12),
        _testButton('生图', s),
      ],
    );
  }

  /// 语音是框架自带的 OpenAI 兼容模型 TTS，所有非密钥字段都在这里直接显示和保存。
  Widget _voiceCard(ColorScheme s) {
    return CardBox(
      title: '语音',
      children: [
        // 顺序对齐 agent 模型配置：API地址 → API密钥 → 模型
        _addrRow(_vcAddrCtrl, note: 'OpenAI 兼容 · chat/audio'),
        const SizedBox(height: 12),
        _inlineKey(key: 'voice_key', has: _vcHasKey, s: s),
        const SizedBox(height: 12),
        _modelField(kind: '语音'),
        const SizedBox(height: 12),
        Row(
          children: [
            Expanded(
              child: TextField(
                controller: _vcVoiceCtrl,
                decoration: const InputDecoration(labelText: '音色'),
                onChanged: (v) => _edit(() => _vcVoice = v.trim()),
              ),
            ),
            const SizedBox(width: 12),
            Expanded(
              child: TextField(
                controller: _vcFormatCtrl,
                decoration: const InputDecoration(
                  labelText: '格式',
                  hintText: 'wav',
                ),
                onChanged: (v) => _edit(() => _vcFormat = v.trim()),
              ),
            ),
          ],
        ),
        const SizedBox(height: 12),
        TextField(
          controller: _vcRefCtrl,
          decoration: const InputDecoration(
            labelText: '参考音频',
            hintText: '克隆音色用的音频文件名，如 伊蕾娜参考音.wav',
          ),
          onChanged: (v) => _edit(() => _vcRef = v.trim()),
        ),
        const SizedBox(height: 12),
        TextField(
          controller: _vcStyleCtrl,
          decoration: const InputDecoration(labelText: '风格'),
          onChanged: (v) => _edit(() => _vcStyle = v),
        ),
        const SizedBox(height: 4),
        SwitchListTile(
          contentPadding: EdgeInsets.zero,
          title: const Text('启用语音'),
          value: _vcEnable,
          onChanged: (v) => _edit(() => _vcEnable = v),
        ),
        SwitchListTile(
          contentPadding: EdgeInsets.zero,
          title: const Text('群里能发语音'),
          value: _vcAllowGroup,
          onChanged: (v) => _edit(() => _vcAllowGroup = v),
        ),
        const SizedBox(height: 12),
        Row(
          children: [
            Expanded(
              child: TextField(
                controller: _vcMaxCharsCtrl,
                decoration: const InputDecoration(labelText: '单条最大字数'),
                keyboardType: TextInputType.number,
                onChanged: (v) => _edit(() => _vcMaxChars = v.trim()),
              ),
            ),
            const SizedBox(width: 12),
            Expanded(
              child: TextField(
                controller: _vcMaxPerDayCtrl,
                decoration: const InputDecoration(labelText: '每天上限'),
                keyboardType: TextInputType.number,
                onChanged: (v) => _edit(() => _vcMaxPerDay = v.trim()),
              ),
            ),
          ],
        ),
        const SizedBox(height: 4),
        ListRow(label: '协议', value: 'OpenAI 兼容 · chat/audio'),
        const SizedBox(height: 12),
        _testButton('语音', s),
      ],
    );
  }

  /// 上下文满了按记忆规则一起压缩 —— 不分群聊/私聊/历史各设一道闸，
  /// 只留一个「压缩触发阈值」：按比例（模型容量的 80%）或固定词元。
  String _compressRuleText() {
    final pct = (_warnRatio * 100).round();
    return _budgetChars.isNotEmpty
        ? '当前规则：当对话内容达到 $_budgetChars 字时，自动压缩历史上下文。'
        : '当前规则：当对话内容达到模型容量的 $pct% 时，自动压缩历史上下文。';
  }

  /// 思考档位：大脑自己的推理强度，归这张服务商卡，不放在公用「参数」里。
  /// 关 / low / medium / high / max，对齐 reasoning_effort；主对话 thinking 与
  /// 判定类短调用 quick_thinking 两档各自独立。
  List<ButtonSegment<String>> get _thinkSegments => const [
    ButtonSegment(value: 'disabled', label: Text('关')),
    ButtonSegment(value: 'low', label: Text('low')),
    ButtonSegment(value: 'medium', label: Text('medium')),
    ButtonSegment(value: 'high', label: Text('high')),
    ButtonSegment(value: 'max', label: Text('max')),
  ];

  Widget _thinkRow(ColorScheme s) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Row(children: [
          SizedBox(
            width: 72,
            child: Text('思考',
                style: TextStyle(fontSize: 13, color: s.onSurfaceVariant)),
          ),
          Expanded(
            child: Seg<String>(
              segments: _thinkSegments,
              selected: {_thinking},
              onSelectionChanged: (v) => _edit(() => _thinking = v.first),
            ),
          ),
        ]),
        const SizedBox(height: 8),
        Row(children: [
          SizedBox(
            width: 72,
            child: Text('判定思考',
                style: TextStyle(fontSize: 13, color: s.onSurfaceVariant)),
          ),
          Expanded(
            child: Seg<String>(
              segments: _thinkSegments,
              selected: {_quickThinking},
              onSelectionChanged: (v) => _edit(() => _quickThinking = v.first),
            ),
          ),
        ]),
      ],
    );
  }

  /// 压缩触发阈值：对齐 agent 模型配置 —— 内嵌在参数卡里，单选圆点 + 数值框 +
  /// 当前规则说明，不再弹窗。用官方 Radio，点一下就切，不会再出现「点不动」。
  Widget _compressRuleBlock(ColorScheme s) {
    final fixed = _budgetChars.isNotEmpty;
    final mode = fixed ? 'fixed' : 'ratio';
    void setMode(String m) {
      _edit(() {
        if (m == 'ratio') {
          _budgetChars = '';
          _setText(_compressCtrl, '${(_warnRatio * 100).round()}');
        } else {
          // 固定词元就是绝对压缩线，不再按比例打折（enforce_cap 是 budget × warn_ratio）
          // 别把输入框里的比例值当成字数，取已存的固定值或窗口上限兜底。
          _warnRatio = 1.0;
          _budgetChars = _budgetChars.isNotEmpty
              ? _budgetChars
              : (_initBudgetChars.isNotEmpty
                    ? _initBudgetChars
                    : (_initCtx.isNotEmpty ? _initCtx : '100000'));
          _setText(_compressCtrl, _budgetChars);
        }
      });
    }

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Row(
          children: [
            Text(
              '压缩触发阈值',
              style: TextStyle(fontSize: 13, color: s.onSurfaceVariant),
            ),
            const SizedBox(width: 4),
            Tooltip(
              message: '上下文是公用的，满了之后按记忆规则一起压缩，不按群聊/私聊分开设。',
              child: Icon(
                Icons.info_outline,
                size: 16,
                color: s.onSurfaceVariant,
              ),
            ),
          ],
        ),
        const SizedBox(height: 8),
        Row(
          children: [
            Radio<String>(
              value: 'ratio',
              groupValue: mode,
              visualDensity: VisualDensity.compact,
              onChanged: (v) => setMode(v ?? 'ratio'),
            ),
            const Text('按比例 · %', style: TextStyle(fontSize: 13)),
            const SizedBox(width: 10),
            Radio<String>(
              value: 'fixed',
              groupValue: mode,
              visualDensity: VisualDensity.compact,
              onChanged: (v) => setMode(v ?? 'fixed'),
            ),
            const Text('固定词元', style: TextStyle(fontSize: 13)),
            const SizedBox(width: 10),
            Expanded(
              child: TextField(
                controller: _compressCtrl,
                decoration: InputDecoration(
                  isDense: true,
                  contentPadding: const EdgeInsets.symmetric(
                    horizontal: 10,
                    vertical: 8,
                  ),
                  suffixText: fixed ? '字' : '%',
                ),
                keyboardType: TextInputType.number,
                onChanged: (v) => _edit(() {
                  final t = v.trim();
                  if (fixed) {
                    _budgetChars = t;
                  } else {
                    _warnRatio = ((double.tryParse(t) ?? 80) / 100.0).clamp(
                      0.05,
                      1.0,
                    );
                  }
                }),
              ),
            ),
          ],
        ),
        const SizedBox(height: 10),
        Container(
          padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
          decoration: BoxDecoration(
            color: s.surfaceContainerLow,
            borderRadius: BorderRadius.circular(8),
          ),
          child: Row(
            children: [
              Icon(
                Icons.lightbulb_outline,
                size: 16,
                color: s.onSurfaceVariant,
              ),
              const SizedBox(width: 8),
              Expanded(
                child: Text(
                  _compressRuleText(),
                  style: TextStyle(
                    fontSize: 12,
                    height: 1.4,
                    color: s.onSurfaceVariant,
                  ),
                ),
              ),
            ],
          ),
        ),
      ],
    );
  }

  /// 每张服务商卡各自的「测试连接」：地址/模型/密钥取这张卡当前的值（没保存也能先试），
  /// 结果单独记在这一类下，三张卡互不串台。
  Widget _testButton(String kind, ColorScheme s) {
    final busy = _testingKind == kind;
    final txt = _testText[kind] ?? '';
    final lv = _testLevel[kind] ?? '';
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        SizedBox(
          width: double.infinity,
          child: FilledButton.tonal(
            onPressed: busy ? null : () => _test(kind),
            child: Text(busy ? '测试中…' : '测试连接'),
          ),
        ),
        if (txt.isNotEmpty) ...[
          const SizedBox(height: 10),
          Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              StatusPill(lv == 'on' ? '通了' : '没通', level: lv),
              const SizedBox(width: 10),
              Expanded(
                child: Text(
                  txt,
                  style: TextStyle(
                    fontSize: 13,
                    height: 1.5,
                    color: s.onSurfaceVariant,
                  ),
                ),
              ),
            ],
          ),
        ],
      ],
    );
  }

  Future<void> _test(String kind) async {
    // 三张卡各自的地址/模型/密钥，页面没保存的值也一并带过去先试
    final addr = kind == '生图'
        ? _imgAddrCtrl.text.trim()
        : (kind == '语音' ? _vcAddrCtrl.text.trim() : _addrCtrl.text.trim());
    final model = kind == '生图' ? _imgModel : (kind == '语音' ? _vcModel : _model);
    final keyName = kind == '生图'
        ? 'image_key'
        : (kind == '语音' ? 'voice_key' : 'brain_key');
    final key = _keyInput(keyName);
    setState(() => _testingKind = kind);
    final r = await ConsoleApi.testModel({
      '人格': _persona,
      '类': kind,
      '址': addr,
      '模型': model,
      '密钥': key,
    });
    if (!mounted) return;
    setState(() {
      _testingKind = '';
      if (r['ok'] == true) {
        _testLevel[kind] = 'on';
        final used = r['用时'] ?? '?';
        final m = r['模型'] ?? model;
        if (kind == '生图') {
          _testText[kind] =
              '用时 $used 秒，出图 ${r['张数'] ?? '?'} 张 · ${r['尺寸'] ?? '?'}，模型 $m';
        } else if (kind == '语音') {
          _testText[kind] =
              '用时 $used 秒，音频 ${r['音频字节'] ?? '?'} 字节 · ${r['格式'] ?? '?'}，模型 $m';
        } else {
          _testText[kind] =
              '用时 $used 秒，她回了「${r['回话'] ?? '空'}」，'
              '${r['tokens'] ?? '?'} token，模型 $m';
        }
      } else {
        _testLevel[kind] = 'err';
        _testText[kind] = '${r['message'] ?? '没通'}';
      }
    });
  }

  Future<void> _save() async {
    final changed = <String, dynamic>{};
    final addr = _addrCtrl.text.trim();
    final maxS = _maxCtrl.text.trim();
    final ctxS = _ctxCtrl.text.trim();
    final tempS = _fmtTemp(_temp);
    if (addr != _initAddr) changed[_addrKey] = addr;
    if (_model != _initModel) changed[_modelKey] = _model;
    if (tempS != _initTemp) changed[_tempPath] = tempS;
    if (maxS.isNotEmpty && maxS != _initMax) changed[_maxPath] = maxS;
    // 上下文清空 = 不改（空串进不了整数格），要清就去改文件
    if (ctxS.isNotEmpty && ctxS != _initCtx) changed[_ctxPath] = ctxS;
    if (_thinking != _initThink) changed[_thinkPath] = _thinking;
    if (_quickThinking != _initQuickThink)
      changed[_quickThinkPath] = _quickThinking;
    // 压缩触发阈值：两字段一起写，压缩线 = budget_chars × warn_ratio。
    // 按比例 → budget_chars 跟着上下文上限、warn_ratio=比例；
    // 固定词元 → budget_chars=固定值、warn_ratio=1.0。
    final fixed = _budgetChars.isNotEmpty;
    final wrS = _fmtRatio(fixed ? 1.0 : _warnRatio);
    final budgetS = fixed ? _budgetChars : (ctxS.isNotEmpty ? ctxS : _initCtx);
    if (wrS != _initWarnRatio) changed[_warnRatioPath] = wrS;
    if (budgetS.isNotEmpty && budgetS != _initBudgetChars) {
      changed[_budgetCharsPath] = budgetS;
    }

    // 生图那份改动：写回 网络梗库.yaml（跟大脑不是一个文件、也不是一个服务商）
    final imgChanged = <String, dynamic>{};
    final imgAddr = _imgAddrCtrl.text.trim();
    if (imgAddr != _initImgAddr) imgChanged[_imgAddrKey] = imgAddr;
    if (_imgModel != _initImgModel) imgChanged[_imgModelKey] = _imgModel;

    // 语音那份改动：写回 行为规则.yaml 的 框架.voice（语音是框架自带，不在插件 yaml 里）
    final vcChanged = <String, dynamic>{};
    final vcAddr = _vcAddrCtrl.text.trim();
    if (vcAddr != _initVcAddr) vcChanged[_vcAddrKey] = vcAddr;
    if (_vcModel != _initVcModel) vcChanged[_vcModelKey] = _vcModel;
    if (_vcVoice != _initVcVoice) vcChanged[_vcVoicePath] = _vcVoice;
    if (_vcRef != _initVcRef) vcChanged[_vcRefPath] = _vcRef;
    if (_vcEnable != _initVcEnable) vcChanged[_vcEnableKey] = _vcEnable;
    if (_vcAllowGroup != _initVcAllowGroup)
      vcChanged[_vcAllowGroupKey] = _vcAllowGroup;
    if (_vcStyle != _initVcStyle) vcChanged[_vcStylePath] = _vcStyle;
    if (_vcFormat != _initVcFormat) vcChanged[_vcFormatPath] = _vcFormat;
    if (_vcMaxChars != _initVcMaxChars)
      vcChanged[_vcMaxCharsPath] = _vcMaxChars;
    if (_vcMaxPerDay != _initVcMaxPerDay)
      vcChanged[_vcMaxPerDayPath] = _vcMaxPerDay;

    // 密钥：框里留空或没动初值＝不改；敲了新值才算改动
    final keyChanged = <String, dynamic>{};
    for (final f in _keyFields) {
      final p = '${f['路径'] ?? ''}';
      if (p.isEmpty) continue;
      final v = _keyInput(p);
      if (v.isNotEmpty) keyChanged[p] = v;
    }

    if (changed.isEmpty &&
        imgChanged.isEmpty &&
        vcChanged.isEmpty &&
        keyChanged.isEmpty) {
      setState(() => _dirty = false);
      return;
    }
    setState(() => _busy = true);
    final parts = <String>[];
    var ok = true;
    if (changed.isNotEmpty) {
      final r = await ConsoleApi.saveParams({
        '档': '人格',
        '文件': '模型配置.yaml',
        '人格': _persona,
        '改动': changed,
      });
      if (!mounted) return;
      ok = ok && r['ok'] == true;
      parts.add(
        r['ok'] == true ? '${r['输出'] ?? '存好了'}' : '保存失败：${r['message'] ?? ''}',
      );
    }
    if (imgChanged.isNotEmpty) {
      final r = await ConsoleApi.saveParams({
        '档': '人格',
        '文件': '网络梗库.yaml',
        '人格': _persona,
        '改动': imgChanged,
      });
      if (!mounted) return;
      ok = ok && r['ok'] == true;
      parts.add(
        r['ok'] == true
            ? '生图${r['输出'] ?? '存好了'}'
            : '生图保存失败：${r['message'] ?? ''}',
      );
    }
    if (vcChanged.isNotEmpty) {
      final r = await ConsoleApi.saveParams({
        '档': '人格',
        '文件': _vcFile,
        '人格': _persona,
        '改动': vcChanged,
      });
      if (!mounted) return;
      ok = ok && r['ok'] == true;
      parts.add(
        r['ok'] == true
            ? '语音${r['输出'] ?? '存好了'}'
            : '语音保存失败：${r['message'] ?? ''}',
      );
    }
    if (keyChanged.isNotEmpty) {
      final r = await ConsoleApi.saveParams({
        '档': '机器',
        '文件': '密钥配置.yaml',
        '人格': '',
        '改动': keyChanged,
      });
      if (!mounted) return;
      ok = ok && r['ok'] == true;
      parts.add(
        r['ok'] == true ? '${r['输出'] ?? '存好了'}' : '保存失败：${r['message'] ?? ''}',
      );
    }
    setState(() => _busy = false);
    _snack(parts.join('；'), ok);
    if (ok) {
      setState(() => _dirty = false);
      _pull();
    }
  }

  void _snack(String text, bool ok) {
    final s = Theme.of(context).colorScheme;
    ScaffoldMessenger.of(context)
      ..hideCurrentSnackBar()
      ..showSnackBar(
        SnackBar(
          content: Text(text),
          backgroundColor: ok ? null : s.errorContainer,
        ),
      );
  }
}

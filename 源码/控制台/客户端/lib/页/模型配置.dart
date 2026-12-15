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
import '../件.dart';
import '../主题.dart';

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
  String _model = '';
  double _temp = 0.8;
  String _thinking = 'auto';

  // 存盘用的真路径（模型配置.yaml 里的键：服务商回「地址键/模型键」，其余从字段表里认）
  String _addrKey = '模型.base_url';
  String _modelKey = '模型.model';
  String _tempPath = '模型.temperature';
  String _maxPath = '模型.max_tokens';
  String _ctxPath = 'context_window_tokens';
  String _thinkPath = '模型.thinking';

  // 拉到手的原值：改没改跟它比，只把动过的发上去
  String _initAddr = '';
  String _initModel = '';
  String _initTemp = '0.8';
  String _initMax = '';
  String _initCtx = '';
  String _initThink = 'auto';

  // 模型下拉候选（GET /api/model/models）
  List<String> _models = [];

  // ---- 密钥设置（/api/model 的 表[1]：密钥配置.yaml，机器级，各人格共用）----
  List<Map<String, dynamic>> _keyFields = [];
  final Map<String, TextEditingController> _keyCtrls = {};

  // 试连通的结果（StatusPill + 一句话）
  bool _testing = false;
  String _testLevel = '';
  String _testText = '';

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
    _maxCtrl.dispose();
    _ctxCtrl.dispose();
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
    final m = await ConsoleApi.modelModels(_persona);
    if (!mounted) return;
    setState(() {
      _err = '';
      if (m['ok'] == true) {
        _models = [for (final x in (m['模型'] as List? ?? [])) '$x'];
      }
      final names =
          ((d['人格们'] as List?) ?? const []).map((e) => e.toString()).toList();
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
      _testText = '';
      _testLevel = '';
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
      for (final f in (tables.isEmpty ? const [] : (tables[0]['字段'] as List? ?? [])))
        (f as Map)
    ];
    final keyFields = [
      for (final f in (tables.length > 1 ? (tables[1]['字段'] as List? ?? []) : const []))
        (f as Map).cast<String, dynamic>()
    ];

    _addrKey = '${prov['地址键'] ?? _addrKey}';
    _modelKey = '${prov['模型键'] ?? _modelKey}';
    _tempPath = _findPath(fields, 'temperature', _tempPath);
    _maxPath = _findPath(fields, 'max_tokens', _maxPath);
    _ctxPath = _findPath(fields, 'context_window_tokens', _ctxPath);
    _thinkPath = _findPath(fields, 'thinking', _thinkPath);

    // 上下文那段在「模型」段外，摘要里是空的 —— 以字段表里的真值为准
    final addr = '${prov['地址'] ?? ''}';
    final model = '${prov['模型'] ?? ''}';
    final tempS = _fieldVal(fields, _tempPath) ?? '${sum['温度'] ?? ''}';
    final maxS = _fieldVal(fields, _maxPath) ?? '${sum['回复上限'] ?? ''}';
    final ctxS = _fieldVal(fields, _ctxPath) ?? '${sum['上下文'] ?? ''}';
    final thinkS = _fieldVal(fields, _thinkPath) ?? '${sum['思考'] ?? 'auto'}';

    _setText(_addrCtrl, addr);
    _setText(_maxCtrl, maxS);
    _setText(_ctxCtrl, ctxS);
    _model = model;
    _temp = double.tryParse(tempS) ?? 0.8;
    _thinking = _normThink(thinkS);
    _initAddr = addr;
    _initModel = model;
    _initTemp = _fmtTemp(_temp);
    _initMax = maxS.trim();
    _initCtx = ctxS.trim();
    _initThink = _normThink(thinkS);
    // 密钥字段：后端不回真值（只给掩码），框里从来是空 → 留空＝不改
    _keyFields = keyFields;
    for (final f in keyFields) {
      final p = '${f['路径'] ?? ''}';
      if (p.isEmpty) continue;
      final c = _keyCtrls.putIfAbsent(p, () => TextEditingController());
      _setText(c, '');
    }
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

  /// 思考开关三档：auto / enabled / disabled（老配置的别名一并归一）
  String _normThink(String v) {
    final x = v.trim().toLowerCase();
    if (x == 'enabled' || x == 'on' || x == 'true' || x == '1' || x == 'yes' || x == '开') {
      return 'enabled';
    }
    if (x == 'disabled' || x == 'off' || x == 'false' || x == '0' || x == 'no' || x == '关') {
      return 'disabled';
    }
    return 'auto';
  }

  /// 滑杆值写成短数字：0.8 → 0.8、1 → 1.0（跟文件里的写法对得上）
  String _fmtTemp(double v) => ((v * 10).round() / 10).toString();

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
        PageHeader(title: '模型配置', actions: [
          FilledButton(
            onPressed: (_dirty && !_busy) ? _save : null,
            child: Text(_dirty ? '保存' : '没改动'),
          ),
        ]),
        const SizedBox(height: 8),
        PersonaBar(names: _personas, selected: _persona, onTap: _switchPersona),
        const SizedBox(height: 6),
        CardBox(
          title: '服务商',
          children: [
            TextField(
              controller: _addrCtrl,
              decoration: const InputDecoration(labelText: '地址', hintText: 'https://…/v1'),
              onChanged: (_) => _edit(() {}),
            ),
            const SizedBox(height: 12),
            _modelField(),
            const SizedBox(height: 12),
            ListRow(label: '协议', value: '${prov['协议'] ?? 'OpenAI 兼容'}'),
            const SizedBox(height: 8),
            Container(
              padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 9),
              decoration: BoxDecoration(
                color: s.surfaceContainer,
                borderRadius: BorderRadius.circular(Shape.md),
              ),
              child: Row(
                children: [
                  Text('密钥',
                      style: TextStyle(fontSize: 13, color: s.onSurfaceVariant)),
                  const Spacer(),
                  StatusPill(hasKey ? '已配置' : '未配置', level: hasKey ? 'on' : 'err'),
                ],
              ),
            ),
          ],
        ),
        const SizedBox(height: 12),
        _keyCard(s),
        const SizedBox(height: 12),
        CardBox(
          title: '参数',
          children: [
            Row(
              children: [
                SizedBox(
                  width: 72,
                  child: Text('温度',
                      style: TextStyle(fontSize: 13, color: s.onSurfaceVariant)),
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
                  child: Text(_fmtTemp(_temp),
                      textAlign: TextAlign.right,
                      style: TextStyle(
                          fontSize: 13,
                          fontFeatures: const [FontFeature.tabularFigures()])),
                ),
              ],
            ),
            const SizedBox(height: 6),
            TextField(
              controller: _maxCtrl,
              decoration: const InputDecoration(labelText: '回复上限', hintText: '300'),
              keyboardType: TextInputType.number,
              onChanged: (_) => _edit(() {}),
            ),
            const SizedBox(height: 12),
            TextField(
              controller: _ctxCtrl,
              decoration: const InputDecoration(labelText: '上下文', hintText: '留空不改'),
              keyboardType: TextInputType.number,
              onChanged: (_) => _edit(() {}),
            ),
            const SizedBox(height: 16),
            Row(
              children: [
                SizedBox(
                  width: 72,
                  child: Text('思考',
                      style: TextStyle(fontSize: 13, color: s.onSurfaceVariant)),
                ),
                Seg<String>(
                  segments: const [
                    ButtonSegment(value: 'auto', label: Text('auto')),
                    ButtonSegment(value: 'enabled', label: Text('on')),
                    ButtonSegment(value: 'disabled', label: Text('off')),
                  ],
                  selected: {_thinking},
                  onSelectionChanged: (v) => _edit(() => _thinking = v.first),
                ),
              ],
            ),
            const SizedBox(height: 16),
            SizedBox(
              width: double.infinity,
              child: FilledButton.tonal(
                onPressed: _testing ? null : _test,
                child: Text(_testing ? '测试中…' : '测试连接'),
              ),
            ),
            if (_testText.isNotEmpty) ...[
              const SizedBox(height: 12),
              Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  StatusPill(_testLevel == 'on' ? '通了' : '没通', level: _testLevel),
                  const SizedBox(width: 10),
                  Expanded(
                    child: Text(_testText,
                        style: TextStyle(fontSize: 13, height: 1.5, color: s.onSurfaceVariant)),
                  ),
                ],
              ),
            ],
          ],
        ),
      ],
    );
  }

  /// 密钥设置卡：/api/model 的 表[1]（密钥配置.yaml，机器级，各人格共用一份）。
  /// 后端只回掩码（值字段已清空）——输入框留空＝不改，填了才往 /api/params 写。
  Widget _keyCard(ColorScheme s) {
    return CardBox(
      title: '密钥设置',
      children: [
        Text('密钥是机器级的，各人格共用一份。留空＝不改；只写填过的字段。',
            style: TextStyle(fontSize: 13, color: s.onSurfaceVariant)),
        const SizedBox(height: 10),
        if (_keyFields.isEmpty)
          const EmptyState('没有密钥字段')
        else
          for (final f in _keyFields) ...[
            TextField(
              controller: _keyCtrls['${f['路径'] ?? ''}'],
              onChanged: (_) => _edit(() {}),
              decoration: InputDecoration(
                labelText: '${f['名'] ?? f['键'] ?? f['路径'] ?? ''}',
                hintText: _keyHint(f),
              ),
            ),
            const SizedBox(height: 12),
          ],
      ],
    );
  }

  String _keyHint(Map<String, dynamic> f) {
    final mask = '${f['掩'] ?? ''}'.trim();
    if (mask.isEmpty || mask == '未配置') return '未配置，留空＝不改';
    return '留空＝不改（$mask）';
  }

  /// 模型名：有候选给下拉，一个都拉不到就退回文本框（别拿编的名单糊弄）
  Widget _modelField() {
    final items = <String>{if (_model.isNotEmpty) _model, ..._models}.toList();
    if (items.isEmpty) {
      return TextField(
        decoration: const InputDecoration(labelText: '模型', hintText: '拉不到模型表，手填试试'),
        onChanged: (v) => _edit(() => _model = v.trim()),
      );
    }
    return DropdownButtonFormField<String>(
      initialValue: items.contains(_model) ? _model : null,
      decoration: const InputDecoration(labelText: '模型'),
      items: [
        for (final m in items)
          DropdownMenuItem(value: m, child: Text(m, overflow: TextOverflow.ellipsis))
      ],
      onChanged: (v) {
        if (v != null) _edit(() => _model = v);
      },
    );
  }

  Future<void> _test() async {
    setState(() => _testing = true);
    final r = await ConsoleApi.testModel({
      '人格': _persona,
      '址': _addrCtrl.text.trim(),
      '模型': _model,
    });
    if (!mounted) return;
    setState(() {
      _testing = false;
      if (r['ok'] == true) {
        _testLevel = 'on';
        _testText = '用时 ${r['用时'] ?? '?'} 秒，她回了「${r['回话'] ?? '（空）'}」，'
            '${r['tokens'] ?? '?'} token，模型 ${r['模型'] ?? _model}';
      } else {
        _testLevel = 'err';
        _testText = '${r['message'] ?? '没通'}';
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

    // 密钥：框里留空＝不改（后端不回真值，只有掩码）；填了才算改动
    final keyChanged = <String, dynamic>{};
    for (final f in _keyFields) {
      final p = '${f['路径'] ?? ''}';
      if (p.isEmpty) continue;
      final v = (_keyCtrls[p]?.text ?? '').trim();
      if (v.isNotEmpty) keyChanged[p] = v;
    }

    if (changed.isEmpty && keyChanged.isEmpty) {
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
      parts.add(r['ok'] == true
          ? '${r['输出'] ?? '存好了'}'
          : '保存失败：${r['message'] ?? ''}');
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
      parts.add(r['ok'] == true
          ? '${r['输出'] ?? '存好了'}'
          : '保存失败：${r['message'] ?? ''}');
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
      ..showSnackBar(SnackBar(
        content: Text(text),
        backgroundColor: ok ? null : s.errorContainer,
      ));
  }
}

/// 人格设定页 | 她是谁（人设卡片）+ 状态 / 记忆 / 心情
library;

import 'dart:async';

import 'package:flutter/material.dart';

import '../api.dart';
import '../main.dart' show Look;
import '../件.dart';

class PersonaPage extends StatefulWidget {
  const PersonaPage({super.key, required this.look});
  final Look look;

  @override
  State<PersonaPage> createState() => _PersonaPageState();
}

class _PersonaPageState extends State<PersonaPage> {
  String _sel = '';
  List<String> _names = [];
  Map<String, dynamic>? _persona; // 人格页回包
  Map<String, dynamic> _memory = {}; // 记忆页回包（计数）
  Map<String, dynamic> _mood = {}; // 情绪页回包（心情）
  String _err = '';
  bool _loading = true;
  Timer? _timer;

  // 人设字段的编辑框：路径 → 控制器；_orig 记着拉下来时的值，保存时只发改过的
  final _ctrls = <String, TextEditingController>{};
  final _orig = <String, String>{};

  @override
  void initState() {
    super.initState();
    _pull(reloadForm: true);
    _timer = Timer.periodic(const Duration(seconds: 5), (_) => _pull());
  }

  @override
  void dispose() {
    _timer?.cancel();
    for (final c in _ctrls.values) {
      c.dispose();
    }
    super.dispose();
  }

  Future<void> _pull({bool reloadForm = false}) async {
    final p = await ConsoleApi.persona(_sel);
    if (!mounted) return;
    if (p['ok'] != true) {
      setState(() {
        _loading = false;
        _err = '${p['message'] ?? '拉不到'}';
      });
      return;
    }
    final mem = await ConsoleApi.memory(_sel);
    final md = await ConsoleApi.mood(_sel);
    if (!mounted) return;
    setState(() {
      _loading = false;
      _err = '';
      _persona = p;
      _memory = mem;
      _mood = md;
      final names =
          ((p['人格们'] as List?) ?? const []).map((e) => e.toString()).toList();
      if (names.isNotEmpty) _names = names;
      if (_sel.isEmpty || !_names.contains(_sel)) {
        _sel = '${p['看的'] ?? (_names.isNotEmpty ? _names.first : '')}';
      }
    });
    if (reloadForm) _fillForm();
  }

  /// 把 人设卡片.yaml 的字段灌进编辑框（只在换人 / 首拉 / 保存后做，
  /// 定时刷新不碰编辑框 —— 不能把人正打到一半的字冲掉）
  void _fillForm() {
    final fields = _fields();
    final seen = <String>{};
    for (final f in fields) {
      final path = '${f['路径']}';
      final val = '${f['值'] ?? ''}';
      seen.add(path);
      _orig[path] = val;
      final c = _ctrls[path];
      if (c == null) {
        _ctrls[path] = TextEditingController(text: val);
      } else {
        c.text = val;
      }
    }
    for (final path in _ctrls.keys.toList()) {
      if (!seen.contains(path)) {
        _ctrls[path]!.dispose();
        _ctrls.remove(path);
        _orig.remove(path);
      }
    }
  }

  List<Map<String, dynamic>> _fields() {
    final table = (_persona?['表'] as List?) ?? const [];
    if (table.isEmpty) return const [];
    final fields = (table.first['字段'] as List?) ?? const [];
    return [for (final x in fields) if (x is Map) Map<String, dynamic>.from(x)];
  }

  Map<String, dynamic>? _sheet() {
    final table = (_persona?['表'] as List?) ?? const [];
    return table.isEmpty ? null : Map<String, dynamic>.from(table.first as Map);
  }

  Future<void> _save() async {
    final changed = <String, dynamic>{};
    for (final e in _ctrls.entries) {
      if (e.value.text != (_orig[e.key] ?? '')) changed[e.key] = e.value.text;
    }
    if (changed.isEmpty) {
      _toast('没有改动');
      return;
    }
    final sheet = _sheet();
    final d = await ConsoleApi.saveParams({
      '档': '${sheet?['档'] ?? '人格'}',
      '文件': '${sheet?['文件'] ?? '人设卡片.yaml'}',
      '人格': _sel,
      '改动': changed,
    });
    if (!mounted) return;
    _toast(
        '${d['ok'] == true ? (d['输出'] ?? '已保存') : '保存失败：${d['message'] ?? ''}'}');
    if (d['ok'] == true) await _pull(reloadForm: true);
  }

  void _toast(String text) {
    ScaffoldMessenger.of(context)
        .showSnackBar(SnackBar(content: Text(text.replaceAll('\n', ' | '))));
  }

  @override
  Widget build(BuildContext context) {
    final s = Theme.of(context).colorScheme;
    if (_loading && _persona == null) {
      return const Center(child: CircularProgressIndicator());
    }
    return ListView(
      padding: const EdgeInsets.all(16),
      children: [
        const Text('人格设定',
            style: TextStyle(fontSize: 18, fontWeight: FontWeight.w500)),
        if (_names.isNotEmpty)
          FilterRow(label: '人格', children: [
            for (final n in _names)
              ChoiceChip(
                label: Text(n),
                selected: n == _sel,
                onSelected: (_) {
                  setState(() {
                    _sel = n;
                    _loading = true;
                  });
                  _pull(reloadForm: true);
                },
              ),
          ]),
        const SizedBox(height: 8),
        if (_err.isNotEmpty)
          EmptyState('拉取失败：$_err')
        else ...[
          _basicCard(s),
          const SizedBox(height: 14),
          _statusCard(s),
          const SizedBox(height: 14),
          _memoryCard(s),
          const SizedBox(height: 14),
          _moodCard(s),
        ],
      ],
    );
  }

  // ---------------- 基本信息 ----------------
  Widget _basicCard(ColorScheme s) {
    final fields = _fields();
    return CardBox(
      title: '基本信息',
      foot: Row(
        children: [
          FilledButton(onPressed: _save, child: const Text('保存')),
          const SizedBox(width: 12),
          Flexible(
            child: Text('写进 人设卡片.yaml',
                style: TextStyle(fontSize: 12, color: s.onSurfaceVariant)),
          ),
        ],
      ),
      children: [
        if (_sheet() == null)
          const EmptyState('这个人格还没有「人设卡片.yaml」| 建的时候选「照谁抄」就会带一份过来')
        else
          for (final f in fields) ...[
            Padding(
              padding: const EdgeInsets.only(bottom: 12),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text('${f['名'] ?? f['键'] ?? f['路径']}',
                      style:
                          TextStyle(fontSize: 12.5, color: s.onSurfaceVariant)),
                  const SizedBox(height: 6),
                  if (f['只读'] == true || '${f['类型']}' == '列表')
                    Text('${f['值'] ?? ''}',
                        style: const TextStyle(fontSize: 13, height: 1.5))
                  else
                    TextField(
                      controller: _ctrls['${f['路径']}'],
                      maxLines:
                          ('${f['类型']}' == '多行' || '${f['类型']}' == '长文本')
                              ? 6
                              : 1,
                      decoration: const InputDecoration(
                        border: OutlineInputBorder(),
                        isDense: true,
                      ),
                      style: const TextStyle(fontSize: 13, height: 1.5),
                    ),
                ],
              ),
            ),
          ],
      ],
    );
  }

  // ---------------- 状态 ----------------
  Widget _statusCard(ColorScheme s) {
    Map<String, dynamic> st = {};
    for (final x in ((_persona?['状态'] as List?) ?? const [])) {
      if (x is Map && '${x['名']}' == _sel) st = Map<String, dynamic>.from(x);
    }
    final running = st['在跑'] == true;
    final hasData = st['有数据'] == true;
    return CardBox(
      title: '状态',
      children: [
        Wrap(
          spacing: 8,
          runSpacing: 8,
          children: [
            StatusPill(running ? '在跑' : '没跑', level: running ? 'on' : ''),
            StatusPill(hasData ? '有数据' : '没数据',
                level: hasData ? 'on' : 'warn'),
          ],
        ),
        if (!hasData) ...[
          const SizedBox(height: 10),
          Text('刚建的人格，人设还没填',
              style: TextStyle(fontSize: 12.5, color: s.onSurfaceVariant)),
        ],
      ],
    );
  }

  // ---------------- 记忆 ----------------
  Widget _memoryCard(ColorScheme s) {
    final m = _memory;
    if (m['ok'] != true) {
      return CardBox(
        title: '记忆',
        children: [EmptyState('拉取失败：${m['message'] ?? ''}')],
      );
    }
    final counts = (m['计数'] is Map)
        ? Map<String, dynamic>.from(m['计数'] as Map)
        : <String, dynamic>{};
    String n(dynamic v) => '${v ?? 0}';
    return CardBox(
      title: '记忆',
      children: [
        KvGrid(pairs: [
          ['记忆条数', n(counts['记忆条数'])],
          ['记过几人', n(counts['记过几个人'])],
          ['卡片大小', _bytes(counts['记忆卡大小'])],
          ['日记篇数', n(counts['日记篇数'])],
          ['日记原稿', n(counts['日记原稿'])],
          ['账本条数', n(counts['账本条数'])],
          ['经验条数', n(counts['经验条数'])],
          ['最后维护', '${counts['最后维护'] ?? '—'}'],
        ]),
      ],
    );
  }

  // ---------------- 心情 ----------------
  Widget _moodCard(ColorScheme s) {
    final m = _mood;
    if (m['ok'] != true) {
      return CardBox(
        title: '心情',
        children: [EmptyState('拉取失败：${m['message'] ?? ''}')],
      );
    }
    final mood = (m['心情'] is Map)
        ? Map<String, dynamic>.from(m['心情'] as Map)
        : <String, dynamic>{};
    final name = '${mood['心情'] ?? '平常'}';
    final reason = '${mood['原因'] ?? ''}';
    final feels = ((mood['感觉'] as List?) ?? const []);
    final level = switch (name) {
      '平常' => 'on',
      '生气' => 'err',
      '被冷落' => 'warn',
      _ => '',
    };
    return CardBox(
      title: '心情',
      children: [
        Wrap(
          spacing: 10,
          runSpacing: 8,
          crossAxisAlignment: WrapCrossAlignment.center,
          children: [
            StatusPill(name, level: level),
            if (reason.isNotEmpty)
              Text(reason,
                  style: TextStyle(fontSize: 12.5, color: s.onSurfaceVariant)),
          ],
        ),
        const SizedBox(height: 12),
        if (feels.isEmpty)
          const EmptyState('这会儿没什么起伏',
              icon: Icons.sentiment_neutral_outlined)
        else
          for (final x in feels)
            if (x is Map) ...[
              Padding(
                padding: const EdgeInsets.only(bottom: 8),
                child: Row(
                  children: [
                    SizedBox(
                      width: 64,
                      child: Text('${x['名'] ?? ''}',
                          style: TextStyle(
                              fontSize: 12.5, color: s.onSurfaceVariant)),
                    ),
                    Expanded(
                      child: LinearProgressIndicator(
                        value: (double.tryParse('${x['值'] ?? 0}') ?? 0)
                                .clamp(0, 100) /
                            100,
                        minHeight: 6,
                        borderRadius: BorderRadius.circular(999),
                      ),
                    ),
                    SizedBox(
                      width: 52,
                      child: Text('${x['值'] ?? 0}',
                          textAlign: TextAlign.right,
                          style: const TextStyle(
                              fontSize: 12,
                              fontFeatures: [FontFeature.tabularFigures()])),
                    ),
                  ],
                ),
              ),
            ],
      ],
    );
  }

  static String _bytes(dynamic v) {
    final b = (v is num ? v.toDouble() : double.tryParse('$v') ?? 0);
    if (b < 1024) return '${b.toStringAsFixed(0)} B';
    if (b < 1024 * 1024) return '${(b / 1024).toStringAsFixed(1)} KB';
    return '${(b / 1024 / 1024).toStringAsFixed(1)} MB';
  }
}

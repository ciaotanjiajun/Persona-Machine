/// 人格设定页 | 她是谁（人设卡片）+ 状态 / 记忆 / 心情
library;

import 'dart:async';

import 'package:flutter/material.dart';

import '../api.dart';
import '../main.dart' show Look;
import '../widgets.dart';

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
    // 三个接口互不依赖，并行拉取减少等待
    final (p, mem, md) = await (
      ConsoleApi.persona(_sel),
      ConsoleApi.memory(_sel),
      ConsoleApi.mood(_sel),
    ).wait;
    if (!mounted) return;
    if (p['ok'] != true) {
      setState(() {
        _loading = false;
        _err = '${p['message'] ?? '拉不到'}';
      });
      return;
    }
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

  // ---------------- 创建 / 删除 / 起停人格 ----------------
  Future<void> _openCreate() async {
    final from = ((_persona?['抄自们'] as List?) ?? const [])
        .map((e) => e.toString())
        .toList();
    final nameCtrl = TextEditingController();
    final showCtrl = TextEditingController();
    final portCtrl = TextEditingController();
    var fromSel = from.contains(_sel) ? _sel : (from.isNotEmpty ? from.first : '');
    final yes = await showDialog<bool>(
      context: context,
      builder: (c) => StatefulBuilder(
        builder: (c, setS) => AlertDialog(
          title: const Text('创建人格'),
          content: SingleChildScrollView(
            child: Column(mainAxisSize: MainAxisSize.min, children: [
              TextField(
                controller: nameCtrl,
                decoration: const InputDecoration(labelText: '人格名（必填，也是目录名）'),
              ),
              const SizedBox(height: 12),
              TextField(
                controller: showCtrl,
                decoration: const InputDecoration(labelText: '显示名（空 = 用上面的名）'),
              ),
              const SizedBox(height: 12),
              DropdownButtonFormField<String>(
                initialValue: fromSel.isEmpty ? null : fromSel,
                decoration: const InputDecoration(labelText: '照谁抄配置'),
                items: [
                  const DropdownMenuItem<String>(value: '', child: Text('不抄（自己填）')),
                  for (final n in from)
                    DropdownMenuItem<String>(value: n, child: Text('照「$n」抄')),
                ],
                onChanged: (v) => setS(() => fromSel = v ?? ''),
              ),
              const SizedBox(height: 12),
              TextField(
                controller: portCtrl,
                keyboardType: TextInputType.number,
                decoration: const InputDecoration(labelText: '监听口（空 = 自动挑一个）'),
              ),
            ]),
          ),
          actions: [
            TextButton(onPressed: () => Navigator.pop(c, false), child: const Text('取消')),
            FilledButton(onPressed: () => Navigator.pop(c, true), child: const Text('创建')),
          ],
        ),
      ),
    );
    if (yes != true) return;
    final name = nameCtrl.text.trim();
    if (name.isEmpty) {
      _toast('先填个人格名');
      return;
    }
    final d = await ConsoleApi.savePersona({
      '名': name,
      '名称': showCtrl.text.trim(),
      '抄自': fromSel,
      '端口': int.tryParse(portCtrl.text.trim()) ?? 0,
    });
    if (!mounted) return;
    _toast('${d['ok'] == true ? (d['输出'] ?? '已建') : '创建失败：${d['message'] ?? ''}'}');
    if (d['ok'] == true) {
      final made = d['造的'] is Map ? '${(d['造的'] as Map)['人格'] ?? name}' : name;
      setState(() {
        _sel = made;
        _loading = true;
      });
      await _pull(reloadForm: true);
    }
  }

  Future<void> _deletePersona() async {
    if (_sel.isEmpty) return;
    final yes = await showDialog<bool>(
      context: context,
      builder: (c) => AlertDialog(
        title: Text('删掉「$_sel」？'),
        content: const Text('整个 数据/人格/<名>/ 会挪进 备份/（不是删除）：人设、记忆、日记都在里面，要找回搬回来就行。'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(c, false), child: const Text('算了')),
          FilledButton(onPressed: () => Navigator.pop(c, true), child: const Text('挪进备份')),
        ],
      ),
    );
    if (yes != true) return;
    final d = await ConsoleApi.deletePersona(_sel);
    if (!mounted) return;
    _toast('${d['ok'] == true ? (d['输出'] ?? '已删') : '删除失败：${d['message'] ?? ''}'}');
    if (d['ok'] == true) {
      setState(() {
        _sel = '';
        _loading = true;
      });
      await _pull(reloadForm: true);
    }
  }

  Future<void> _runPersona(bool on) async {
    if (_sel.isEmpty) return;
    final d = await ConsoleApi.personaRun(_sel, on);
    if (!mounted) return;
    _toast('${d['ok'] == true ? (d['输出'] ?? '') : '${d['message'] ?? '没成'}'}');
    await _pull(reloadForm: true);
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
        PageHeader(title: '人格设定', actions: [
          FilledButton.tonalIcon(
            onPressed: _openCreate,
            icon: const Icon(Icons.person_add_alt, size: 18),
            label: const Text('创建人格'),
          ),
          const SizedBox(width: 8),
          TextButton(
            onPressed: _sel.isEmpty ? null : _deletePersona,
            child: const Text('删除人格'),
          ),
        ]),
        const SizedBox(height: 14),
        if (_names.isNotEmpty) ...[
          FilterRow(label: '人格', children: [
            for (final n in _names)
              Choice(n, selected: n == _sel, onTap: () {
                  setState(() {
                    _sel = n;
                    _loading = true;
                  });
                  _pull(reloadForm: true);
                },
              ),
          ]),
          const SizedBox(height: 12),
        ],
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
                style: TextStyle(fontSize: 13, color: s.onSurfaceVariant)),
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
                          TextStyle(fontSize: 13, color: s.onSurfaceVariant)),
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
              style: TextStyle(fontSize: 13, color: s.onSurfaceVariant)),
        ],
        const SizedBox(height: 10),
        Row(children: [
          FilledButton.tonal(
            onPressed: (running || _sel.isEmpty) ? null : () => _runPersona(true),
            child: const Text('启动'),
          ),
          const SizedBox(width: 8),
          OutlinedButton(
            onPressed: (!running || _sel.isEmpty) ? null : () => _runPersona(false),
            child: const Text('停止'),
          ),
        ]),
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
          ['卡片大小', fmtSize(counts['记忆卡大小'])],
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
                  style: TextStyle(fontSize: 13, color: s.onSurfaceVariant)),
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
                              fontSize: 13, color: s.onSurfaceVariant)),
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
                              fontSize: 13,
                              fontFeatures: [FontFeature.tabularFigures()])),
                    ),
                  ],
                ),
              ),
            ],
      ],
    );
  }

}

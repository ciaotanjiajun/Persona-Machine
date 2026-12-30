/// 机器参数页 | 机器级/人格级那几份 yaml 的参数表
///
/// 「她怎么活」的数字和开关：机器参数 / 通用规则 / 平台配置（出话规矩）/ 框架层。
/// 每份文件一张卡，字段按分组摊开；改完「保存」走 POST /api/params
/// （逐行只改动过的那几个键，注释和顺序一个字节不动）。
library;

import 'dart:async';

import 'package:flutter/material.dart';

import '../api.dart';
import '../main.dart' show Look;
import '../widgets.dart';

class ParamsPage extends StatefulWidget {
  const ParamsPage({super.key, required this.look});
  final Look look;

  @override
  State<ParamsPage> createState() => _ParamsPageState();
}

class _ParamsPageState extends State<ParamsPage> {
  String _persona = '';
  List<String> _personas = [];

  Map<String, dynamic>? _data;
  String _err = '';
  bool _dirty = false;
  bool _busy = false;
  Timer? _timer;

  /// 表单态，键 = 「文件|路径」：文本格用控制器，开关/下拉用值
  final _ctrls = <String, TextEditingController>{};
  final _sw = <String, bool>{};
  final _dd = <String, String>{};

  /// 拉到手的原值，改没改跟它比
  final _init = <String, String>{};

  @override
  void initState() {
    super.initState();
    _pull();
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

  Future<void> _pull() async {
    final d = await ConsoleApi.params(_persona);
    if (!mounted) return;
    if (d['ok'] != true) {
      if (_data == null) setState(() => _err = '${d['message'] ?? '拉不到'}');
      return;
    }
    // 正在编辑就不覆盖表单，免得把没存的改动冲掉
    if (!_dirty) _apply(d);
    setState(() {
      _err = '';
      _data = d;
      final names =
          ((d['人格们'] as List?) ?? const []).map((e) => e.toString()).toList();
      if (names.isNotEmpty) _personas = names;
      if (_persona.isEmpty) _persona = '${d['看的'] ?? ''}';
    });
  }

  void _switchPersona(String p) {
    if (p == _persona) return;
    setState(() {
      _persona = p;
      _dirty = false;
      _data = null;
      _err = '';
      for (final c in _ctrls.values) {
        c.dispose();
      }
      _ctrls.clear();
      _sw.clear();
      _dd.clear();
      _init.clear();
    });
    _pull();
  }

  /// 把回包摊进表单：控制器文本不动就不重设（保住光标），消失的格子顺手清掉
  void _apply(Map<String, dynamic> d) {
    final nextCtrls = <String, TextEditingController>{};
    final nextSw = <String, bool>{};
    final nextDd = <String, String>{};
    final nextInit = <String, String>{};
    for (final raw in (d['表'] as List? ?? [])) {
      final file = '${(raw as Map)['文件'] ?? ''}';
      for (final raw2 in (raw['字段'] as List? ?? [])) {
        final fld = (raw2 as Map).cast<String, dynamic>();
        final key = '$file|${fld['路径'] ?? ''}';
        final old = '${fld['值'] ?? ''}';
        nextInit[key] = old;
        if (fld['只读'] == true) continue;
        if (_isSwitch(fld)) {
          nextSw[key] = _asBool(old);
        } else if (_options(fld).isNotEmpty) {
          nextDd[key] = old;
        } else {
          final c = _ctrls[key];
          if (c == null) {
            nextCtrls[key] = TextEditingController(text: old);
          } else {
            if (c.text != old) {
              c.text = old;
              c.selection = TextSelection.collapsed(offset: old.length);
            }
            nextCtrls[key] = c;
          }
        }
      }
    }
    for (final e in _ctrls.entries) {
      if (!nextCtrls.containsKey(e.key)) e.value.dispose();
    }
    _ctrls
      ..clear()
      ..addAll(nextCtrls);
    _sw
      ..clear()
      ..addAll(nextSw);
    _dd
      ..clear()
      ..addAll(nextDd);
    _init
      ..clear()
      ..addAll(nextInit);
    _dirty = false;
  }

  bool _isSwitch(Map fld) => '${fld['类型'] ?? ''}' == '开关';

  /// 出话.gate_chance.<类> 只在对应 出话.gate.<类> 选「预设」时才露出来。
  /// 选「模型判断」的那类没有概率可抽，收起来省得误调（2026-12-28 用户：「每类独立概率」）。
  bool _visible(String file, Map fld) {
    final path = '${fld['路径'] ?? ''}';
    // 语音段统一在「模型配置」页的「语音」卡片里改（地址/模型/音色/参考音频/
    // 风格/格式/字数/上限/开关都在那），这里不再重复列出，免得两处不知道听谁的。
    if (path.startsWith('框架.voice.')) return false;
    if (!path.startsWith('出话.gate_chance.')) return true;
    final cls = path.substring('出话.gate_chance.'.length);
    // 「主动搭话概率」是高频项：不管「主动搭话」那档选的是「预设」还是
    // 「模型判断」都常驻露出，非预设时在格底标一句「选预设才生效」，
    // 免得整行消失、用户翻遍配置找不到（2026-12-30）。其余四类仍随预设展开。
    if (cls == 'group_free') return true;
    return (_dd['$file|出话.gate.$cls'] ?? '') == '预设';
  }

  List<String> _options(Map fld) {
    final o = fld['选项'];
    return o is List ? [for (final x in o) '$x'] : const [];
  }

  bool _asBool(String v) =>
      const {'true', 'yes', '1', '开', '是'}.contains(v.trim().toLowerCase());

  /// 一个格子当前的值（存盘和比对都走它）
  String _cur(String key, Map fld) {
    if (_isSwitch(fld)) return (_sw[key] ?? false) ? 'true' : 'false';
    if (_options(fld).isNotEmpty) return _dd[key] ?? '';
    return _ctrls[key]?.text ?? '';
  }

  @override
  Widget build(BuildContext context) {
    if (_data == null) {
      return Center(
        child: _err.isEmpty
            ? const CircularProgressIndicator()
            : EmptyState('机器参数拉不到：$_err', icon: Icons.cloud_off_outlined),
      );
    }
    final tables = (_data!['表'] as List? ?? []);
    return ListView(
      padding: const EdgeInsets.all(16),
      children: [
        PageHeader(title: '机器参数', actions: [
          FilledButton(
            onPressed: (_dirty && !_busy) ? _save : null,
            child: Text(_dirty ? '保存' : '没改动'),
          ),
        ]),
        const SizedBox(height: 8),
        PersonaBar(names: _personas, selected: _persona, onTap: _switchPersona),
        const SizedBox(height: 6),
        if (tables.isEmpty)
          const EmptyState('没有可摊的参数文件')
        else
          for (final raw in tables) ...[
            _fileCard((raw as Map).cast<String, dynamic>()),
            const SizedBox(height: 12),
          ],
      ],
    );
  }

  // 日常会调的项，默认露出；其余收进「高级设置」折叠，避免 88 项平铺看花眼
  // （2026-12-30 用户：「配置太多不知道怎么设置」）。想改常用范围，动这张表即可。
  static const Set<String> _primaryPaths = {
    // 主人准入
    '名单.owners', '名单.private_whitelist', '名单.private_blacklist',
    // 通用规则（人格调教文本，全部常设）
    'rules.say_human', 'rules.say_time', 'rules.never_ai', 'rules.privacy',
    'rules.low_chat', 'rules.task_words', 'rules.group_tone', 'rules.constitution',
    // 出话：字数 + 五类 gate（含其概率，联动后紧跟）
    '出话.hard_chars', '出话.chance',
    '出话.gate.private', '出话.gate.group_at', '出话.gate.group_at_soft',
    '出话.gate.group_free', '出话.gate.poke',
    // 群聊准入
    '群聊.enable', '群聊.at_only', '群聊.whitelist', '群聊.blacklist',
    // 语音已统一到「模型配置」页的语音卡片，这里只留框架并发
    '框架.concurrency',
  };

  Widget _fileCard(Map<String, dynamic> file) {
    final s = Theme.of(context).colorScheme;
    final name = '${file['文件'] ?? ''}';
    final owner = '${file['人格'] ?? ''}';
    final fields = [
      for (final x in (file['字段'] as List? ?? [])) (x as Map).cast<String, dynamic>()
    ];
    // 按顶层段分组（基础.会话缓存条数 → 基础），组名查回包带的词典
    final groupNames = ((file['组名'] ?? const {}) as Map).cast<String, dynamic>();
    // 选「预设」时，对应概率格紧跟在它的 gate 下拉下面即时展开，不用翻到一整段末尾
    // （2026-12-30 用户：「改成预设就弹出可配置项」）。
    final byPath = <String, Map<String, dynamic>>{
      for (final fld in fields) '${fld['路径'] ?? ''}': fld,
    };
    final placed = <String>{};
    final ordered = <Map<String, dynamic>>[];
    for (final fld in fields) {
      if (!_visible(name, fld)) continue;
      final path = '${fld['路径'] ?? ''}';
      if (path.startsWith('出话.gate_chance.')) continue; // 随所属 gate 插在下面
      ordered.add(fld);
      if (path.startsWith('出话.gate.')) {
        final cls = path.substring('出话.gate.'.length);
        final chancePath = '出话.gate_chance.$cls';
        final chance = byPath[chancePath];
        if (chance != null && _visible(name, chance)) {
          ordered.add(chance);
          placed.add(chancePath);
        }
      }
    }
    // 兜底：没有配对 gate 的孤儿概率字段仍按原顺序显示，不丢项
    for (final fld in fields) {
      final path = '${fld['路径'] ?? ''}';
      if (!path.startsWith('出话.gate_chance.') || placed.contains(path)) continue;
      if (_visible(name, fld)) ordered.add(fld);
    }
    // 概率格跟随它所属 gate 的常用/高级归类，别被拆到两个区
    final advanced = <Map<String, dynamic>>[];
    final primary = <Map<String, dynamic>>[];
    for (final fld in ordered) {
      final path = '${fld['路径'] ?? ''}';
      final isChance = path.startsWith('出话.gate_chance.');
      final cls = isChance ? path.substring('出话.gate_chance.'.length) : '';
      final isPrimary = _primaryPaths.contains(path) ||
          (isChance && _primaryPaths.contains('出话.gate.$cls'));
      (isPrimary ? primary : advanced).add(fld);
    }
    return CardBox(
      title: '${file['标题'] ?? name}',
      actions: [
        Text('$name${owner.isEmpty ? '' : '「$owner」'} | ${file['改于'] ?? ''}',
            style: TextStyle(fontSize: 13, color: s.onSurfaceVariant)),
      ],
      children: [
        ..._groupRows(name, primary, groupNames),
        if (advanced.isNotEmpty)
          Padding(
            padding: const EdgeInsets.only(top: 8),
            child: ExpansionTile(
              tilePadding: const EdgeInsets.symmetric(horizontal: 4),
              title: Text('高级设置（${advanced.length} 项，一般不用动）',
                  style: TextStyle(fontSize: 13, color: s.onSurfaceVariant)),
              childrenPadding: const EdgeInsets.only(top: 4),
              children: _groupRows(name, advanced, groupNames),
            ),
          ),
      ],
    );
  }

  List<Widget> _groupRows(
      String file, List<Map<String, dynamic>> flds, Map<String, dynamic> groupNames) {
    final s = Theme.of(context).colorScheme;
    final order = <String>[];
    final groups = <String, List<Map<String, dynamic>>>{};
    for (final fld in flds) {
      final path = '${fld['路径'] ?? ''}';
      final seg = path.contains('.') ? path.split('.').first : '顶层';
      (groups[seg] ??= []).add(fld);
      if (!order.contains(seg)) order.add(seg);
    }
    return [
      for (final seg in order) ...[
        if (order.length > 1)
          Padding(
            padding: const EdgeInsets.only(top: 4, bottom: 6),
            child: Text('${groupNames[seg] ?? seg}',
                style: TextStyle(
                    fontSize: 13,
                    fontWeight: FontWeight.w500,
                    color: s.onSurfaceVariant)),
          ),
        for (final fld in groups[seg]!) _fieldRow(file, fld),
      ],
    ];
  }

  Widget _fieldRow(String file, Map<String, dynamic> fld) {
    final s = Theme.of(context).colorScheme;
    final path = '${fld['路径'] ?? ''}';
    final label = '${fld['名'] ?? path}';
    final kind = '${fld['类型'] ?? ''}';
    final key = '$file|$path';
    final opts = _options(fld);

    Widget control;
    if (fld['只读'] == true) {
      control = Tooltip(
        message: '${fld['值'] ?? ''}',
        triggerMode: TooltipTriggerMode.tap,
        child: Text('${fld['值'] ?? ''}',
            textAlign: TextAlign.right,
            maxLines: 1,
            overflow: TextOverflow.ellipsis,
            style: TextStyle(fontSize: 13, color: s.onSurfaceVariant)),
      );
    } else if (_isSwitch(fld)) {
      control = Align(
        alignment: Alignment.centerRight,
        child: Switch(
          value: _sw[key] ?? false,
          onChanged: (v) => setState(() {
            _sw[key] = v;
            _dirty = true;
          }),
        ),
      );
    } else if (opts.isNotEmpty) {
      final cur = _dd[key] ?? '';
      control = InstantSelectField<String>(
        value: opts.contains(cur) ? cur : null,
        isExpanded: true,
        options: [
          for (final o in opts) SelectOption(value: o, label: o),
        ],
        onChanged: (v) => setState(() {
          if (v != null) _dd[key] = v;
          _dirty = true;
        }),
      );
    } else {
      final multiline = kind == '多行' || kind == '长文本' || kind == '列表';
      control = TextField(
        controller: _ctrls[key],
        maxLines: multiline ? 5 : 1,
        minLines: multiline ? 2 : 1,
        keyboardType: (kind == '整数' || kind == '小数') ? TextInputType.number : null,
        onChanged: (_) => setState(() => _dirty = true),
      );
    }
    // 主动搭话概率常驻时，若「主动搭话」档还是「模型判断」，说明这格暂不生效，
    // 给用户指条明路（不藏起来，免得又找不到）。
    if (path == '出话.gate_chance.group_free' &&
        (_dd['$file|出话.gate.group_free'] ?? '') != '预设') {
      control = Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          control,
          Text('选「主动搭话 = 预设」后按这个概率抽签',
              style: TextStyle(fontSize: 11, color: s.outline)),
        ],
      );
    }
    // 特别长的文本（如通用规则里上千字的提示词）：默认收成一行「字数摘要」，
    // 点开才展开完整编辑框，做成二级菜单，免得几条长规则把整页撑爆。
    // controller 在 initState 就已建好，折叠不影响 _save() 读值。
    final rawLen = (_init[key] ?? '').trim().length;
    if (fld['只读'] != true && opts.isEmpty && !_isSwitch(fld) &&
        rawLen > 120) {
      return Padding(
        padding: const EdgeInsets.symmetric(vertical: 4),
        child: ExpansionTile(
          shape: RoundedRectangleBorder(
              borderRadius: BorderRadius.circular(12)),
          tilePadding: const EdgeInsets.symmetric(horizontal: 8),
          title: Row(
            children: [
              SizedBox(
                width: 96,
                child: Tooltip(
                  message: path,
                  child: Text(label,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: TextStyle(
                          fontSize: 13, color: s.onSurfaceVariant)),
                ),
              ),
              const SizedBox(width: 12),
              Expanded(
                child: Text('$rawLen 字 · 点开编辑',
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(fontSize: 12, color: s.onSurfaceVariant)),
              ),
            ],
          ),
          childrenPadding: const EdgeInsets.fromLTRB(8, 0, 8, 8),
          children: [
            TextField(
              controller: _ctrls[key],
              maxLines: 12,
              minLines: 6,
              onChanged: (_) => setState(() => _dirty = true),
            ),
          ],
        ),
      );
    }
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 5),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          SizedBox(
            width: 104,
            child: Padding(
              padding: const EdgeInsets.only(top: 12),
              child: Tooltip(
                message: path,
                child: Text(label,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(fontSize: 13, color: s.onSurfaceVariant)),
              ),
            ),
          ),
          const SizedBox(width: 12),
          Expanded(child: control),
        ],
      ),
    );
  }

  Future<void> _save() async {
    final tables = (_data?['表'] as List? ?? []);
    var done = 0;
    String? bad;
    setState(() => _busy = true);
    for (final raw in tables) {
      final file = (raw as Map).cast<String, dynamic>();
      final name = '${file['文件'] ?? ''}';
      final changed = <String, dynamic>{};
      for (final raw2 in (file['字段'] as List? ?? [])) {
        final fld = (raw2 as Map).cast<String, dynamic>();
        if (fld['只读'] == true) continue;
        if (!_visible(name, fld)) continue;
        final path = '${fld['路径'] ?? ''}';
        final key = '$name|$path';
        final old = _init[key] ?? '';
        final nv = _cur(key, fld);
        final kind = '${fld['类型'] ?? ''}';
        // 整数/小数清空 = 不改（空串进不了数字格）
        if (nv.trim().isEmpty && (kind == '整数' || kind == '小数')) continue;
        if (nv.trim() != old.trim()) changed[path] = nv;
      }
      if (changed.isEmpty) continue;
      final r = await ConsoleApi.saveParams({
        '档': '${file['档'] ?? '机器'}',
        '文件': name,
        '人格': '${file['人格'] ?? ''}'.isEmpty ? _persona : '${file['人格']}',
        '改动': changed,
      });
      if (r['ok'] == true) {
        done += changed.length;
      } else {
        bad ??= '$name：${r['message'] ?? '存失败'}';
      }
    }
    if (!mounted) return;
    setState(() => _busy = false);
    if (bad != null) {
      _snack('✗ $bad', false);
    } else {
      _snack(done == 0 ? '没有改动' : '✓ 存了 $done 项', true);
      if (done > 0) {
        setState(() => _dirty = false);
        _pull();
      }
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

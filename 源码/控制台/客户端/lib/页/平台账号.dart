/// 平台账号页 | 她怎么被连上：一个号一段（号 / 地址 / 令牌）+ 监听口字段。
///
/// 「账号没了」的根子：主题重写时只搬了监听口那几个平铺字段，服务端「端点表」
/// （一个号一段）整个没渲染 —— 页面叫「平台账号」却看不见一个号。这页补回来：
///   · 账号 = 端点表编辑器：号 / 地址 / 令牌三格一行，加号删号都行；
///   · 令牌框留空＝沿用原来那把（服务端还会照连接控制台那份自动补），
///     2026-11-26 就是手抄 token 抄错一位撞了 401 —— 这格不该由人填；
///   · 「连接那边的号」只读摆一份，照抄进来就行；
///   · 监听口（listen_host/port/path）还是原来的字段表。
/// 标识符一律 ASCII（这工具链 Dart 禁止中文标识符）。
library;

import 'dart:async';

import 'package:flutter/material.dart';

import '../api.dart';
import '../main.dart' show Look;
import '../件.dart';

class PlatformPage extends StatefulWidget {
  const PlatformPage({super.key, required this.look});
  final Look look;

  @override
  State<PlatformPage> createState() => _PlatformPageState();
}

/// 端点草稿一行：号 / 地址 / 令牌 三个框（令牌留空＝沿用原来那把）。
/// 平台是端点自己报的（认平台() 问 app_name），不是人填的配置项 —— 只读显示。
class _EpRow {
  _EpRow({String uin = '', String url = '', String mask = '', String platform = ''})
      : uin = TextEditingController(text: uin),
        url = TextEditingController(text: url),
        tok = TextEditingController(),
        platform = platform,
        mask = mask;

  final TextEditingController uin;
  final TextEditingController url;
  final TextEditingController tok;
  final String platform; // 所属平台（端点自己报的，只读）
  final String mask; // 原令牌掩码（只当提示，真值不落页面）

  void dispose() {
    uin.dispose();
    url.dispose();
    tok.dispose();
  }
}

class _PlatformPageState extends State<PlatformPage> {
  Map<String, dynamic>? _d; // /api/platform 整包
  List<Map<String, dynamic>> _fields = [];
  final Map<String, TextEditingController> _ctrls = {};
  final List<_EpRow> _rows = [];
  bool _dirty = false;
  bool _loading = true;
  String _msg = '';
  List<String> _personas = [];
  String _persona = '';
  Timer? _timer;

  @override
  void initState() {
    super.initState();
    _pull();
    // 只在没动过草稿的时候跟服务端对表，别把人正敲的覆盖掉
    _timer = Timer.periodic(const Duration(seconds: 5), (_) {
      if (!_dirty) _pull();
    });
  }

  @override
  void dispose() {
    _timer?.cancel();
    for (final c in _ctrls.values) {
      c.dispose();
    }
    for (final r in _rows) {
      r.dispose();
    }
    super.dispose();
  }

  Future<void> _pull() async {
    final d = await ConsoleApi.platform(_persona);
    if (!mounted) return;
    setState(() {
      _loading = false;
      if (d['ok'] != false) {
        _d = d;
        final names =
            ((d['人格们'] as List?) ?? const []).map((e) => e.toString()).toList();
        if (names.isNotEmpty) _personas = names;
        if (_persona.isEmpty) _persona = '${d['看的'] ?? ''}';
        if (!_dirty) _rebuild(d);
      }
    });
  }

  void _switchPersona(String p) {
    if (p == _persona) return;
    setState(() {
      _persona = p;
      _dirty = false;
      _msg = '';
      _d = null;
      _loading = true;
      for (final c in _ctrls.values) {
        c.dispose();
      }
      _ctrls.clear();
      for (final r in _rows) {
        r.dispose();
      }
      _rows.clear();
      _fields = [];
    });
    _pull();
  }

  void _rebuild(Map<String, dynamic> d) {
    _fields = ((d['字段'] ?? []) as List).cast<Map<String, dynamic>>();
    for (final f in _fields) {
      final key = (f['键'] ?? f['路径'] ?? '').toString();
      if (!_ctrls.containsKey(key)) {
        _ctrls[key] = TextEditingController(text: (f['值'] ?? '').toString());
      }
    }
    final eps = ((d['端点表'] ?? []) as List).cast<Map>();
    final uins = [for (final e in eps) '${e['uin'] ?? ''}'];
    if (_rows.isEmpty || uins.join(',') != [for (final r in _rows) r.uin.text].join(',')) {
      for (final r in _rows) {
        r.dispose();
      }
      _rows
        ..clear()
        ..addAll([
          for (final e in eps)
            _EpRow(
              uin: '${e['uin'] ?? ''}',
              url: '${e['url'] ?? ''}',
              mask: e['有token'] == true ? '${e['掩'] ?? ''}' : '',
              platform: '${e['平台'] ?? ''}',
            ),
        ]);
    }
    _dirty = false;
  }

  void _markDirty() {
    if (!_dirty) setState(() => _dirty = true);
  }

  Future<void> _save() async {
    setState(() => _msg = '存着…');
    // 1. 端点表：令牌留空＝沿用原来那把（服务端还会照连接那份补空的）
    final r1 = await ConsoleApi.endpoints({
      '人格': '${_d?['看的'] ?? ''}',
      '主号': '',
      '端点': [
        for (final r in _rows)
          {
            'uin': r.uin.text.trim(),
            'url': r.url.text.trim(),
            'token': r.tok.text.trim(),
            // 平台是端点自己报的，不传（服务端认平台() 会问 app_name）
          },
      ],
    });
    // 2. 监听口那几个平铺键（档=网络 → 数据/<人格>/网络配置.yaml）
    final form = <String, dynamic>{};
    for (final f in _fields) {
      final key = (f['键'] ?? f['路径'] ?? '').toString();
      final ctrl = _ctrls[key];
      if (ctrl != null) form[key] = ctrl.text.trim();
    }
    final r2 = await ConsoleApi.saveParams({
      '档': '${_d?['档'] ?? '网络'}',
      '文件': '${_d?['文件'] ?? '网络配置.yaml'}',
      '人格': '${_d?['看的'] ?? ''}',
      '改动': form,
    });
    if (!mounted) return;
    setState(() {
      _msg = '${r1['输出'] ?? r1['message'] ?? ''}；${r2['输出'] ?? r2['message'] ?? ''}';
      if (r1['ok'] == true && r2['ok'] == true) _dirty = false;
    });
    await _pull();
  }

  @override
  Widget build(BuildContext context) {
    final s = Theme.of(context).colorScheme;
    final d = _d ?? const <String, dynamic>{};
    final conn = ((d['连接端点'] ?? []) as List).cast<Map>();
    final conflict = '${d['端口冲突'] ?? ''}';
    return ListView(
      padding: const EdgeInsets.all(16),
      children: [
        PageHeader(title: '平台账号', actions: [
          if (_msg.isNotEmpty)
            Flexible(
              child: Text(_msg, style: TextStyle(fontSize: 13, color: s.onSurfaceVariant)),
            ),
          const SizedBox(width: 8),
          FilledButton(
            onPressed: _dirty ? _save : null,
            child: Text(_dirty ? '保存改动' : '没改动'),
          ),
        ]),
        const SizedBox(height: 8),
        PersonaBar(names: _personas, selected: _persona, onTap: _switchPersona),
        const SizedBox(height: 6),
        Text('${d['文件'] ?? '网络配置.yaml'}',
            style: TextStyle(fontSize: 13, color: s.onSurfaceVariant)),
        if ('${d['路径'] ?? ''}'.isNotEmpty) ...[
          const SizedBox(height: 2),
          Text('${d['路径']}',
              style: TextStyle(
                  fontSize: 11, color: s.onSurfaceVariant.withValues(alpha: 0.7))),
        ],
        const SizedBox(height: 14),
        if (_loading)
          const Center(child: CircularProgressIndicator())
        else ...[
          // ---- 账号：一个号一段 ----
          CardBox(
            title: '账号',
            actions: [
              if (conflict.isNotEmpty)
                StatusPill('端口跟「$conflict」撞了', level: 'err'),
            ],
            children: [
              Text('令牌留空＝沿用原来那把。token 是连接那边生成的，保存时也会照那份补上 —— 不用手抄。',
                  style: TextStyle(fontSize: 11, color: s.onSurfaceVariant)),
              const SizedBox(height: 10),
              for (final r in _rows) ...[
                _epRow(r, s),
                const SizedBox(height: 8),
              ],
              if (_rows.isEmpty) const EmptyState('还没有号 —— 加一个，她才知道往哪发话'),
              Align(
                alignment: Alignment.centerLeft,
                child: TextButton.icon(
                  onPressed: () => setState(() {
                    _rows.add(_EpRow());
                    _dirty = true;
                  }),
                  icon: const Icon(Icons.add, size: 18),
                  label: const Text('加一个号'),
                ),
              ),
            ],
          ),
          const SizedBox(height: 16),
          // ---- 监听口：平铺字段 ----
          CardBox(
            title: '监听口',
            children: [
              if (_fields.isEmpty)
                const EmptyState('没有配置字段')
              else
                for (final f in _fields)
                  if (f['只读'] == true)
                    _readOnlyField(f)
                  else
                    _editableField(f),
            ],
          ),
          // ---- 连接那边的号（只读参考，照抄不用手敲） ----
          if (conn.isNotEmpty) ...[
            const SizedBox(height: 16),
            CardBox(
              title: '连接那边的号',
              children: [
                Text('连接控制台在管的号，只读。照抄进上面就成。',
                    style: TextStyle(fontSize: 11, color: s.onSurfaceVariant)),
                const SizedBox(height: 8),
                for (final e in conn) _connRow(e, s),
              ],
            ),
          ],
        ],
        const SizedBox(height: 8),
      ],
    );
  }

  /// 端点一行：号 / 地址 / 令牌 + 平台（只读）+ 删
  Widget _epRow(_EpRow r, ColorScheme s) {
    return Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        SizedBox(width: 170, child: _textField(r.uin, '号', '1508472365')),
        const SizedBox(width: 8),
        Expanded(flex: 3, child: _textField(r.url, '地址', 'http://127.0.0.1:3000')),
        const SizedBox(width: 8),
        Expanded(
          flex: 2,
          child: _textField(r.tok, '令牌',
              r.mask.isEmpty ? '留空＝沿用原来那把' : '留空＝不改（${r.mask}）'),
        ),
        const SizedBox(width: 8),
        // 平台是端点自己报的，只读显示
        SizedBox(
          width: 120,
          child: InputDecorator(
            decoration: const InputDecoration(
              isDense: true,
              labelText: '所属平台',
              labelStyle: TextStyle(fontSize: 13),
            ),
            child: Text(
              r.platform.isEmpty ? '—' : r.platform,
              style: const TextStyle(fontSize: 13),
            ),
          ),
        ),
        IconButton(
          tooltip: '删掉这个号',
          onPressed: () => setState(() {
            r.dispose();
            _rows.remove(r);
            _dirty = true;
          }),
          icon: Icon(Icons.delete_outline, size: 20, color: s.error),
        ),
      ],
    );
  }

  Widget _textField(TextEditingController c, String label, String hint) {
    return TextField(
      controller: c,
      onChanged: (_) => _markDirty(),
      style: const TextStyle(fontSize: 13),
      decoration: InputDecoration(
        isDense: true,
        labelText: label,
        hintText: hint,
        labelStyle: const TextStyle(fontSize: 13),
        hintStyle: const TextStyle(fontSize: 11),
      ),
    );
  }

  /// 连接那边的一行（只读）：头像 + 名号 + 投递 + 照抄
  Widget _connRow(Map e, ColorScheme s) {
    final uin = '${e['uin'] ?? ''}';
    final nick = '${e['昵称'] ?? ''}';
    final name = nick.isEmpty || nick == uin ? uin : '$nick $uin';
    final first = name.isEmpty ? '?' : (name.characters.first);
    return Padding(
      padding: const EdgeInsets.only(bottom: 8),
      child: Row(
        children: [
          CircleAvatar(radius: 14, child: Text(first, style: const TextStyle(fontSize: 11))),
          const SizedBox(width: 8),
          Expanded(
            child: Text('$name · ${e['平台'] ?? '—'} · ${e['url'] ?? '—'}',
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: TextStyle(fontSize: 13, color: s.onSurface)),
          ),
          const SizedBox(width: 8),
          Text('${e['投递'] ?? ''}',
              style: TextStyle(fontSize: 11, color: s.onSurfaceVariant)),
          const SizedBox(width: 8),
          TextButton(
            onPressed: () => setState(() {
              _rows.add(_EpRow(uin: uin, url: '${e['url'] ?? ''}'));
              _dirty = true;
            }),
            child: const Text('照抄'),
          ),
        ],
      ),
    );
  }

  Widget _editableField(Map<String, dynamic> f) {
    final key = (f['键'] ?? f['路径'] ?? '').toString();
    final name = (f['名'] ?? key).toString();
    final ctrl = _ctrls[key] ?? TextEditingController(text: (f['值'] ?? '').toString());
    return Padding(
      padding: const EdgeInsets.only(bottom: 12),
      child: TextField(
        controller: ctrl,
        onChanged: (_) => _markDirty(),
        decoration: InputDecoration(labelText: name),
      ),
    );
  }

  Widget _readOnlyField(Map<String, dynamic> f) {
    final s = Theme.of(context).colorScheme;
    final name = (f['名'] ?? f['键'] ?? '').toString();
    final val = (f['值'] ?? '').toString();
    return Padding(
      padding: const EdgeInsets.only(bottom: 12),
      child: Row(
        children: [
          SizedBox(
            width: 120,
            child: Text(name,
                style: TextStyle(fontSize: 13, color: s.onSurfaceVariant)),
          ),
          Expanded(
            child: Text(val,
                style: TextStyle(
                    fontSize: 13,
                    color: s.outline,
                    fontFeatures: const [FontFeature.tabularFigures()])),
          ),
          Icon(Icons.lock_outline, size: 14, color: s.outline),
        ],
      ),
    );
  }
}

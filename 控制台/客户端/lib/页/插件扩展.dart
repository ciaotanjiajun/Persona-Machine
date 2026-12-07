/// 插件扩展页 | 一插件一张大卡，卡底四钮一行。
///
/// 照旧版控制台（index.html）的最终形态恢复（M3E 重写时被散掉过）：
///   · 一张大卡 = 一个插件（层）：名字 + 总闸开关 + 「N/M 开着」+ 一句话 +
///     这一层小功能名单 + 插件文件清单（.py 文件名 · 大小）；
///   · 卡底一行四钮按顺序排：热重载 / 删除 / 查看信息 / 打开配置
///     （2026-11-30 用户：「四个按钮按顺序排」）；
///   · 查看信息 = 只看不改，只放「她现在什么样」（开关状态 + 记忆/情绪/生活现场
///     的实时状态），元数据不念（2026-12-04 用户：「像这些元数据不要了」）；
///   · 打开配置 = 这个插件各件小功能自己的参数（撤销改动 / 保存改动）。
///
/// 标识符一律 ASCII（这工具链 Dart 禁止中文标识符，只许中文出现在文案里）。
library;

import 'dart:async';

import 'package:flutter/material.dart';

import '../api.dart';
import '../main.dart' show Look;
import '../件.dart';

class PluginsPage extends StatefulWidget {
  const PluginsPage({super.key, required this.look});
  final Look look;

  @override
  State<PluginsPage> createState() => _PluginsPageState();
}

class _PluginsPageState extends State<PluginsPage> {
  Map<String, dynamic>? _ext; // /api/ext 回包（段/项/共/开着）
  List<Map<String, dynamic>> _files = []; // /api/plugins 文件表
  String _err = '';
  bool _loading = true;
  String _kw = '';
  int _sel = 0; // 宽屏 List-Detail 里选中的插件下标
  Timer? _timer;

  @override
  void initState() {
    super.initState();
    _pull();
    _timer = Timer.periodic(const Duration(seconds: 8), (_) => _pull());
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  Future<void> _pull() async {
    final e = await ConsoleApi.ext('');
    final p = await ConsoleApi.plugins();
    if (!mounted) return;
    if (e['ok'] != true) {
      setState(() {
        _loading = false;
        _err = '${e['message'] ?? '拉不到扩展表'}';
      });
      return;
    }
    final fs = ((p['插件'] as List?) ?? const [])
        .whereType<Map>()
        .map((x) => Map<String, dynamic>.from(x))
        .toList();
    setState(() {
      _loading = false;
      _err = '';
      _ext = e;
      _files = fs;
    });
  }

  List<Map<String, dynamic>> get _blks =>
      ((_ext?['段'] as List?) ?? const [])
          .whereType<Map>()
          .map((x) => Map<String, dynamic>.from(x))
          .toList();

  /// 这个插件层自己的 .py 文件（目录名 == 层名）
  List<Map<String, dynamic>> _filesOf(String layer) => _files
      .where((f) => ('${f['名'] ?? ''}').split('/').first == layer)
      .toList();

  bool _hit(Map<String, dynamic> blk) {
    final k = _kw.trim();
    if (k.isEmpty) return true;
    final s = '${blk['台'] ?? ''} ${blk['说明'] ?? ''}';
    return s.contains(k);
  }

  // ------------------------------------------------------------ 四钮
  Future<void> _toggle(String key, bool on) async {
    await ConsoleApi.post('/api/ext/toggle', {'键': key, '开': on});
    await _pull();
  }

  Future<void> _reload(Map<String, dynamic> f) async {
    final d = await ConsoleApi.reloadPlugin('${f['名'] ?? ''}');
    if (!mounted) return;
    _toast(d['message'] ?? (d['ok'] == true ? '已热重载' : '没重载成'));
  }

  Future<void> _delete(Map<String, dynamic> f) async {
    final yes = await showDialog<bool>(
      context: context,
      builder: (c) => AlertDialog(
        title: const Text('删掉这个插件？'),
        content: Text('「${f['名'] ?? ''}」会从磁盘删掉，删了不能恢复。'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(c, false), child: const Text('算了')),
          FilledButton(onPressed: () => Navigator.pop(c, true), child: const Text('删')),
        ],
      ),
    );
    if (yes != true) return;
    final d = await ConsoleApi.deletePlugin('${f['路径'] ?? ''}');
    if (!mounted) return;
    _toast(d['message'] ?? (d['ok'] == true ? '已删掉' : '没删成'));
    await _pull();
  }

  void _toast(Object msg) {
    if (!mounted) return;
    ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('$msg')));
  }

  // ------------------------------------------------------------ 查看信息
  Future<void> _info(Map<String, dynamic> blk) async {
    await showDialog<void>(
      context: context,
      builder: (c) => InfoDialog(blk: blk),
    );
  }

  Future<void> _cfg(Map<String, dynamic> blk) async {
    await showDialog<void>(
      context: context,
      builder: (c) => CfgDialog(blk: blk, toggle: _toggle),
    );
  }

  // ------------------------------------------------------------ 界面
  @override
  Widget build(BuildContext context) {
    final s = Theme.of(context).colorScheme;
    if (_loading) return const Center(child: CircularProgressIndicator());
    if (_err.isNotEmpty) return Center(child: Text(_err));
    final blks = _blks.where(_hit).toList();
    if (blks.isEmpty) {
      return Center(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(Icons.extension_off_outlined, size: 48, color: s.outline),
            const SizedBox(height: 12),
            Text(_kw.trim().isEmpty ? '还没有插件' : '没搜到「$_kw」',
                style: TextStyle(fontSize: 15, color: s.onSurfaceVariant)),
          ],
        ),
      );
    }
    // 宽屏 List-Detail 主从分栏（MD3 Expanded 档 840）：左主列表右详情，
    // 窄屏维持卡片流 + 弹层。断点别超过正文的 960 约束 —— 以前钉 1000，
    // 正文被 960 封顶永远到不了，分栏成了死代码（两个控制台形态对不上的原因之一）。
    return LayoutBuilder(builder: (context, c) {
      if (c.maxWidth >= 840) {
        if (_sel >= blks.length) _sel = 0;
        return Row(
          // start：Row 默认 center，右栏 _detail 是 SingleChildScrollView
          // 只占内容高度，会被垂直居中，详情卡跟左栏列表错开一大截。
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            SizedBox(width: 280, child: _master(blks, s)),
            const SizedBox(width: 16),
            Expanded(child: _detail(blks[_sel], s)),
          ],
        );
      }
      return _flow(blks, s);
    });
  }

  /// 窄屏：卡片流（一插件一大卡）
  ///
  /// 一行几列跟着宽度走，列列等宽、行内等高 —— 以前卡宽钉死 340 + Wrap
  /// 贴内容排，窗口一宽右边留一截空、卡有高有矮（用户说的「大小不一致」）。
  Widget _flow(List<Map<String, dynamic>> blks, ColorScheme s) {
    return LayoutBuilder(builder: (context, c) {
      // 卡片流只在窄于 840 时才走：720 以上两列、更窄单列
      final cols = c.maxWidth >= 720 ? 2 : 1;
      return ListView(
        padding: const EdgeInsets.all(12),
        children: [
          Row(children: [
            Expanded(child: Text('她靠这些本事活着', style: TextStyle(fontSize: 18, color: s.onSurface))),
            SizedBox(
              width: 180,
              child: TextField(
                decoration: const InputDecoration(
                    isDense: true, hintText: '搜插件', prefixIcon: Icon(Icons.search, size: 18)),
                onChanged: (v) => setState(() => _kw = v),
              ),
            ),
          ]),
          const SizedBox(height: 8),
          for (var i = 0; i < blks.length; i += cols)
            Padding(
              padding: const EdgeInsets.only(bottom: 8),
              child: IntrinsicHeight(
                child: Row(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    for (var j = 0; j < cols; j++) ...[
                      if (j > 0) const SizedBox(width: 8),
                      Expanded(
                        child: i + j < blks.length
                            ? _card(blks[i + j], s, width: double.infinity)
                            : const SizedBox.shrink(),
                      ),
                    ],
                  ],
                ),
              ),
            ),
        ],
      );
    });
  }

  /// 宽屏左栏：主列表（一行一插件，选中态 + InkWell 自带悬停/Tab 焦点）
  Widget _master(List<Map<String, dynamic>> blks, ColorScheme s) {
    return ListView.builder(
      padding: const EdgeInsets.symmetric(vertical: 12),
      itemCount: blks.length,
      itemBuilder: (context, i) {
        final blk = blks[i];
        final items = ((blk['项'] as List?) ?? const []).whereType<Map>().toList();
        // 开关的真字段是「开」(bool)。「开关」是一串 enable 的配置路径，拿它比 true 永远假
        // —— 之前列表全是 0/N 就是这个原因。
        final onN = items.where((x) => x['只设置'] != true && x['开'] == true).length;
        final swN = items.where((x) => x['只设置'] != true).length;
        final sel = i == _sel;
        return InkWell(
          borderRadius: BorderRadius.circular(16),
          onTap: () => setState(() => _sel = i),
          child: Container(
            padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
            decoration: BoxDecoration(
              color: sel ? s.secondaryContainer : null,
              borderRadius: BorderRadius.circular(16),
            ),
            child: Row(children: [
              Expanded(
                child: Text('${blk['台'] ?? ''}',
                    style: TextStyle(
                        fontSize: 13,
                        fontWeight: sel ? FontWeight.w600 : FontWeight.w400,
                        color: sel ? s.onSecondaryContainer : s.onSurface)),
              ),
              Text(swN == 0 ? '${items.length} 项设置' : '$onN/$swN 开着',
                  style: TextStyle(
                      fontSize: 11,
                      color: sel ? s.onSecondaryContainer : s.outline)),
            ]),
          ),
        );
      },
    );
  }

  /// 宽屏右栏：选中插件的详情（同一张大卡，撑满右栏）
  Widget _detail(Map<String, dynamic> blk, ColorScheme s) {
    return SingleChildScrollView(
      padding: const EdgeInsets.symmetric(vertical: 12),
      child: _card(blk, s, width: double.infinity),
    );
  }

  /// 一个插件（层）一张大卡：名字/总闸/一句话/名单/文件清单/四颗钮
  Widget _card(Map<String, dynamic> blk, ColorScheme s, {double width = 340}) {
    final items = ((blk['项'] as List?) ?? const []).whereType<Map>().toList();
    final onN = items.where((x) => x['只设置'] != true && x['开'] == true).length;
    final swN = items.where((x) => x['只设置'] != true).length;
    final files = _filesOf('${blk['层'] ?? blk['台'] ?? ''}');
    return SizedBox(
      width: width,
      child: Card(
        child: Padding(
          padding: const EdgeInsets.all(12),
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Row(children: [
              Expanded(
                  child: Text('${blk['台'] ?? ''}',
                      style: TextStyle(fontSize: 15, fontWeight: FontWeight.w600))),
              Text(swN == 0 ? '${items.length} 项设置' : '$onN/$swN 开着',
                  style: TextStyle(fontSize: 11, color: s.outline)),
            ]),
            if ('${blk['说明'] ?? ''}'.isNotEmpty)
              Padding(
                padding: const EdgeInsets.only(top: 4),
                child: Text('${blk['说明']}',
                    style: TextStyle(fontSize: 11, color: s.onSurfaceVariant)),
              ),
            if (items.isNotEmpty)
              Padding(
                padding: const EdgeInsets.only(top: 6),
                child: Wrap(
                    spacing: 6,
                    runSpacing: 4,
                    children: [for (final x in items.take(8)) _chip('${x['名'] ?? x['键'] ?? ''}', s)]),
              ),
            if (files.isNotEmpty)
              Padding(
                padding: const EdgeInsets.only(top: 8),
                child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      for (final f in files)
                        Text('${f['名'] ?? ''} · ${fmtSize(f['大小'])}',
                            style: TextStyle(fontSize: 11, color: s.outline)),
                    ]),
              ),
            const SizedBox(height: 8),
            // 卡底一行四钮：热重载 / 删除 / 查看信息 / 打开配置（底边对齐）
            Row(children: [
              Expanded(child: _btn('热重载', () => files.isEmpty ? null : _reload(files.first), s)),
              Expanded(child: _btn('删除', () => files.isEmpty ? null : _delete(files.first), s)),
              Expanded(child: _btn('查看信息', () => _info(blk), s)),
              Expanded(child: _btn('打开配置', () => _cfg(blk), s)),
            ]),
          ]),
        ),
      ),
    );
  }

  Widget _chip(String t, ColorScheme s) => Container(
      padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
      decoration: BoxDecoration(
          borderRadius: BorderRadius.circular(6), color: s.surfaceContainerHighest),
      child: Text(t, style: TextStyle(fontSize: 11, color: s.onSurfaceVariant)));

  Widget _btn(String t, VoidCallback? onTap, ColorScheme s) => Padding(
      padding: const EdgeInsets.symmetric(horizontal: 2),
      child: OutlinedButton(
          style: OutlinedButton.styleFrom(
              padding: const EdgeInsets.symmetric(vertical: 6),
              textStyle: const TextStyle(fontSize: 11)),
          onPressed: onTap,
          child: Text(t)));

}

/// 查看信息弹层：只看不改。只放「她现在什么样」——
/// 开关状态 + 记忆/情绪的实时状态；元数据不念。
class InfoDialog extends StatefulWidget {
  const InfoDialog({super.key, required this.blk});
  final Map<String, dynamic> blk;

  @override
  State<InfoDialog> createState() => _InfoDialogState();
}

class _InfoDialogState extends State<InfoDialog> {
  Map<String, dynamic>? _memo;
  Map<String, dynamic>? _mood;

  /// 这张卡是哪个插件：它自己的数只摆进它自己的信息里。
  /// 以前不管点哪个插件都把记忆数和心情一起端上来 —— 情绪引擎的「她什么
  /// 滋味」跑到记忆学习的信息里，看着就是串台。
  String get _group => '${widget.blk['台'] ?? ''}';
  bool get _isMemory => _group == '记忆学习';
  bool get _isMood => _group == '情绪引擎';

  @override
  void initState() {
    super.initState();
    if (_isMemory) _pullMemo();
    if (_isMood) _pullMood();
  }

  Future<void> _pullMemo() async {
    final d = await ConsoleApi.memory('');
    if (mounted && d['ok'] == true) setState(() => _memo = d);
  }

  Future<void> _pullMood() async {
    final d = await ConsoleApi.mood('');
    if (mounted && d['ok'] == true) setState(() => _mood = d);
  }

  @override
  Widget build(BuildContext context) {
    final s = Theme.of(context).colorScheme;
    final items = ((widget.blk['项'] as List?) ?? const []).whereType<Map>().toList();
    // 记忆/心情的数嵌在「计数」「心情」两段里 —— 以前拿了顶层键，
    // 弹窗里「记忆卡 · 日记 篇」全拼成空的（用户说「插件的信息」就是这）。
    final counts = ((_memo?['计数'] as Map?) ?? const {}).cast<String, dynamic>();
    final mood = ((_mood?['心情'] as Map?) ?? const {}).cast<String, dynamic>();
    final feels = ((mood['感觉'] as List?) ?? const []).whereType<Map>().toList();
    final name = '${mood['心情'] ?? '平常'}';
    return AlertDialog(
      title: Text('${widget.blk['台'] ?? ''} · 插件信息'),
      content: SizedBox(
        width: 420,
        child: SingleChildScrollView(
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            if (items.isNotEmpty) ...[
              const Text('这几件小功能', style: TextStyle(fontSize: 13, fontWeight: FontWeight.w600)),
              const SizedBox(height: 4),
              Wrap(spacing: 6, runSpacing: 4, children: [
                for (final x in items)
                  StateChip(
                      '${x['名'] ?? x['键'] ?? ''}',
                      x['只设置'] == true ? '只设置' : (x['开'] == true ? '启用' : '停用'),
                      x['只设置'] == true
                          ? null
                          : (x['开'] == true ? Icons.check : Icons.close)),
              ]),
              const SizedBox(height: 12),
            ],
            if (_isMemory && _memo != null) ...[
              const Text('她攒下什么', style: TextStyle(fontSize: 13, fontWeight: FontWeight.w600)),
              const SizedBox(height: 4),
              // 跟人格设定页「记忆」卡同一套格网（indent: 0 —— 弹层贴边不缩进）
              KvGrid(indent: 0, pairs: [
                ['记忆条数', '${counts['记忆条数'] ?? 0}'],
                ['记过几人', '${counts['记过几个人'] ?? 0}'],
                ['卡片大小', fmtSize(counts['记忆卡大小'])],
                ['日记篇数', '${counts['日记篇数'] ?? 0}'],
                ['日记原稿', '${counts['日记原稿'] ?? 0}'],
                ['账本条数', '${counts['账本条数'] ?? 0}'],
                ['经验条数', '${counts['经验条数'] ?? 0}'],
                ['最后维护', '${counts['最后维护'] ?? '—'}'],
              ]),
              const SizedBox(height: 12),
            ],
            if (_isMood && _mood != null) ...[
              const Text('她什么滋味', style: TextStyle(fontSize: 13, fontWeight: FontWeight.w600)),
              const SizedBox(height: 6),
              Wrap(spacing: 8, runSpacing: 6, crossAxisAlignment: WrapCrossAlignment.center, children: [
                StatusPill(name, level: switch (name) {
                  '平常' => 'on',
                  '生气' => 'err',
                  '被冷落' => 'warn',
                  _ => '',
                }),
                if ('${mood['原因'] ?? ''}'.isNotEmpty)
                  Text('${mood['原因']}',
                      style: TextStyle(fontSize: 13, color: s.onSurfaceVariant)),
              ]),
              const SizedBox(height: 10),
              if (feels.isEmpty)
                Text('这会儿没什么起伏',
                    style: TextStyle(fontSize: 11, color: s.onSurfaceVariant))
              else
                // 「名 + 条 + 数」一行一个感觉，跟人格设定页「心情」卡同款
                for (final x in feels)
                  Padding(
                    padding: const EdgeInsets.only(bottom: 8),
                    child: Row(
                      children: [
                        SizedBox(
                          width: 64,
                          child: Text('${x['名'] ?? ''}',
                              style: TextStyle(fontSize: 13, color: s.onSurfaceVariant)),
                        ),
                        Expanded(
                          child: LinearProgressIndicator(
                            value: (double.tryParse('${x['值'] ?? 0}') ?? 0).clamp(0, 100) / 100,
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
          ]),
        ),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.pop(context), child: const Text('完成')),
      ],
    );
  }

}

/// 一件本事的配置弹层：只列这一层小功能自己的开关/参数。
class CfgDialog extends StatefulWidget {
  const CfgDialog({super.key, required this.blk, required this.toggle});
  final Map<String, dynamic> blk;
  final void Function(String key, bool on) toggle;

  @override
  State<CfgDialog> createState() => _CfgDialogState();
}

class _CfgDialogState extends State<CfgDialog> {
  @override
  Widget build(BuildContext context) {
    final items = ((widget.blk['项'] as List?) ?? const []).whereType<Map>().toList();
    return AlertDialog(
      title: Text('${widget.blk['台'] ?? ''} · 打开配置'),
      content: SizedBox(
        width: 420,
        child: ListView(
          shrinkWrap: true,
          children: [
            for (final x in items)
              if (x['只设置'] != true)
                SwitchListTile(
                  dense: true,
                  contentPadding: EdgeInsets.zero,
                  title: Text('${x['名'] ?? x['键'] ?? ''}', style: const TextStyle(fontSize: 13)),
                  subtitle: ('${x['句'] ?? ''}'.isEmpty)
                      ? null
                      : Text('${x['句']}', style: const TextStyle(fontSize: 11)),
                  value: x['开'] == true,
                  onChanged: (v) {
                    widget.toggle('${x['键'] ?? ''}', v);
                    setState(() => x['开'] = v);
                  },
                ),
          ],
        ),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.pop(context), child: const Text('完成')),
      ],
    );
  }
}

/// 一件小功能的状态片：名字 + 启用 / 停用 / 只设置。
///
/// 用「开」(bool) 判断，不是「开关」（那是一串 enable 的配置路径）。
/// 只设置的那几件没有 enable，只摆文字不给勾叉 —— 老面板同一条规矩。
class StateChip extends StatelessWidget {
  const StateChip(this.label, this.state, this.icon, {super.key});

  final String label;
  final String state;
  final IconData? icon;

  @override
  Widget build(BuildContext context) {
    final s = Theme.of(context).colorScheme;
    final on = state == '启用';
    final onlySetting = state == '只设置';
    final Color? bg = onlySetting
        ? s.surfaceContainerHighest
        : (on ? s.secondaryContainer : null);
    final Color fg = onlySetting
        ? s.onSurfaceVariant
        : (on ? s.onSecondaryContainer : s.outline);
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 5),
      decoration: BoxDecoration(
        color: bg,
        borderRadius: BorderRadius.circular(999),
        border: bg == null ? Border.all(color: s.outlineVariant) : null,
      ),
      child: Row(mainAxisSize: MainAxisSize.min, children: [
        if (icon != null) ...[
          Icon(icon, size: 13, color: fg),
          const SizedBox(width: 4),
        ],
        Text('$label · $state',
            style: TextStyle(fontSize: 11, height: 1.4, color: fg)),
      ]),
    );
  }
}

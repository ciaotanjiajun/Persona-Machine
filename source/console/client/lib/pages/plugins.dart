/// 插件扩展页 | 一插件一张大卡，卡底四钮一行。
///
/// 照旧版控制台（index.html）的最终形态恢复（主题重写时被散掉过）：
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
import '../widgets.dart';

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
  List<String> _personas = [];
  String _persona = '';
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
    // 两个接口互不依赖，并行拉取减少等待
    final (e, p) = await (ConsoleApi.ext(_persona), ConsoleApi.plugins()).wait;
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
      final names =
          ((e['人格们'] as List?) ?? const []).map((x) => x.toString()).toList();
      if (names.isNotEmpty) _personas = names;
      if (_persona.isEmpty) _persona = '${e['看的'] ?? ''}';
    });
  }

  void _switchPersona(String p) {
    if (p == _persona) return;
    setState(() {
      _persona = p;
      _loading = true;
    });
    _pull();
  }

  List<Map<String, dynamic>> get _blks =>
      ((_ext?['段'] as List?) ?? const [])
          .whereType<Map>()
          .map((x) => Map<String, dynamic>.from(x))
          .toList();

  /// 这个插件层自己的 .py 文件。
  /// 目录英文化后，后端 /api/plugins 会按 plugin.json 的「名」补上「层」，
  /// 所以先认「层」；没带才退回目录名匹配。
  List<Map<String, dynamic>> _filesOf(String layer) => _files
      .where((f) =>
          '${f['层'] ?? ''}' == layer ||
          ('${f['名'] ?? ''}').split('/').first == layer)
      .toList();

  /// 搜插件：名字/说明之外，也搜它名下的小功能和参数中文名，
  /// 免得记得「主动找你意愿」这类词却搜不到在哪个插件里（2026-12-30）。
  bool _hit(Map<String, dynamic> blk) {
    final k = _kw.trim().toLowerCase();
    if (k.isEmpty) return true;
    if ('${blk['台'] ?? ''} ${blk['说明'] ?? ''}'
        .toLowerCase()
        .contains(k)) {
      return true;
    }
    for (final raw in ((blk['项'] as List?) ?? const [])) {
      final x = (raw as Map).cast<String, dynamic>();
      if ('${x['名'] ?? ''} ${x['影响'] ?? ''}'.toLowerCase().contains(k)) {
        return true;
      }
      for (final rf in ((x['设置'] as List?) ?? const [])) {
        final f = (rf as Map).cast<String, dynamic>();
        if ('${f['名'] ?? ''} ${f['路径'] ?? ''}'
            .toLowerCase()
            .contains(k)) {
          return true;
        }
      }
    }
    return false;
  }

  // ------------------------------------------------------------ 四钮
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
        content: Text('整个插件目录会从磁盘删掉 · 这个插件的所有文件，删了不能恢复；其它插件不受影响。'),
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
    // 这个插件名下、清单没挂走的参数（行为模式这类），别在弹层里弄丢
    final layer = '${blk['台'] ?? ''}';
    final extras = [
      for (final raw in ((_ext?['其它'] as List?) ?? const []))
        (raw as Map).cast<String, dynamic>(),
    ].where((f) => ('${f['路径'] ?? ''}').startsWith('$layer.')).toList();
    await showDialog<void>(
      context: context,
      builder: (c) => CfgDialog(
        blk: blk,
        extras: extras,
        persona: '${_ext?['看的'] ?? ''}',
        groupNames: ((_ext?['组名'] ?? const {}) as Map).cast<String, dynamic>(),
        onSaved: _pull,
      ),
    );
  }

  // ------------------------------------------------------------ 界面
  @override
  Widget build(BuildContext context) {
    final s = Theme.of(context).colorScheme;
    if (_loading) return const Center(child: CircularProgressIndicator());
    if (_err.isNotEmpty) return Center(child: Text(_err));
    final blks = _blks.where(_hit).toList();
    // 页头宽窄两档共用（标题 + 搜插件）：宽屏以前整页没标题，跟别的页标题位置
    // 对不上（用户说的「有的模块标题位置不一样」）。搜索框跟着页头走，搜空了
    // 也还在，能随时清掉关键词。
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 16, 16, 0),
          child: PageHeader(title: '她靠这些本事活着', actions: [
            SizedBox(
              width: 180,
              child: TextField(
                decoration: const InputDecoration(
                    isDense: true, hintText: '搜插件', prefixIcon: Icon(Icons.search, size: 18)),
                onChanged: (v) => setState(() => _kw = v),
              ),
            ),
          ]),
        ),
        const SizedBox(height: 8),
        Padding(
          padding: const EdgeInsets.symmetric(horizontal: 16),
          child: PersonaBar(names: _personas, selected: _persona, onTap: _switchPersona),
        ),
        const SizedBox(height: 6),
        Expanded(
          child: blks.isEmpty
              ? EmptyState(
                  _kw.trim().isEmpty ? '还没有插件' : '没搜到「$_kw」',
                  icon: Icons.extension_outlined,
                )
              // 宽屏 List-Detail 主从分栏（MD3 Expanded 档 840）：左主列表右详情，
              // 窄屏维持卡片流 + 弹层。正文已铺满侧栏右侧，840 断点可正常触发。
              : LayoutBuilder(builder: (context, c) {
                  if (c.maxWidth >= 840) {
                    if (_sel >= blks.length) _sel = 0;
                    return Padding(
                      padding: const EdgeInsets.fromLTRB(16, 0, 16, 16),
                      child: Row(
                        // start：Row 默认 center，右栏 _detail 是 SingleChildScrollView
                        // 只占内容高度，会被垂直居中，详情卡跟左栏列表错开一大截。
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          SizedBox(width: 280, child: _master(blks, s)),
                          const SizedBox(width: 16),
                          Expanded(child: _detail(blks[_sel], s)),
                        ],
                      ),
                    );
                  }
                  return _flow(blks, s);
                }),
        ),
      ],
    );
  }

  /// 窄屏：卡片流（一插件一大卡）。页头（标题 + 搜插件）在 build() 里，宽窄共用。
  ///
  /// 一行几列跟着宽度走，列列等宽、行内等高 —— 以前卡宽钉死 340 + Wrap
  /// 贴内容排，窗口一宽右边留一截空、卡有高有矮（用户说的「大小不一致」）。
  Widget _flow(List<Map<String, dynamic>> blks, ColorScheme s) {
    return LayoutBuilder(builder: (context, c) {
      // 卡片流只在窄于 840 时才走：720 以上两列、更窄单列
      final cols = c.maxWidth >= 720 ? 2 : 1;
      return ListView(
        padding: const EdgeInsets.fromLTRB(16, 0, 16, 16),
        children: [
          for (var i = 0; i < blks.length; i += cols)
            Padding(
              padding: const EdgeInsets.only(bottom: 12),
              child: IntrinsicHeight(
                child: Row(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    for (var j = 0; j < cols; j++) ...[
                      if (j > 0) const SizedBox(width: 12),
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
      padding: const EdgeInsets.only(bottom: 12),
      itemCount: blks.length,
      itemBuilder: (context, i) {
        final blk = blks[i];
        final items = ((blk['项'] as List?) ?? const []).whereType<Map>().toList();
        // 开关的真字段是「开」(bool)。「开关」是一串 enable 的配置路径，拿它比 true 永远假
        // —— 之前列表全是 0/N 就是这个原因。
        final onN = items.where((x) => x['只设置'] != true && x['开'] == true).length;
        final swN = items.where((x) => x['只设置'] != true).length;
        final sel = i == _sel;
        return ListTile(
          selected: sel,
          selectedTileColor: s.secondaryContainer,
          shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(16)),
          contentPadding: const EdgeInsets.symmetric(horizontal: 16, vertical: 4),
          visualDensity: VisualDensity.compact,
          onTap: () => setState(() => _sel = i),
          title: Text('${blk['台'] ?? ''}',
              style: TextStyle(
                  fontSize: 13,
                  fontWeight: sel ? FontWeight.w600 : FontWeight.w400,
                  color: sel ? s.onSecondaryContainer : s.onSurface)),
          trailing: Text(swN == 0 ? '${items.length} 项设置' : '$onN/$swN 开着',
              style: TextStyle(
                  fontSize: 11,
                  color: sel ? s.onSecondaryContainer : s.outline)),
        );
      },
    );
  }

  /// 宽屏右栏：选中插件的详情（同一张大卡，撑满右栏）
  Widget _detail(Map<String, dynamic> blk, ColorScheme s) {
    return SingleChildScrollView(
      padding: const EdgeInsets.only(bottom: 12),
      child: _card(blk, s, width: double.infinity),
    );
  }

  /// 一个插件（层）一张大卡：名字/总闸/一句话/名单/文件清单/四颗钮。
  /// 统一走 CardBox —— 模块标题跟别的页卡片标题一个位置（以前自带 Card +
  /// 12 内距 + 15/w600 标题，跟 CardBox 的 20/16 内距 + 15/w500 对不上）。
  Widget _card(Map<String, dynamic> blk, ColorScheme s, {double width = 340}) {
    final items = ((blk['项'] as List?) ?? const []).whereType<Map>().toList();
    final onN = items.where((x) => x['只设置'] != true && x['开'] == true).length;
    final swN = items.where((x) => x['只设置'] != true).length;
    final files = _filesOf('${blk['层'] ?? blk['台'] ?? ''}');
    return SizedBox(
      width: width,
      child: CardBox(
        title: '${blk['台'] ?? ''}',
        icon: _layerIcon('${blk['层'] ?? blk['台'] ?? ''}'),
        actions: [
          Text(swN == 0 ? '${items.length} 项设置' : '$onN/$swN 开着',
              style: TextStyle(fontSize: 11, color: s.outline)),
        ],
        // 卡底一行四钮：热重载 / 删除 / 查看信息 / 打开配置（底边对齐）
        foot: Row(children: [
          Expanded(child: _btn('热重载', () => files.isEmpty ? null : _reload(files.first), s)),
          Expanded(child: _btn('删除', () => files.isEmpty ? null : _delete(files.first), s)),
          Expanded(child: _btn('查看信息', () => _info(blk), s)),
          Expanded(child: _btn('打开配置', () => _cfg(blk), s)),
        ]),
        children: [
          if ('${blk['说明'] ?? ''}'.isNotEmpty)
            Text('${blk['说明']}',
                style: TextStyle(fontSize: 13, color: s.onSurfaceVariant)),
          if (_keyParams(blk).isNotEmpty)
            Padding(
              padding: const EdgeInsets.only(top: 6),
              child: Wrap(
                  spacing: 6,
                  runSpacing: 6,
                  children: [for (final t in _keyParams(blk)) _keyChip(t, s)]),
            ),
          if (items.isNotEmpty)
            Padding(
              padding: const EdgeInsets.only(top: 4),
              child: Wrap(
                  spacing: 6,
                  runSpacing: 6,
                  children: [for (final x in items) _chip('${x['名'] ?? x['键'] ?? ''}', s)]),
            ),
          // 插件源码文件清单是给开发看的，收进折叠，别把每张卡撑长
          if (files.isNotEmpty)
            Padding(
              padding: const EdgeInsets.only(top: 4),
              child: ExpansionTile(
                shape: RoundedRectangleBorder(
                    borderRadius: BorderRadius.circular(12)),
                tilePadding: EdgeInsets.zero,
                childrenPadding: EdgeInsets.zero,
                title: Text('插件文件 · ${files.length} 个',
                    style: TextStyle(fontSize: 11, color: s.outline)),
                children: [
                  for (final f in files)
                    Padding(
                      padding: const EdgeInsets.only(top: 2),
                      child: Text('${f['名'] ?? ''} · ${fmtSize(f['大小'])}',
                          style: TextStyle(fontSize: 11, color: s.outline)),
                    ),
                ],
              ),
            ),
        ]
      ),
    );
  }

  /// 卡片上露出跟「主动搭话/意愿/概率」相关的关键参数现值，
  /// 不用点开「打开配置」再翻一层才看见（2026-12-30 用户找不到搭话概率）。
  List<String> _keyParams(Map<String, dynamic> blk) {
    final out = <String>[];
    for (final raw in ((blk['项'] as List?) ?? const [])) {
      final x = (raw as Map).cast<String, dynamic>();
      for (final rf in ((x['设置'] as List?) ?? const [])) {
        final f = (rf as Map).cast<String, dynamic>();
        final n = '${f['名'] ?? ''}';
        if (!(n.contains('意愿') || n.contains('概率') || n.contains('搭话'))) {
          continue;
        }
        final v = '${f['值'] ?? ''}';
        if (v.isEmpty || v.length > 20) continue;
        final t = '$n $v';
        if (!out.contains(t)) out.add(t);
      }
    }
    return out.take(3).toList();
  }

  /// 每层插件一枚圆形底板图标，跟其它页的 CardBox 同一个视觉语言。
  IconData _layerIcon(String layer) => switch (layer) {
        '记忆学习' => Icons.psychology_outlined,
        '网络梗库' => Icons.auto_awesome_outlined,
        '动作路线' => Icons.route_outlined,
        '生活现场' => Icons.auto_awesome_mosaic_outlined,
        '情绪引擎' => Icons.mood_outlined,
        '定时维护' => Icons.schedule_outlined,
        '好友关系' => Icons.people_outlined,
        '命令面板' => Icons.terminal_outlined,
        _ => Icons.extension_outlined,
      };

  Widget _keyChip(String t, ColorScheme s) => Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
      decoration: BoxDecoration(
          borderRadius: BorderRadius.circular(8),
          color: s.primaryContainer),
      child: Text(t,
          style: TextStyle(fontSize: 11, color: s.onPrimaryContainer)));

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
  Map<String, dynamic>? _persona;
  Map<String, dynamic>? _uiSchema;

  /// 这张卡是哪个插件：它自己的数只摆进它自己的信息里。
  /// 以前不管点哪个插件都把记忆数和心情一起端上来 —— 情绪引擎的「她什么
  /// 滋味」跑到记忆学习的信息里，看着就是串台。
  String get _group => '${widget.blk['台'] ?? ''}';
  bool get _isMemory => _group == '记忆学习';
  bool get _isMood => _group == '情绪引擎';

  @override
  void initState() {
    super.initState();
    _pullPersona();
    _pullUISchema();
    if (_isMemory) _pullMemo();
    if (_isMood) _pullMood();
  }

  Future<void> _pullPersona() async {
    final d = await ConsoleApi.persona('');
    if (mounted && d['ok'] == true) setState(() => _persona = d);
  }

  Future<void> _pullUISchema() async {
    final d = await ConsoleApi.pluginUI(_group);
    if (mounted && d['ok'] == true) setState(() => _uiSchema = d['ui_schema']);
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
    final personaName = '${_persona?['名字'] ?? ''}';
    final personaLook = '${_persona?['外貌'] ?? ''}';
    return AlertDialog(
      title: Text('${widget.blk['台'] ?? ''} · 插件信息'),
      content: SizedBox(
        width: 420,
        child: SingleChildScrollView(
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            if (personaName.isNotEmpty || personaLook.isNotEmpty) ...[
              const Text('人格信息', style: TextStyle(fontSize: 13, fontWeight: FontWeight.w600)),
              const SizedBox(height: 4),
              KvGrid(indent: 0, pairs: [
                if (personaName.isNotEmpty) ['名字', personaName],
                if (personaLook.isNotEmpty) ['外貌', personaLook],
              ]),
              const SizedBox(height: 12),
            ],
            // 「这几件小功能」不再在框架里写死一份：每个插件自己的 ui_schema 有
            // 「数据源: 项」的 chips 段（记忆学习 / 情绪引擎 标题就叫「这几件小功能」，
            // 生活现场叫「日程与提醒」）。写死一份再叠上 ui_schema 那一份 = 画两遍。
            // 根据 UI Schema 渲染插件自己的 UI
            if (_uiSchema != null) ..._renderUISchema(_uiSchema!, s),
          ]),
        ),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.pop(context), child: const Text('完成')),
      ],
    );
  }

  /// 根据 UI Schema 渲染插件自己的 UI
  List<Widget> _renderUISchema(Map<String, dynamic> schema, ColorScheme s) {
    final sections = ((schema['段'] as List?) ?? const []).whereType<Map>().toList();
    final widgets = <Widget>[];
    for (final section in sections) {
      final title = '${section['标题'] ?? ''}';
      final type = '${section['类型'] ?? ''}';
      final dataSource = '${section['数据源'] ?? ''}';
      final fields = ((section['字段'] as Map?) ?? const {}).cast<String, dynamic>();
      // 根据数据源获取数据
      final sourceData = _getData(dataSource);
      if (sourceData == null) continue;
      // 根据类型渲染
      if (title.isNotEmpty) {
        widgets.add(Text(title, style: const TextStyle(fontSize: 13, fontWeight: FontWeight.w600)));
        widgets.add(const SizedBox(height: 4));
      }
      switch (type) {
        case 'chips':
          final items = (sourceData is List) ? sourceData.whereType<Map>().toList() : <Map>[];
          widgets.add(Wrap(spacing: 6, runSpacing: 4, children: [
            for (final x in items)
              StateChip(
                  '${x[fields['名']] ?? x['键'] ?? ''}',
                  x['只设置'] == true ? '只设置' : (x[fields['状态']] == true ? '启用' : '停用'),
                  x['只设置'] == true
                      ? null
                      : (x[fields['状态']] == true ? Icons.check : Icons.close)),
          ]));
          break;
        case 'kv':
          final data = (sourceData is Map) ? sourceData.cast<String, dynamic>() : <String, dynamic>{};
          final pairs = <List<String>>[];
          for (final entry in fields.entries) {
            pairs.add([entry.key, '${data[entry.value] ?? '—'}']);
          }
          widgets.add(KvGrid(indent: 0, pairs: pairs));
          break;
        case 'progress':
          final items = (sourceData is List) ? sourceData.whereType<Map>().toList() : <Map>[];
          for (final x in items) {
            widgets.add(Padding(
              padding: const EdgeInsets.only(bottom: 8),
              child: Row(
                children: [
                  SizedBox(
                    width: 64,
                    child: Text('${x[fields['名']] ?? ''}',
                        style: TextStyle(fontSize: 13, color: s.onSurfaceVariant)),
                  ),
                  Expanded(
                    child: LinearProgressIndicator(
                      value: (double.tryParse('${x[fields['值']] ?? 0}') ?? 0).clamp(0, 100) / 100,
                      minHeight: 6,
                      borderRadius: BorderRadius.circular(999),
                    ),
                  ),
                  SizedBox(
                    width: 52,
                    child: Text('${x[fields['值']] ?? 0}',
                        textAlign: TextAlign.right,
                        style: const TextStyle(
                            fontSize: 13,
                            fontFeatures: [FontFeature.tabularFigures()])),
                  ),
                ],
              ),
            ));
          }
          break;
        case 'text':
          final text = '${sourceData[fields['文本']] ?? ''}';
          if (text.isNotEmpty) {
            widgets.add(Text(text, style: TextStyle(fontSize: 13, color: s.onSurfaceVariant)));
          }
          break;
        case 'pill':
          final text = '${sourceData[fields['文本']] ?? ''}';
          widgets.add(StatusPill(text, level: switch (text) {
            '平常' => 'on',
            '生气' => 'err',
            '被冷落' => 'warn',
            _ => '',
          }));
          break;
      }
      widgets.add(const SizedBox(height: 12));
    }
    return widgets;
  }

  /// 根据数据源获取数据
  dynamic _getData(String dataSource) {
    switch (dataSource) {
      case '项':
        return (widget.blk['项'] as List?) ?? const [];
      case '计数':
        return (_memo?['计数'] as Map?) ?? const {};
      case '心情':
        return (_mood?['心情'] as Map?) ?? const {};
      case '心情.感觉':
        final mood = (_mood?['心情'] as Map?) ?? const {};
        return (mood['感觉'] as List?) ?? const [];
      default:
        return null;
    }
  }

}

/// 一件本事的配置弹层：这一层小功能的开关 + 自己的参数（撤销改动 / 保存改动）。
///
/// 每项（含「只设置」那几项 —— 记忆/现代词这些没有开关、只有参数的）把自己的
/// 「设置」摊成可改的格子：开关 / 下拉 / 数字 / 文本。开关改动走 POST /api/ext
/// （拨 enable），参数改动按来源文件分组走 POST /api/params —— 逐行只改该改的键，
/// 注释和顺序一个字节不动。
class CfgDialog extends StatefulWidget {
  const CfgDialog({
    super.key,
    required this.blk,
    this.extras = const [],
    this.groupNames = const {},
    required this.persona,
    required this.onSaved,
  });

  final Map<String, dynamic> blk;

  /// 这个插件名下、清单没挂走的参数（行为模式这类）
  final List<Map<String, dynamic>> extras;

  /// 顶层路径的中文分组名，给「其它设置」分组折叠用
  final Map<String, dynamic> groupNames;
  final String persona;
  final Future<void> Function() onSaved;

  @override
  State<CfgDialog> createState() => _CfgDialogState();
}

class _CfgDialogState extends State<CfgDialog> {
  /// 功能开关草稿：项的键 → 开关（「只设置」的项没有开关，不进这张表）
  final _sw = <String, bool>{};
  final _sw0 = <String, bool>{};

  /// 参数草稿：文件|路径 → 文本控制器 / 开关 / 下拉值；_init 记原值
  final _ctrls = <String, TextEditingController>{};
  final _swF = <String, bool>{};
  final _dd = <String, String>{};
  final _init = <String, String>{};
  final _fld = <String, Map<String, dynamic>>{};
  bool _busy = false;
  bool _dirty = false;

  @override
  void initState() {
    super.initState();
    for (final raw in ((widget.blk['项'] as List?) ?? const [])) {
      final x = (raw as Map).cast<String, dynamic>();
      if (x['只设置'] != true) {
        _sw['${x['键']}'] = x['开'] == true;
        _sw0['${x['键']}'] = x['开'] == true;
      }
      _loadFields((x['设置'] as List?) ?? const []);
    }
    _loadFields(widget.extras);
  }

  /// 把一批字段装进表单（重复的路径只装一次）
  void _loadFields(List fields) {
    for (final raw in fields) {
      final f = (raw as Map).cast<String, dynamic>();
      final key = '${f['文件'] ?? ''}|${f['路径'] ?? ''}';
      if (_fld.containsKey(key)) continue;
      _fld[key] = f;
      final old = '${f['值'] ?? ''}';
      _init[key] = old;
      if (f['只读'] == true) continue;
      if ('${f['类型'] ?? ''}' == '开关') {
        _swF[key] = _asBool(old);
      } else if (_options(f).isNotEmpty) {
        _dd[key] = old;
      } else {
        _ctrls[key] = TextEditingController(text: old);
      }
    }
  }

  @override
  void dispose() {
    for (final c in _ctrls.values) {
      c.dispose();
    }
    super.dispose();
  }

  bool _asBool(String v) =>
      const {'true', 'yes', '1', '开', '是'}.contains(v.trim().toLowerCase());

  List<String> _options(Map f) {
    final o = f['选项'];
    return o is List ? [for (final x in o) '$x'] : const [];
  }

  /// 一个格子当前的值（存盘和比对都走它）
  String _cur(String key, Map<String, dynamic> f) {
    if ('${f['类型'] ?? ''}' == '开关') {
      return (_swF[key] ?? false) ? 'true' : 'false';
    }
    if (_options(f).isNotEmpty) return _dd[key] ?? '';
    return _ctrls[key]?.text ?? '';
  }

  void _markDirty() => setState(() => _dirty = true);

  /// 撤销：一切回到刚打开这弹层时的样子
  void _revert() {
    setState(() {
      _sw
        ..clear()
        ..addAll(_sw0);
      for (final e in _ctrls.entries) {
        e.value.text = _init[e.key] ?? '';
      }
      for (final e in _fld.entries) {
        final key = e.key;
        final f = e.value;
        if (f['只读'] == true) continue;
        if ('${f['类型'] ?? ''}' == '开关') {
          _swF[key] = _asBool(_init[key] ?? '');
        } else if (_options(f).isNotEmpty) {
          _dd[key] = _init[key] ?? '';
        }
      }
      _dirty = false;
    });
  }

  /// 保存改动：开关走 /api/ext，参数按来源文件分组走 /api/params
  Future<void> _save() async {
    setState(() => _busy = true);
    var saved = 0;
    String? bad;
    for (final raw in ((widget.blk['项'] as List?) ?? const [])) {
      final x = (raw as Map).cast<String, dynamic>();
      if (x['只设置'] == true) continue;
      final key = '${x['键']}';
      if (_sw[key] == _sw0[key]) continue;
      final r = await ConsoleApi.saveExt(
          {'键': key, '开': _sw[key] == true, '人格': widget.persona});
      if (r['ok'] == true) {
        saved += 1;
        _sw0[key] = _sw[key] == true;
      } else {
        bad ??= '$key：${r['message'] ?? '没拨成'}';
      }
    }
    // 参数按来源文件分组：一份 yaml 一次请求，改动里只放真动过的键
    final byFile = <String, Map<String, dynamic>>{};
    for (final e in _fld.entries) {
      final f = e.value;
      if (f['只读'] == true) continue;
      final key = e.key;
      final old = _init[key] ?? '';
      final nv = _cur(key, f);
      final kind = '${f['类型'] ?? ''}';
      // 整数/小数清空 = 不改（跟机器参数页一条规矩，空串进不了数字格）
      if (nv.trim().isEmpty && (kind == '整数' || kind == '小数')) continue;
      if (nv.trim() == old.trim()) continue;
      (byFile['${f['文件'] ?? ''}'] ??= {})['${f['路径'] ?? ''}'] = nv;
    }
    for (final e in byFile.entries) {
      final r = await ConsoleApi.saveParams({
        '档': '人格',
        '文件': e.key,
        '人格': widget.persona,
        '改动': e.value,
      });
      if (r['ok'] == true) {
        saved += e.value.length;
        for (final p in e.value.keys) {
          final key = '${e.key}|$p';
          _init[key] = _cur(key, _fld[key]!);
        }
      } else {
        bad ??= '${e.key}：${r['message'] ?? '没存上'}';
      }
    }
    if (!mounted) return;
    setState(() => _busy = false);
    await widget.onSaved();
    if (!mounted) return;
    if (bad != null) {
      _snack('✗ $bad');
    } else {
      setState(() => _dirty = false);
      _snack(saved == 0 ? '没有改动' : '✓ 存了 $saved 项');
    }
  }

  void _snack(String text) {
    ScaffoldMessenger.of(context)
      ..hideCurrentSnackBar()
      ..showSnackBar(SnackBar(content: Text(text)));
  }

  @override
  Widget build(BuildContext context) {
    final s = Theme.of(context).colorScheme;
    final items = ((widget.blk['项'] as List?) ?? const []).whereType<Map>().toList();
    return AlertDialog(
      title: Text('${widget.blk['台'] ?? ''} · 打开配置'),
      content: SizedBox(
        width: 480,
        child: SingleChildScrollView(
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            for (final raw in items) _itemBlock(raw.cast<String, dynamic>(), s),
            if (widget.extras.isNotEmpty) ...[
              const SizedBox(height: 10),
              Text('其它设置 · ${widget.extras.length} 项',
                  style: const TextStyle(fontSize: 13, fontWeight: FontWeight.w600)),
              const SizedBox(height: 2),
              Text('这个插件名下、清单没挂走的参数；多了按配置分组收着',
                  style: TextStyle(fontSize: 12, color: s.onSurfaceVariant)),
              const SizedBox(height: 6),
              ..._extraGroups(s),
            ],
          ]),
        ),
      ),
      actions: [
        TextButton(
            onPressed: (_dirty && !_busy) ? _revert : null,
            child: const Text('撤销改动')),
        TextButton(
            onPressed: _busy ? null : () => Navigator.pop(context),
            child: const Text('完成')),
        FilledButton(
            onPressed: (_dirty && !_busy) ? _save : null,
            child: Text(_busy ? '存着…' : '保存改动')),
      ],
    );
  }

  /// 「其它设置」：少量字段直接摊开；多了才按顶层分组折叠，
  /// 含「主动/概率」的组默认展开，免得常用项被藏起来又要翻。
  List<Widget> _extraGroups(ColorScheme s) {
    if (widget.extras.length <= 6) {
      return [for (final f in widget.extras) _fieldRow(f, s)];
    }
    final order = <String>[];
    final groups = <String, List<Map<String, dynamic>>>{};
    for (final f in widget.extras) {
      final path = '${f['路径'] ?? ''}';
      final seg = path.contains('.') ? path.split('.').first : '顶层';
      (groups[seg] ??= []).add(f);
      if (!order.contains(seg)) order.add(seg);
    }
    return [
      for (final seg in order)
        Padding(
          padding: const EdgeInsets.only(bottom: 4),
          child: ExpansionTile(
            shape: RoundedRectangleBorder(
                borderRadius: BorderRadius.circular(12)),
            tilePadding: const EdgeInsets.symmetric(horizontal: 8),
            childrenPadding: const EdgeInsets.fromLTRB(8, 0, 8, 4),
            initiallyExpanded: groups[seg]!.any((f) =>
                '${f['名'] ?? ''}'.contains('主动') ||
                '${f['名'] ?? ''}'.contains('概率')),
            title: Text('${widget.groupNames[seg] ?? seg} · ${groups[seg]!.length} 项',
                style: const TextStyle(fontSize: 13, fontWeight: FontWeight.w500)),
            children: [for (final f in groups[seg]!) _fieldRow(f, s)],
          ),
        ),
    ];
  }

  /// 一项小功能：名字 + 开关（「只设置」的不摆开关）+ 影响 + 自己的参数格子
  Widget _itemBlock(Map<String, dynamic> x, ColorScheme s) {
    final key = '${x['键']}';
    final onlySetting = x['只设置'] == true;
    final fields = ((x['设置'] as List?) ?? const [])
        .whereType<Map>()
        .map((e) => e.cast<String, dynamic>())
        .toList();
    return Padding(
      padding: const EdgeInsets.only(bottom: 10),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Row(children: [
          Expanded(
            child: Text('${x['名'] ?? key}',
                style: const TextStyle(fontSize: 13, fontWeight: FontWeight.w600)),
          ),
          if (onlySetting)
            Container(
              padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
              decoration: BoxDecoration(
                  borderRadius: BorderRadius.circular(6),
                  color: s.surfaceContainerHighest),
              child: Text('只设置',
                  style: TextStyle(fontSize: 12, color: s.onSurfaceVariant)),
            )
          else
            Switch(
              value: _sw[key] ?? false,
              onChanged: _busy
                  ? null
                  : (v) => setState(() {
                        _sw[key] = v;
                        _dirty = true;
                      }),
            ),
        ]),
        if ('${x['影响'] ?? ''}'.isNotEmpty)
          Padding(
            padding: const EdgeInsets.only(top: 2, bottom: 4),
            child: Text('${x['影响']}',
                style: TextStyle(
                    fontSize: 12, color: s.onSurfaceVariant, height: 1.5)),
          ),
        if (x['依赖开'] == false)
          Padding(
            padding: const EdgeInsets.only(bottom: 4),
            child: Text('上级关着，这项暂时不生效',
                style: TextStyle(fontSize: 12, color: s.outline)),
          ),
        for (final f in fields) _fieldRow(f, s),
      ]),
    );
  }

  /// 一个参数格子：中文名 + 按类型给控件（开关 / 下拉 / 数字 / 文本）
  Widget _fieldRow(Map<String, dynamic> f, ColorScheme s) {
    final path = '${f['路径'] ?? ''}';
    final key = '${f['文件'] ?? ''}|$path';
    final label = '${f['名'] ?? path}';
    final kind = '${f['类型'] ?? ''}';
    final opts = _options(f);

    final Widget control;
    if (f['只读'] == true) {
      control = Text('${f['值'] ?? ''}',
          textAlign: TextAlign.right,
          maxLines: 2,
          overflow: TextOverflow.ellipsis,
          style: TextStyle(fontSize: 13, color: s.onSurfaceVariant));
    } else if (kind == '开关') {
      control = Align(
        alignment: Alignment.centerRight,
        child: Switch(
          value: _swF[key] ?? false,
          onChanged: _busy
              ? null
              : (v) => setState(() {
                    _swF[key] = v;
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
        onChanged: _busy
            ? null
            : (v) => setState(() {
                  if (v != null) _dd[key] = v;
                  _dirty = true;
                }),
      );
    } else {
      final multiline = kind == '多行' || kind == '长文本' || kind == '列表';
      control = TextField(
        controller: _ctrls[key],
        maxLines: multiline ? 4 : 1,
        minLines: multiline ? 2 : 1,
        keyboardType: (kind == '整数' || kind == '小数') ? TextInputType.number : null,
        onChanged: (_) => _markDirty(),
      );
    }
    // 长段提示词（如娱乐应用、陌生用语，最长 400 字）：默认收成「N 字 · 点开编辑」，
    // 跟机器参数页一致，免得几条长规则把配置弹层撑爆。controller 已建好，折叠不影响保存。
    final rawLen = (_init[key] ?? '').trim().length;
    if (f['只读'] != true && opts.isEmpty && kind != '开关' && rawLen > 120) {
      return Padding(
        padding: const EdgeInsets.symmetric(vertical: 4),
        child: ExpansionTile(
          shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
          tilePadding: const EdgeInsets.symmetric(horizontal: 8),
          title: Row(
            children: [
              SizedBox(
                width: 100,
                child: Tooltip(
                  message: path,
                  child: Text(label,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: TextStyle(fontSize: 13, color: s.onSurfaceVariant)),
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
              onChanged: (_) => _markDirty(),
            ),
          ],
        ),
      );
    }
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 4),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          SizedBox(
            width: 116,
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
}

/// 一件小功能的状态片：名字 + 启用 / 停用 / 只设置。
///
/// 用「开」(bool) 判断，不是「开关」（那是一串 enable 的配置路径）。
/// 「只设置」的那几件没有 enable，只摆文字不给勾叉 —— 老面板同一条规矩。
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
    return Pill(
      background: bg ?? s.surfaceContainerLow,
      border: bg == null
          ? BorderSide(color: s.outlineVariant.withValues(alpha: 0.6))
          : null,
      padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 3),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          if (icon != null) ...[
            Icon(icon, size: 13, color: fg),
            const SizedBox(width: 4),
          ],
          Text('$label · $state',
              style: TextStyle(fontSize: 11, height: 1.4, color: fg)),
        ],
      ),
    );
  }
}

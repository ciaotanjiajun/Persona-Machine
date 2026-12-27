/// 运行概览页 | 只放运行态：服务、端点、本机、今日流水
///
/// 心情 / 日程 / 目的 / 记忆 / 模型 是插件与人格层的数据，归「插件扩展」和
/// 「模型配置」页，别摆在运行概览里 —— 那些不是"进程活没活"。
///
/// 与连接控制台(:8000)的概览页同一套视觉：大数字 KPI + 状态卡 + 键值网格。
library;

import 'dart:async';

import 'package:flutter/material.dart';

import '../api.dart';
import '../main.dart' show Look;
import '../theme.dart' show Shape;
import '../widgets.dart';

class OverviewPage extends StatefulWidget {
  const OverviewPage({super.key, required this.look});
  final Look look;

  @override
  State<OverviewPage> createState() => _OverviewPageState();
}

class _OverviewPageState extends State<OverviewPage> {
  Map<String, dynamic>? _d;
  String? _err;
  List<String> _personas = [];
  String _persona = '';
  Timer? _timer;

  @override
  void initState() {
    super.initState();
    _pull();
    _timer = Timer.periodic(const Duration(seconds: 5), (_) => _pull());
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  Future<void> _pull() async {
    final a = await ConsoleApi.overview(_persona);
    if (!mounted) return;
    setState(() {
      if (a['ok'] == false) {
        _err = (a['message'] ?? '读不到').toString();
      } else {
        _d = a;
        _err = null;
        final names =
            ((a['人格们'] as List?) ?? const []).map((e) => e.toString()).toList();
        if (names.isNotEmpty) _personas = names;
        if (_persona.isEmpty) _persona = '${a['看的'] ?? ''}';
      }
    });
  }

  void _switchPersona(String p) {
    if (p == _persona) return;
    setState(() => _persona = p);
    _pull();
  }

  @override
  Widget build(BuildContext context) {
    if (_err != null) {
      return ListView(
          padding: const EdgeInsets.all(16),
          children: [EmptyState('拉概览失败：$_err')]);
    }
    final d = _d;
    if (d == null) return const Center(child: CircularProgressIndicator());

    final svc = (d['服务'] as Map?)?.cast<String, dynamic>() ?? {};
    final host = (d['本机'] as Map?)?.cast<String, dynamic>() ?? {};
    final endpoints = ((d['端点'] ?? []) as List).cast<Map>();
    final persona = (d['当前'] ?? d['昵称'] ?? '').toString();
    final today = (d['今日'] as Map?)?.cast<String, dynamic>() ?? {};

    return ListView(
      padding: const EdgeInsets.all(16),
      children: [
        PageHeader(title: '运行概览', actions: [
          Text((d['时间'] ?? '').toString(),
              style: TextStyle(
                  fontSize: 13, color: Theme.of(context).colorScheme.onSurfaceVariant)),
          const SizedBox(width: 12),
          if (persona.isNotEmpty) StatusPill('当前 $persona', level: 'on'),
          const SizedBox(width: 8),
          FilledButton.tonal(onPressed: _pull, child: const Text('刷新')),
        ]),
        const SizedBox(height: 8),
        PersonaBar(names: _personas, selected: _persona, onTap: _switchPersona),
        const SizedBox(height: 6),
        // KPI 大数字排：宽了一行 4 个，窄了 2×2 —— 别硬挤成一行把数字截成省略号
        _kpiRow([
          ('已活', _dur(svc['已活'])),
          ('内存', fmtSize(svc['内存'])),
          ('负载', _load(host['负载'])),
          ('重启', '${svc['重启'] ?? 0}'),
        ]),
        const SizedBox(height: 16),
        // 服务状态
        CardBox(
          title: '服务状态',
          actions: [
            StatusPill(
              svc['状态'] == 'active' ? '正常' : '${svc['状态'] ?? '未知'}',
              level: svc['状态'] == 'active' ? 'on' : 'err',
            ),
          ],
          children: [
            KvGrid(pairs: [
              ['状态', '${svc['状态'] ?? '—'}'],
              ['子状态', '${svc['子'] ?? '—'}'],
              ['pid', '${svc['pid'] ?? '—'}'],
              ['内存', fmtSize(svc['内存'])],
              ['已活', _dur(svc['已活'])],
              ['重启', '${svc['重启'] ?? 0}'],
            ]),
          ],
        ),
        const SizedBox(height: 16),
        // 端点
        CardBox(
          title: '端点',
          actions: [StatusPill('${endpoints.length} 个号', level: '')],
          children: [
            if (endpoints.isEmpty)
              const EmptyState('没有端点')
            else
              for (final e in endpoints) _endpoint(e),
          ],
        ),
        const SizedBox(height: 16),
        // 本机
        CardBox(
          title: '本机',
          children: [
            KvGrid(pairs: [
              ['内存总量', fmtSize(host['内存总量'])],
              ['内存可用', fmtSize(host['内存可用'])],
              ['负载1', _loadOne(host['负载'], 0)],
              ['负载5', _loadOne(host['负载'], 1)],
              ['负载15', _loadOne(host['负载'], 2)],
              ['开机', _dur(host['开机'])],
            ]),
          ],
        ),
        const SizedBox(height: 16),
        _todayCard(today),
        const SizedBox(height: 8),
      ],
    );
  }

  /// 今日流水：收到 / 回复 / 打断 / 失败 + 标签分布
  Widget _todayCard(Map<String, dynamic> t) {
    final tags = ((t['标签'] as Map?) ?? {}).cast<String, dynamic>();
    final sorted = tags.entries.toList()
      ..sort((a, b) => (b.value as num).compareTo(a.value as num));
    final top = sorted.take(8).toList();
    return CardBox(
      title: '今日',
      actions: [StatusPill('收到 ${t['收到'] ?? 0}', level: 'on')],
      children: [
        KvGrid(pairs: [
          ['收到', '${t['收到'] ?? 0}'],
          ['回复', '${t['回复'] ?? 0}'],
          ['打断', '${t['打断'] ?? 0}'],
          ['失败', '${t['失败'] ?? 0}'],
          ['接', '${t['接'] ?? 0}'],
          ['不接', '${t['不接'] ?? 0}'],
        ]),
        if (top.isNotEmpty) ...[
          const SizedBox(height: 10),
          Padding(
            padding: const EdgeInsets.only(left: 42),
            child: Wrap(
              spacing: 8,
              runSpacing: 8,
              children: [
                for (final e in top) _tag('${e.key} ${e.value}'),
              ],
            ),
          ),
        ],
      ],
    );
  }

  /// 一个端点：名号 + 在线/通畅药丸 + 键值
  Widget _endpoint(Map<dynamic, dynamic> e) {
    final onlineRaw = e['在线'];
    final online = onlineRaw == true;
    final onlineKnown = onlineRaw != null;
    final healthy = e['健康'] == true;
    final reply = '${e['回话'] ?? ''}'.trim();
    final cnt = (e['收包'] as Map?) ?? {};
    final platform = (e['平台'] ?? '').toString();
    final uin = (e['uin'] ?? '').toString();
    final url = (e['url'] ?? '').toString();
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 12),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Container(
                width: 32,
                height: 32,
                decoration: BoxDecoration(
                  color: Theme.of(context).colorScheme.primaryContainer,
                  borderRadius: BorderRadius.circular(Shape.md),
                ),
                child: Icon(Icons.hub_outlined,
                    size: 17, color: Theme.of(context).colorScheme.onPrimaryContainer),
              ),
              const SizedBox(width: 10),
              Flexible(
                child: Text(platform.isEmpty ? uin : '$platform $uin',
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: const TextStyle(fontSize: 15, fontWeight: FontWeight.w500)),
              ),
              const SizedBox(width: 8),
              StatusPill(
                  online ? '在线' : (onlineKnown ? '离线' : '在线未知'),
                  level: online ? 'on' : (onlineKnown ? 'err' : '')),
              // 在线才谈通畅；离线已经说明问题，别再挂一颗「异常」跟它打架。
              if (online) ...[
                const SizedBox(width: 6),
                // 跟连接控制台（:8000 概览）同一套口径：只回 ok 不等于通道健康
                // （B站/抖音是轮询，轮询断了但端点进程还活着），别把原始 ok 画成药丸。
                if (healthy)
                  const StatusPill('通畅', level: 'on')
                else if (reply.isEmpty)
                  const StatusPill('不健康', level: 'warn')
                else
                  StatusPill(reply.contains('没回话') ? '协议端没响应' : '异常',
                      level: 'warn'),
              ],
            ],
          ),
          KvGrid(pairs: [
            ['地址', url.isEmpty ? '—' : url],
            ['消息源', '${e['消息源'] ?? '—'}'],
            ['协议端', '${e['端'] ?? '—'}'],
            ['已活', _dur(e['已活'])],
            ['收包', '${cnt['收包'] ?? 0}'],
            ['发包', '${cnt['发包'] ?? 0}'],
            ['收流', fmtSize(cnt['收到字节'])],
            ['发流', fmtSize(cnt['发出字节'])],
            ['上收', e['距上次收包'] == null ? '—' : '${_dur(e['距上次收包'])}前'],
            if (!healthy && reply.isNotEmpty && reply != 'ok') ['回话', reply],
          ]),
        ],
      ),
    );
  }

  /// KPI 大数字排：>=720 一行四个，否则两列两行。
  Widget _kpiRow(List<(String, String)> tiles) {
    return LayoutBuilder(builder: (context, c) {
      final cols = c.maxWidth >= 720 ? 4 : 2;
      final rows = <Widget>[];
      for (var i = 0; i < tiles.length; i += cols) {
        if (i > 0) rows.add(const SizedBox(height: 8));
        final slice = tiles.sublist(i, (i + cols).clamp(0, tiles.length));
        rows.add(Row(
          children: [
            for (var j = 0; j < cols; j++) ...[
              if (j > 0) const SizedBox(width: 8),
              Expanded(
                child: j < slice.length
                    ? BigNumberCard(label: slice[j].$1, value: slice[j].$2)
                    : const SizedBox.shrink(),
              ),
            ],
          ],
        ));
      }
      return Column(crossAxisAlignment: CrossAxisAlignment.start, children: rows);
    });
  }

  /// 一个小标签片（标签分布用）
  Widget _tag(String text) {
    final s = Theme.of(context).colorScheme;
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
      decoration: BoxDecoration(
        color: s.surfaceContainerHighest,
        borderRadius: BorderRadius.circular(999),
      ),
      child: Text(text,
          style: TextStyle(fontSize: 11, color: s.onSurfaceVariant, height: 1.4)),
    );
  }

  String _dur(dynamic sec) {
    if (sec == null) return '—';
    final s = (sec is num) ? sec.toInt() : int.tryParse('$sec') ?? 0;
    if (s < 60) return '${s}秒';
    if (s < 3600) return '${s ~/ 60}分${s % 60}秒';
    final h = s ~/ 3600;
    final m = (s % 3600) ~/ 60;
    return '${h}时${m}分';
  }

  String _load(dynamic loads) {
    if (loads is! List || loads.isEmpty) return '—';
    return (loads[0] as num).toStringAsFixed(2);
  }

  String _loadOne(dynamic loads, int i) {
    if (loads is! List || loads.length <= i) return '—';
    return (loads[i] as num).toStringAsFixed(2);
  }
}

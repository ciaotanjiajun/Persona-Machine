/// 运行概览页 | 机器人自身状态：今日流水、心情、日程、端点、服务、本机、记忆、模型、目的
///
/// 与连接控制台(:8000)的概览页同一套视觉：大数字 KPI + 状态卡 + 键值网格。
library;

import 'dart:async';

import 'package:flutter/material.dart';

import '../api.dart';
import '../main.dart' show Look;
import '../主题.dart' show Shape;
import '../件.dart';

class OverviewPage extends StatefulWidget {
  const OverviewPage({super.key, required this.look});
  final Look look;

  @override
  State<OverviewPage> createState() => _OverviewPageState();
}

class _OverviewPageState extends State<OverviewPage> {
  Map<String, dynamic>? _d;
  String? _err;
  Timer? _timer;

  @override
  void initState() {
    super.initState();
    _pull();
    _timer = Timer.periodic(const Duration(seconds: 3), (_) => _pull());
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  Future<void> _pull() async {
    final a = await ConsoleApi.overview();
    if (!mounted) return;
    setState(() {
      if (a['ok'] == false) {
        _err = (a['message'] ?? '读不到').toString();
      } else {
        _d = a;
        _err = null;
      }
    });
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
    final mood = (d['心情'] as Map?)?.cast<String, dynamic>() ?? {};
    final plan = (d['日程'] as Map?)?.cast<String, dynamic>() ?? {};
    final memory = (d['记忆'] as Map?)?.cast<String, dynamic>() ?? {};
    final model = (d['模型'] as Map?)?.cast<String, dynamic>() ?? {};
    final aim = (d['目的'] as Map?)?.cast<String, dynamic>() ?? {};

    return ListView(
      padding: const EdgeInsets.all(16),
      children: [
        Row(
          children: [
            const Expanded(
              child: Text('运行概览',
                  style: TextStyle(fontSize: 18, fontWeight: FontWeight.w500)),
            ),
            Text((d['时间'] ?? '').toString(),
                style: TextStyle(
                    fontSize: 13, color: Theme.of(context).colorScheme.onSurfaceVariant)),
            const SizedBox(width: 12),
            if (persona.isNotEmpty) StatusPill('当前 $persona', level: 'on'),
            const SizedBox(width: 8),
            FilledButton.tonal(onPressed: _pull, child: const Text('刷新')),
          ],
        ),
        const SizedBox(height: 12),
        // KPI 大数字排：宽了一行 4 个，窄了 2×2 —— 别硬挤成一行把数字截成省略号
        _kpiRow([
          ('已活', _dur(svc['已活'])),
          ('内存', fmtSize(svc['内存'])),
          ('负载', _load(host['负载'])),
          ('重启', '${svc['重启'] ?? 0}'),
        ]),
        const SizedBox(height: 16),
        _todayCard(today),
        const SizedBox(height: 16),
        _moodCard(mood),
        const SizedBox(height: 16),
        _planCard(plan),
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
        _memoryCard(memory),
        const SizedBox(height: 16),
        _modelCard(model),
        const SizedBox(height: 16),
        _aimCard(aim),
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

  /// 心情：当前心情 + 原因 + 各维感觉条
  Widget _moodCard(Map<String, dynamic> m) {
    if (m.isEmpty) return const SizedBox.shrink();
    final s = Theme.of(context).colorScheme;
    final feels = ((m['感觉'] as List?) ?? const []).cast<Map>();
    final name = (m['心情'] ?? '').toString();
    final why = (m['原因'] ?? '').toString();
    final from = (m['从'] ?? '').toString();
    return CardBox(
      title: '心情',
      actions: [
        if (name.isNotEmpty) StatusPill(name, level: 'on'),
      ],
      children: [
        KvGrid(pairs: [
          ['起因', from.isEmpty ? '—' : from],
          ['原因', why.isEmpty ? '—' : why],
        ]),
        for (final f in feels.take(5)) ...[
          const SizedBox(height: 6),
          Padding(
            padding: const EdgeInsets.only(left: 42),
            child: Row(
              children: [
                SizedBox(
                  width: 56,
                  child: Text('${f['名'] ?? ''}',
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: TextStyle(fontSize: 13, color: s.onSurfaceVariant)),
                ),
                Expanded(
                  child: ClipRRect(
                    borderRadius: BorderRadius.circular(999),
                    child: LinearProgressIndicator(
                      value: ((f['值'] ?? 0) as num).toDouble() / 100,
                      minHeight: 6,
                      backgroundColor: s.surfaceContainerHighest,
                    ),
                  ),
                ),
                const SizedBox(width: 10),
                SizedBox(
                  width: 36,
                  child: Text('${((f['值'] ?? 0) as num).toStringAsFixed(0)}',
                      maxLines: 1,
                      style: TextStyle(
                          fontSize: 13,
                          fontWeight: FontWeight.w500,
                          color: s.onSurfaceVariant,
                          fontFeatures: const [FontFeature.tabularFigures()])),
                ),
              ],
            ),
          ),
        ],
      ],
    );
  }

  /// 日程：今天的时间段落 + 当前在做什么
  Widget _planCard(Map<String, dynamic> p) {
    if (p.isEmpty) return const SizedBox.shrink();
    final now = (p['当前'] as Map?)?.cast<String, dynamic>() ?? {};
    final blocks = ((p['块们'] as List?) ?? const []).cast<Map>();
    return CardBox(
      title: '日程',
      actions: [
        StatusPill('${p['日期'] ?? ''}', level: ''),
      ],
      children: [
        KvGrid(pairs: [
          ['当前', '${now['时段'] ?? '—'} ${now['在做什么'] ?? ''}'.trim()],
          ['状态', now['睡'] == true
              ? '在睡'
              : (now['忙'] == true ? '忙着' : '闲着')],
          ['段数', '${p['段数'] ?? blocks.length}'],
          ['穿着', '${now['穿'] ?? ''}'.isEmpty ? '—' : '${now['穿']}'],
        ]),
        if (blocks.isNotEmpty) ...[
          const SizedBox(height: 10),
          Padding(
            padding: const EdgeInsets.only(left: 42),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                for (final b in blocks)
                  Padding(
                    padding: const EdgeInsets.only(bottom: 4),
                    child: Row(
                      children: [
                        SizedBox(
                          width: 96,
                          child: Text('${b['时段'] ?? ''}',
                              maxLines: 1,
                              overflow: TextOverflow.ellipsis,
                              style: TextStyle(
                                  fontSize: 11,
                                  color: Theme.of(context).colorScheme.onSurfaceVariant,
                                  fontFeatures: const [FontFeature.tabularFigures()])),
                        ),
                        const SizedBox(width: 8),
                        Expanded(
                          child: Text('${b['事'] ?? ''}',
                              maxLines: 1,
                              overflow: TextOverflow.ellipsis,
                              style: const TextStyle(fontSize: 13)),
                        ),
                        if (b['睡'] == true)
                          const StatusPill('睡', level: '')
                        else if (b['忙'] == true)
                          const StatusPill('忙', level: 'warn'),
                      ],
                    ),
                  ),
              ],
            ),
          ),
        ],
      ],
    );
  }

  /// 记忆：条数、人数、日记、账本、群/私档体积
  Widget _memoryCard(Map<String, dynamic> m) {
    if (m.isEmpty) return const SizedBox.shrink();
    final group = (m['群档'] as Map?)?.cast<String, dynamic>() ?? {};
    final priv = (m['私档'] as Map?)?.cast<String, dynamic>() ?? {};
    return CardBox(
      title: '记忆',
      actions: [StatusPill('${m['记忆条数'] ?? 0} 条', level: 'on')],
      children: [
        KvGrid(pairs: [
          ['记忆', '${m['记忆条数'] ?? 0} 条'],
          ['记过人', '${m['记过几个人'] ?? 0} 个'],
          ['记忆卡', fmtSize(m['记忆卡大小'])],
          ['日记', '${m['日记篇数'] ?? 0} 篇'],
          ['原稿', '${m['日记原稿'] ?? 0} 篇'],
          ['账本', '${m['账本条数'] ?? 0} 条'],
          ['经验', '${m['经验条数'] ?? 0} 条'],
          ['学习', '${m['学习样本'] ?? 0} 条'],
          ['向量', fmtSize(m['向量缓存'])],
          ['群档', '${group['行数'] ?? 0} 行 / ${fmtSize(group['大小'])}'],
          ['私档', '${priv['行数'] ?? 0} 行 / ${fmtSize(priv['大小'])}'],
          ['维护', '${m['最后维护'] ?? '—'}'],
        ]),
      ],
    );
  }

  /// 模型：当前模型与接口地址
  Widget _modelCard(Map<String, dynamic> m) {
    if (m.isEmpty) return const SizedBox.shrink();
    return CardBox(
      title: '模型',
      actions: [StatusPill('${m['模型'] ?? '未配'}', level: 'on')],
      children: [
        KvGrid(pairs: [
          ['模型', '${m['模型'] ?? '—'}'],
          ['地址', '${m['地址'] ?? '—'}'],
        ]),
      ],
    );
  }

  /// 目的：挂着几件事，列前三条
  Widget _aimCard(Map<String, dynamic> a) {
    if (a.isEmpty) return const SizedBox.shrink();
    final items = ((a['条'] as List?) ?? const []).cast<Map>();
    final open = items.where((x) => x['成了'] != true).toList();
    return CardBox(
      title: '目的',
      actions: [StatusPill('挂着 ${a['还挂着'] ?? open.length}', level: 'warn')],
      children: [
        KvGrid(pairs: [
          ['总共', '${a['总'] ?? items.length}'],
          ['还挂着', '${a['还挂着'] ?? open.length}'],
        ]),
        for (final x in open.take(3)) ...[
          const SizedBox(height: 8),
          Padding(
            padding: const EdgeInsets.only(left: 42),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  children: [
                    StatusPill('${x['类别'] ?? ''}', level: ''),
                    const SizedBox(width: 8),
                    Text('${x['起于'] ?? ''}',
                        style: TextStyle(
                            fontSize: 11,
                            color: Theme.of(context).colorScheme.onSurfaceVariant,
                            fontFeatures: const [FontFeature.tabularFigures()])),
                  ],
                ),
                const SizedBox(height: 2),
                Text('${x['事'] ?? ''}',
                    maxLines: 2,
                    overflow: TextOverflow.ellipsis,
                    style: const TextStyle(fontSize: 13)),
              ],
            ),
          ),
        ],
      ],
    );
  }

  /// 一个端点：名号 + 在线/通畅药丸 + 键值
  Widget _endpoint(Map<dynamic, dynamic> e) {
    final online = e['在线'] == true;
    final healthy = e['健康'] == true;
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
              if (e['主'] == true) ...[
                const StatusPill('主号', level: ''),
                const SizedBox(width: 6),
              ],
              StatusPill(online ? '在线' : '离线', level: online ? 'on' : 'err'),
              const SizedBox(width: 6),
              if (healthy)
                const StatusPill('通畅', level: 'on')
              else
                StatusPill('${e['回话'] ?? ''}'.isEmpty ? '没回话' : '${e['回话']}',
                    level: 'warn'),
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

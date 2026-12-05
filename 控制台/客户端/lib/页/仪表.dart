/// 运行概览页 | 服务状态 + 本机 KPI + 端点一览
///
/// 与连接控制台(:8000)的概览页同一套视觉：大数字 KPI + 状态卡 + 键值网格。
library;

import 'dart:async';

import 'package:flutter/material.dart';

import '../api.dart';
import '../main.dart' show Look;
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

    return ListView(
      padding: const EdgeInsets.all(16),
      children: [
        Row(
          children: [
            const Expanded(
              child: Text('运行概览',
                  style: TextStyle(fontSize: 18, fontWeight: FontWeight.w500)),
            ),
            if (persona.isNotEmpty)
              StatusPill('当前 $persona', level: 'on'),
          ],
        ),
        const SizedBox(height: 14),
        // KPI 大数字排
        Wrap(
          spacing: 10,
          runSpacing: 10,
          children: [
            SizedBox(
              width: 160,
              child: BigNumberCard(
                label: '已活',
                value: _dur(svc['已活']),
                sub: 'pid ${svc['pid'] ?? '—'}',
              ),
            ),
            SizedBox(
              width: 160,
              child: BigNumberCard(
                label: '内存',
                value: _size(svc['内存']),
                sub: '服务占用',
              ),
            ),
            SizedBox(
              width: 160,
              child: BigNumberCard(
                label: '负载',
                value: _load(host['负载']),
                sub: '1 / 5 / 15 分钟',
              ),
            ),
            SizedBox(
              width: 160,
              child: BigNumberCard(
                label: '重启',
                value: '${svc['重启'] ?? 0}',
                sub: '服务重启次数',
              ),
            ),
          ],
        ),
        const SizedBox(height: 14),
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
              ['内存', _size(svc['内存'])],
              ['已活', _dur(svc['已活'])],
              ['重启', '${svc['重启'] ?? 0}'],
            ]),
          ],
        ),
        const SizedBox(height: 12),
        // 本机
        CardBox(
          title: '本机',
          children: [
            KvGrid(pairs: [
              ['内存总量', _size(host['内存总量'])],
              ['内存可用', _size(host['内存可用'])],
              ['负载1', _loadOne(host['负载'], 0)],
              ['负载5', _loadOne(host['负载'], 1)],
              ['负载15', _loadOne(host['负载'], 2)],
              ['开机', _dur(host['开机'])],
            ]),
          ],
        ),
        const SizedBox(height: 12),
        // 端点
        CardBox(
          title: '端点',
          children: [
            if (endpoints.isEmpty)
              const EmptyState('没有端点')
            else
              for (final e in endpoints)
                ListRow(
                  label: '${e['uin'] ?? e['平台'] ?? '—'}',
                  value: e['在听'] == true ? '在听' : '没听',
                ),
          ],
        ),
        const SizedBox(height: 8),
      ],
    );
  }

  String _size(dynamic bytes) {
    if (bytes == null) return '—';
    final b = (bytes is num) ? bytes.toInt() : int.tryParse('$bytes') ?? 0;
    if (b > 1073741824) return '${(b / 1073741824).toStringAsFixed(1)} GB';
    if (b > 1048576) return '${(b / 1048576).toStringAsFixed(1)} MB';
    if (b > 1024) return '${(b / 1024).toStringAsFixed(1)} KB';
    return '$b B';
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

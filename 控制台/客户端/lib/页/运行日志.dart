/// 运行日志页 | 原文一行不落（查问题要全）。筛选：来源 / 平台 / 条数
library;

import 'dart:async';

import 'package:flutter/material.dart';

import '../api.dart';
import '../main.dart' show Look;
import '../件.dart';

class LogsPage extends StatefulWidget {
  const LogsPage({super.key, required this.look});
  final Look look;

  @override
  State<LogsPage> createState() => _LogsPageState();
}

class _LogsPageState extends State<LogsPage> {
  String _src = '运行日志';
  int _lines = 300;
  String _plat = '全部';
  List<String> _rows = [];
  // 来源清单优先念服务端回包的「源们」；念不到就用这几样兜底
  List<String> _sources = const ['运行日志', '事件流', '服务输出', '记忆体检'];
  // 平台清单同理：服务端「平台们」；平台可切=源里带〔人格｜平台〕标记的那几路
  List<String> _plats = const ['全部', 'QQ', '哔哩哔哩', '抖音'];
  bool _platOn = true;
  String _err = '';
  bool _loading = true;
  Timer? _timer;
  final _scroll = ScrollController();

  @override
  void initState() {
    super.initState();
    _pull();
    _timer = Timer.periodic(const Duration(seconds: 3), (_) => _pull());
  }

  @override
  void dispose() {
    _timer?.cancel();
    _scroll.dispose();
    super.dispose();
  }

  Future<void> _pull() async {
    final d = await ConsoleApi.logs(_src, _lines, '', plat: _plat);
    if (!mounted) return;
    if (d['ok'] != true) {
      setState(() {
        _loading = false;
        _err = '${d['message'] ?? '拉不到'}';
      });
      return;
    }
    // 回包键名兼容：行 / 日志 / lines
    final rows = <String>[];
    for (final key in const ['行', '日志', 'lines']) {
      final v = d[key];
      if (v is List) {
        rows.addAll(v.map((e) => e.toString()));
        break;
      }
    }
    final srcs =
        ((d['源们'] as List?) ?? const []).map((e) => e.toString()).toList();
    final ps =
        ((d['平台们'] as List?) ?? const []).map((e) => e.toString()).toList();
    setState(() {
      _loading = false;
      _err = '';
      _rows = rows;
      if (srcs.isNotEmpty) _sources = srcs;
      if (ps.isNotEmpty) _plats = ps;
      _platOn = d['平台可切'] != false;
      final p = d['平台']?.toString();
      if (p != null && p.isNotEmpty) _plat = p;
    });
    _stickToBottom();
  }

  /// 自动滚动到底部 —— 人要是正在往回翻，就别把他拽回来
  void _stickToBottom() {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted || !_scroll.hasClients) return;
      final p = _scroll.position;
      if (p.pixels >= p.maxScrollExtent - 80) {
        _scroll.jumpTo(p.maxScrollExtent);
      }
    });
  }

  @override
  Widget build(BuildContext context) {
    final s = Theme.of(context).colorScheme;
    return ListView(
      padding: const EdgeInsets.all(16),
      children: [
        const Text('运行日志',
            style: TextStyle(fontSize: 18, fontWeight: FontWeight.w500)),
        // 筛选行序照老前端 page-log：平台 → 来源 → 条数（一组筛选一行，谁也别挤谁）
        if (_platOn)
          FilterRow(label: '平台', children: [
            Seg<String>(
              segments: [
                for (final n in _plats) ButtonSegment(value: n, label: Text(n)),
              ],
              selected: {_plat},
              onSelectionChanged: (v) {
                setState(() => _plat = v.first);
                _pull();
              },
            ),
          ]),
        FilterRow(label: '来源', children: [
          Seg<String>(
            segments: [
              for (final n in _sources) ButtonSegment(value: n, label: Text(n)),
            ],
            selected: {_src},
            onSelectionChanged: (v) {
              setState(() => _src = v.first);
              _pull();
            },
          ),
        ]),
        FilterRow(label: '条数', children: [
          Seg<int>(
            segments: const [
              ButtonSegment(value: 100, label: Text('100')),
              ButtonSegment(value: 300, label: Text('300')),
              ButtonSegment(value: 500, label: Text('500')),
            ],
            selected: {_lines},
            onSelectionChanged: (v) {
              setState(() => _lines = v.first);
              _pull();
            },
          ),
        ]),
        const SizedBox(height: 12),
        Container(
          height: 460,
          padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 12),
          decoration: BoxDecoration(
            color: s.surfaceContainerLow,
            borderRadius: BorderRadius.circular(16),
            border: Border.all(color: s.outlineVariant),
          ),
          child: _loading
              ? const Center(child: CircularProgressIndicator())
              : _err.isNotEmpty
                  ? EmptyState('拉取失败：$_err')
                  : _rows.isEmpty
                      ? const EmptyState('这段时间没有日志',
                          icon: Icons.notes_outlined)
                      : ListView.builder(
                          controller: _scroll,
                          itemCount: _rows.length,
                          itemBuilder: (c, i) => LogLine(_rows[i]),
                        ),
        ),
      ],
    );
  }
}

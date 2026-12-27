/// 对话记录页 | 人格选择 + 对话流水 + 规模信息
library;

import 'dart:async';

import 'package:flutter/material.dart';

import '../api.dart';
import '../main.dart' show Look;
import '../widgets.dart';

class ChatPage extends StatefulWidget {
  const ChatPage({super.key, required this.look});
  final Look look;

  @override
  State<ChatPage> createState() => _ChatPageState();
}

class _ChatPageState extends State<ChatPage> {
  List<dynamic> _rows = [];
  List<String> _personas = ['伊蕾娜'];
  String _persona = '';
  String _category = '';
  int _lineCount = 0;
  int _sizeBytes = 0;
  bool _loading = true;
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
    final d = await ConsoleApi.chat(_persona.isEmpty ? (_personas.first) : _persona, limit: 200);
    if (!mounted) return;
    setState(() {
      _loading = false;
      if (d['ok'] != false) {
        _rows = ((d['行'] ?? []) as List);
        _category = (d['类别'] ?? '').toString();
        final sz = (d['规模'] as Map?)?.cast<String, dynamic>() ?? {};
        _lineCount = (sz['行数'] ?? 0) is num ? (sz['行数'] as num).toInt() : 0;
        _sizeBytes = (sz['大小'] ?? 0) is num ? (sz['大小'] as num).toInt() : 0;
        final ps = d['人格们'];
        if (ps is List && ps.isNotEmpty) {
          _personas = ps.map((e) => e.toString()).toList();
          if (_persona.isEmpty) _persona = _personas.first;
        }
      }
    });
  }

  @override
  Widget build(BuildContext context) {
    final s = Theme.of(context).colorScheme;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 16, 16, 0),
          child: PageHeader(title: '对话记录', actions: [
            if (_category.isNotEmpty)
              Text('$_category · ${_lineCount}行 · ${fmtSize(_sizeBytes)}',
                  style: TextStyle(fontSize: 13, color: s.onSurfaceVariant)),
          ]),
        ),
        const SizedBox(height: 14),
        if (_personas.length > 1) ...[
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 16),
            child: FilterRow(
              label: '人格',
              children: [
                for (final p in _personas)
                  Choice(p,
                    selected: _persona == p,
                    onTap: () {
                      setState(() => _persona = p);
                      _pull();
                    },
                  ),
              ],
            ),
          ),
          const SizedBox(height: 12),
        ],
        Expanded(
          child: Container(
            margin: const EdgeInsets.symmetric(horizontal: 16),
            decoration: BoxDecoration(
              color: s.surfaceContainer,
              borderRadius: BorderRadius.circular(16),
              border: Border.all(color: s.outlineVariant.withValues(alpha: 0.35)),
            ),
            child: _loading
                ? const Center(child: CircularProgressIndicator())
                : _rows.isEmpty
                    ? const EmptyState('没有对话记录')
                    : ListView.builder(
                        padding: const EdgeInsets.all(8),
                        itemCount: _rows.length,
                        itemBuilder: (_, i) => _chatLine(_rows[i] as Map),
                      ),
          ),
        ),
        const SizedBox(height: 16),
      ],
    );
  }

  Widget _chatLine(Map row) {
    final s = Theme.of(context).colorScheme;
    final ts = (row['ts'] ?? '').toString();
    final who = (row['who'] ?? '').toString();
    final grp = (row['群'] ?? '').toString();
    final text = (row['text'] ?? '').toString();
    final me = row['me'] == true;
    final time = ts.length >= 19 ? ts.substring(11, 19) : ts;
    return Container(
      padding: const EdgeInsets.symmetric(vertical: 3, horizontal: 6),
      decoration: BoxDecoration(
        border: Border(bottom: BorderSide(color: s.outlineVariant.withValues(alpha: 0.2))),
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(time,
              style: TextStyle(
                  fontSize: 11,
                  fontFamily: 'monospace',
                  color: s.outline,
                  fontFeatures: const [FontFeature.tabularFigures()])),
          const SizedBox(width: 8),
          if (grp.isNotEmpty) ...[
            SizedBox(
              width: 170,
              child: Text(grp,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: TextStyle(fontSize: 12, color: s.tertiary)),
            ),
            const SizedBox(width: 8),
          ],
          SizedBox(
            width: 130,
            child: Text(me ? '我' : who,
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
                style: TextStyle(
                    fontSize: 13,
                    fontWeight: FontWeight.w500,
                    color: me ? s.primary : s.onSurfaceVariant)),
          ),
          const SizedBox(width: 8),
          Expanded(
            child: Text(text,
                style: TextStyle(fontSize: 13, height: 1.5, color: s.onSurface)),
          ),
        ],
      ),
    );
  }

}

/// 平台账号页 | 网络配置字段编辑 + 保存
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

class _PlatformPageState extends State<PlatformPage> {
  List<Map<String, dynamic>> _fields = [];
  String _file = '';
  String _path = '';
  bool _dirty = false;
  bool _loading = true;
  String _msg = '';
  Timer? _timer;
  final Map<String, TextEditingController> _ctrls = {};

  @override
  void initState() {
    super.initState();
    _pull();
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
    super.dispose();
  }

  Future<void> _pull() async {
    final d = await ConsoleApi.platform();
    if (!mounted) return;
    setState(() {
      _loading = false;
      if (d['ok'] != false) {
        _file = (d['文件'] ?? '').toString();
        _path = (d['路径'] ?? '').toString();
        _fields = ((d['字段'] ?? []) as List).cast<Map<String, dynamic>>();
        // 重建 controllers
        for (final f in _fields) {
          final key = (f['键'] ?? f['路径'] ?? '').toString();
          if (!_ctrls.containsKey(key)) {
            _ctrls[key] = TextEditingController(text: (f['值'] ?? '').toString());
          }
        }
        _dirty = false;
      }
    });
  }

  void _markDirty() {
    if (!_dirty) setState(() => _dirty = true);
  }

  Future<void> _save() async {
    final form = <String, dynamic>{};
    for (final f in _fields) {
      final key = (f['键'] ?? f['路径'] ?? '').toString();
      final ctrl = _ctrls[key];
      if (ctrl != null) form[key] = ctrl.text.trim();
    }
    final r = await ConsoleApi.saveParams(form);
    if (!mounted) return;
    setState(() {
      _msg = (r['输出'] ?? r['message'] ?? '保存完成').toString();
      _dirty = false;
    });
  }

  @override
  Widget build(BuildContext context) {
    final s = Theme.of(context).colorScheme;
    return ListView(
      padding: const EdgeInsets.all(16),
      children: [
        Row(
          children: [
            const Expanded(
              child: Text('平台账号',
                  style: TextStyle(fontSize: 18, fontWeight: FontWeight.w500)),
            ),
            if (_msg.isNotEmpty)
              Flexible(
                child:
                    Text(_msg, style: TextStyle(fontSize: 13, color: s.onSurfaceVariant)),
              ),
            const SizedBox(width: 8),
            FilledButton(
              onPressed: _dirty ? _save : null,
              child: Text(_dirty ? '保存参数' : '没改动'),
            ),
          ],
        ),
        const SizedBox(height: 6),
        Text(_file, style: TextStyle(fontSize: 13, color: s.onSurfaceVariant)),
        if (_path.isNotEmpty) ...[
          const SizedBox(height: 2),
          Text(_path,
              style: TextStyle(
                  fontSize: 11,
                  color: s.onSurfaceVariant.withValues(alpha: 0.7))),
        ],
        const SizedBox(height: 14),
        if (_loading)
          const Center(child: CircularProgressIndicator())
        else if (_fields.isEmpty)
          const EmptyState('没有配置字段')
        else
          CardBox(
            title: '配置字段',
            children: [
              for (final f in _fields)
                if (f['只读'] == true)
                  _readOnlyField(f)
                else
                  _editableField(f),
            ],
          ),
        const SizedBox(height: 8),
      ],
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

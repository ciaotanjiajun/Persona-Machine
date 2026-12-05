/// 插件扩展页 | 核心/插件/ 里都有什么：导入 / 热重载 / 删除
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
  List<Map<String, dynamic>> _plugins = [];
  String _err = '';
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
    final d = await ConsoleApi.plugins();
    if (!mounted) return;
    if (d['ok'] != true) {
      setState(() {
        _loading = false;
        _err = '${d['message'] ?? '拉不到'}';
      });
      return;
    }
    final list = ((d['插件'] as List?) ?? const [])
        .whereType<Map>()
        .map((e) => Map<String, dynamic>.from(e))
        .toList();
    setState(() {
      _loading = false;
      _err = '';
      _plugins = list;
    });
  }

  /// 分组：「名」的斜杠前一段 = 分类；不带斜杠的散件归「其他」
  Map<String, List<Map<String, dynamic>>> _grouped() {
    final groups = <String, List<Map<String, dynamic>>>{};
    for (final p in _plugins) {
      final name = '${p['名'] ?? ''}';
      final cat = name.contains('/') ? name.split('/').first : '其他';
      groups.putIfAbsent(cat, () => []).add(p);
    }
    return groups;
  }

  static String _bytes(dynamic v) {
    final b = (v is num ? v.toDouble() : double.tryParse('$v') ?? 0);
    if (b < 1024) return '${b.toStringAsFixed(0)} B';
    if (b < 1024 * 1024) return '${(b / 1024).toStringAsFixed(1)} KB';
    return '${(b / 1024 / 1024).toStringAsFixed(1)} MB';
  }

  void _toast(String text) {
    ScaffoldMessenger.of(context)
        .showSnackBar(SnackBar(content: Text(text.replaceAll('\n', ' | '))));
  }

  Future<void> _reload(Map<String, dynamic> p) async {
    final d = await ConsoleApi.reloadPlugin('${p['名'] ?? ''}');
    if (!mounted) return;
    _toast('${d['ok'] == true ? (d['输出'] ?? '已重载') : '重载失败：${d['message'] ?? ''}'}');
    if (d['ok'] == true) await _pull();
  }

  Future<void> _delete(Map<String, dynamic> p) async {
    final name = '${p['名'] ?? ''}';
    final yes = await showDialog<bool>(
      context: context,
      builder: (c) => AlertDialog(
        title: Text('删掉「$name」'),
        content: Text('真的把 ${p['文件'] ?? ''} 删掉吗？\n删了就没了。'),
        actions: [
          TextButton(
              onPressed: () => Navigator.of(c).pop(false),
              child: const Text('取消')),
          FilledButton(
              onPressed: () => Navigator.of(c).pop(true),
              child: const Text('删掉')),
        ],
      ),
    );
    if (yes != true || !mounted) return;
    final d = await ConsoleApi.deletePlugin('${p['路径'] ?? ''}');
    if (!mounted) return;
    _toast('${d['ok'] == true ? (d['输出'] ?? '已删除') : '删除失败：${d['message'] ?? ''}'}');
    if (d['ok'] == true) await _pull();
  }

  Future<void> _import() async {
    final name = TextEditingController();
    final link = TextEditingController();
    final yes = await showDialog<bool>(
      context: context,
      builder: (c) => AlertDialog(
        title: const Text('导入插件'),
        content: SizedBox(
          width: 420,
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              TextField(
                controller: name,
                decoration: const InputDecoration(
                  labelText: '文件名',
                  hintText: '分类/名字.py，如 自定义/我的插件.py',
                  border: OutlineInputBorder(),
                  isDense: true,
                ),
              ),
              const SizedBox(height: 12),
              TextField(
                controller: link,
                decoration: const InputDecoration(
                  labelText: '链接',
                  hintText: 'https://… （.py 直链或 GitHub blob 链接）',
                  border: OutlineInputBorder(),
                  isDense: true,
                ),
              ),
            ],
          ),
        ),
        actions: [
          TextButton(
              onPressed: () => Navigator.of(c).pop(false),
              child: const Text('取消')),
          FilledButton(
              onPressed: () => Navigator.of(c).pop(true),
              child: const Text('导入')),
        ],
      ),
    );
    if (yes != true || !mounted) return;
    final d = await ConsoleApi.importPlugin({
      '文件名': name.text.trim(),
      '链接': link.text.trim(),
      '内容': '',
    });
    name.dispose();
    link.dispose();
    if (!mounted) return;
    _toast('${d['ok'] == true ? (d['输出'] ?? '已导入') : '导入失败：${d['message'] ?? ''}'}');
    if (d['ok'] == true) await _pull();
  }

  @override
  Widget build(BuildContext context) {
    final s = Theme.of(context).colorScheme;
    if (_loading && _plugins.isEmpty && _err.isEmpty) {
      return const Center(child: CircularProgressIndicator());
    }
    final groups = _grouped();
    return ListView(
      padding: const EdgeInsets.all(16),
      children: [
        Row(
          children: [
            const Expanded(
              child: Text('插件扩展',
                  style: TextStyle(fontSize: 18, fontWeight: FontWeight.w500)),
            ),
            FilledButton.tonal(
              onPressed: _import,
              child: const Text('导入插件'),
            ),
          ],
        ),
        const SizedBox(height: 14),
        if (_err.isNotEmpty)
          EmptyState('拉取失败：$_err')
        else if (_plugins.isEmpty)
          const EmptyState('还没有插件', icon: Icons.extension_outlined)
        else
          for (final e in groups.entries) ...[
            Padding(
              padding: const EdgeInsets.fromLTRB(4, 6, 0, 10),
              child: Text(e.key,
                  style: TextStyle(
                      fontSize: 12.5,
                      letterSpacing: 0.04,
                      color: s.onSurfaceVariant)),
            ),
            for (final p in e.value) ...[
              CardBox(
                title: '${p['名'] ?? ''}',
                actions: [
                  TextButton(
                      onPressed: () => _reload(p), child: const Text('热重载')),
                  TextButton(
                      onPressed: () => _delete(p), child: const Text('删除')),
                ],
                foot: StatusPill('${p['来源'] ?? ''}',
                    level: '${p['来源']}' == '插件' ? 'on' : ''),
                children: [
                  Text('${p['文件'] ?? ''} · ${_bytes(p['大小'])}',
                      style:
                          TextStyle(fontSize: 12.5, color: s.onSurfaceVariant)),
                ],
              ),
              const SizedBox(height: 12),
            ],
          ],
      ],
    );
  }
}

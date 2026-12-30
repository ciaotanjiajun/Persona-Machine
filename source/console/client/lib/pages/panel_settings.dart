/// 面板设置页 | 这台控制台自己的地址、端口、开关
///
/// 监听地址 / 监听端口 / 自动开浏览器 / 刷新间隔 / 访问令牌（控制台配置.yaml）。
/// 保存走 POST /api/config（只把改动的键发过去，值不动注释）；
/// 重启走 POST /api/restart（重启的是机器人那个 unit）。
library;

import 'dart:async';

import 'package:flutter/material.dart';

import '../api.dart';
import '../main.dart' show Look;
import '../widgets.dart';

class SettingsPage extends StatefulWidget {
  const SettingsPage({super.key, required this.look});
  final Look look;

  @override
  State<SettingsPage> createState() => _SettingsPageState();
}

class _SettingsPageState extends State<SettingsPage> {
  final _hostCtrl = TextEditingController();
  final _portCtrl = TextEditingController();
  final _intervalCtrl = TextEditingController();
  final _tokenCtrl = TextEditingController();
  bool _tokenVisible = false;
  bool _browser = true;

  /// 原值（带类型）：改没改跟它比，只把动过的发上去
  String _initHost = '';
  int _initPort = 0;
  int _initInterval = 0;
  bool _initBrowser = true;
  String _initToken = '';

  bool _ready = false;
  String _err = '';
  bool _dirty = false;
  bool _busy = false;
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
    _hostCtrl.dispose();
    _portCtrl.dispose();
    _intervalCtrl.dispose();
    _tokenCtrl.dispose();
    super.dispose();
  }

  Future<void> _pull() async {
    final d = await ConsoleApi.config();
    if (!mounted) return;
    // config 路由直接回平铺配置，不带 ok；网络错才是 ok:false
    if (d['ok'] == false || d['监听地址'] == null) {
      if (!_ready) setState(() => _err = '${d['message'] ?? '读取设置失败'}');
      return;
    }
    if (_dirty) return; // 正在编辑就不覆盖表单
    setState(() {
      _err = '';
      _ready = true;
      _initHost = '${d['监听地址'] ?? ''}';
      _initPort = int.tryParse('${d['监听端口'] ?? ''}') ?? 0;
      _initInterval = int.tryParse('${d['刷新间隔'] ?? ''}') ?? 0;
      _initBrowser = d['自动开浏览器'] == true;
      _initToken = '${d['访问令牌'] ?? ''}';
      _setText(_hostCtrl, _initHost);
      _setText(_portCtrl, _initPort == 0 ? '' : '$_initPort');
      _setText(_intervalCtrl, '$_initInterval');
      _setText(_tokenCtrl, _initToken);
      _browser = _initBrowser;
    });
  }

  void _setText(TextEditingController c, String v) {
    if (c.text == v) return;
    c.text = v;
    c.selection = TextSelection.collapsed(offset: v.length);
  }

  void _edit(void Function() fn) {
    setState(() {
      fn();
      _dirty = true;
    });
  }

  @override
  Widget build(BuildContext context) {
    final s = Theme.of(context).colorScheme;
    if (!_ready) {
      return Center(
        child: _err.isEmpty
            ? const CircularProgressIndicator()
            : EmptyState(_err, icon: Icons.cloud_off_outlined),
      );
    }
    return ListView(
      padding: const EdgeInsets.all(16),
      children: [
        PageHeader(title: '面板设置', actions: [
          FilledButton(
            onPressed: (_dirty && !_busy) ? _save : null,
            child: Text(_dirty ? '保存参数' : '没改动'),
          ),
        ]),
        const SizedBox(height: 14),
        CardBox(
          title: '面板参数',
          children: [
            Wrap(
              spacing: 14,
              runSpacing: 14,
              children: [
                SizedBox(
                  width: 250,
                  child: TextField(
                    controller: _hostCtrl,
                    decoration: const InputDecoration(labelText: '监听地址'),
                    onChanged: (_) => _edit(() {}),
                  ),
                ),
                SizedBox(
                  width: 250,
                  child: TextField(
                    controller: _portCtrl,
                    decoration: const InputDecoration(labelText: '监听端口'),
                    keyboardType: TextInputType.number,
                    onChanged: (_) => _edit(() {}),
                  ),
                ),
                SizedBox(
                  width: 250,
                  // 开关跟文本框同款 InputDecorator（labelText + 边框），结构一致才能对齐
                  child: InputDecorator(
                    decoration: const InputDecoration(labelText: '自动开浏览器'),
                    child: Row(
                      mainAxisAlignment: MainAxisAlignment.end,
                      children: [
                        Switch(
                          value: _browser,
                          onChanged: (v) => _edit(() => _browser = v),
                        ),
                      ],
                    ),
                  ),
                ),
                SizedBox(
                  width: 250,
                  child: TextField(
                    controller: _intervalCtrl,
                    decoration: const InputDecoration(labelText: '刷新间隔 · 秒'),
                    keyboardType: TextInputType.number,
                    onChanged: (_) => _edit(() {}),
                  ),
                ),
                SizedBox(
                  width: 250,
                  child: TextField(
                    controller: _tokenCtrl,
                    decoration: InputDecoration(
                      labelText: '访问令牌',
                      hintText: '留空＝不校验',
                      suffixIcon: IconButton(
                        tooltip: _tokenVisible ? '隐藏' : '显示',
                        icon: Icon(
                            _tokenVisible
                                ? Icons.visibility_rounded
                                : Icons.visibility_off_rounded,
                            size: 20),
                        onPressed: () => _edit(() => _tokenVisible = !_tokenVisible),
                      ),
                    ),
                    obscureText: !_tokenVisible,
                    enableSuggestions: false,
                    autocorrect: false,
                    onChanged: (_) => _edit(() {}),
                  ),
                ),
              ],
            ),
            const SizedBox(height: 12),
            Container(
              width: double.infinity,
              padding: const EdgeInsets.all(12),
              decoration: BoxDecoration(
                color: s.surfaceContainer,
                borderRadius: BorderRadius.circular(12),
              ),
              child: Text('改监听地址或端口要重启服务才生效；访问令牌存了立刻生效',
                  style: TextStyle(fontSize: 13, color: s.onSurfaceVariant)),
            ),
          ],
        ),
        const SizedBox(height: 14),
        Row(
          children: [
            OutlinedButton(
              onPressed: _busy ? null : _restart,
              style: OutlinedButton.styleFrom(
                foregroundColor: s.error,
                side: BorderSide(color: s.error),
              ),
              child: const Text('重启服务'),
            ),
          ],
        ),
      ],
    );
  }

  Future<void> _save() async {
    final port = int.tryParse(_portCtrl.text.trim());
    final interval = int.tryParse(_intervalCtrl.text.trim());
    final host = _hostCtrl.text.trim();
    if (host.isEmpty || port == null || port < 1 || port > 65535 || interval == null || interval < 0) {
      _snack('请检查监听地址、端口和刷新间隔', false);
      return;
    }
    final vals = <String, dynamic>{
      '监听地址': host,
      '监听端口': port,
      '刷新间隔': interval,
      '自动开浏览器': _browser,
      '访问令牌': _tokenCtrl.text.trim(),
    };
    final changed = <String, dynamic>{};
    for (final e in vals.entries) {
      if (_initOf(e.key) != e.value) changed[e.key] = e.value;
    }
    if (changed.isEmpty) {
      setState(() => _dirty = false);
      return;
    }
    setState(() => _busy = true);
    final r = await ConsoleApi.saveConfig({'值': changed});
    if (!mounted) return;
    setState(() => _busy = false);
    if (r['ok'] != true) {
      _snack('保存失败：${r['message'] ?? ''}', false);
      return;
    }
    final needRestart = changed.containsKey('监听地址') || changed.containsKey('监听端口');
    _snack('已保存${needRestart ? ' | 重启服务后生效' : ''}', true);
    setState(() => _dirty = false);
    _pull();
  }

  dynamic _initOf(String key) => switch (key) {
        '监听地址' => _initHost,
        '监听端口' => _initPort,
        '刷新间隔' => _initInterval,
        '自动开浏览器' => _initBrowser,
        '访问令牌' => _initToken,
        _ => null,
      };

  Future<void> _restart() async {
    final sure = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('重启服务？'),
        content: const Text('正在说的话会断，正在回的这条也会断。她说「少重启」，挑没人的时候再按。'),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(context).pop(false),
            child: const Text('取消'),
          ),
          FilledButton(
            onPressed: () => Navigator.of(context).pop(true),
            style: FilledButton.styleFrom(
              backgroundColor: Theme.of(context).colorScheme.error,
              foregroundColor: Theme.of(context).colorScheme.onError,
            ),
            child: const Text('重启'),
          ),
        ],
      ),
    );
    if (sure != true || !mounted) return;
    setState(() => _busy = true);
    final r = await ConsoleApi.restart();
    if (!mounted) return;
    setState(() => _busy = false);
    _snack(r['ok'] == true ? '${r['输出'] ?? '重启已发出'}' : '重启没发出去：${r['message'] ?? ''}',
        r['ok'] == true);
  }

  void _snack(String text, bool ok) {
    final s = Theme.of(context).colorScheme;
    ScaffoldMessenger.of(context)
      ..hideCurrentSnackBar()
      ..showSnackBar(SnackBar(
        content: Text(text),
        backgroundColor: ok ? null : s.errorContainer,
      ));
  }
}

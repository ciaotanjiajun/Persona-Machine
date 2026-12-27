/// 控制台 API 客户端 | 机器人控制台（persona-machine 控制台）
///
/// 与连接控制台(:8000)共用同一套请求机制（同源、X-Console-Token 鉴权、错误不抛）。
/// 端点面与 服务.py 的 do_GET / do_POST 对齐。
library;

import 'dart:convert';

import 'package:http/http.dart' as http;

class ConsoleApi {
  ConsoleApi._();

  static String baseUrl = '';
  static String _token = '';
  static String _csrf = '';

  static void loadToken() {
    final q = Uri.base.queryParameters;
    _token = (q['令牌'] ?? q['token'] ?? '').trim();
  }

  static Map<String, String> _headers() => {
        if (_token.isNotEmpty) 'X-Console-Token': _token,
        'Accept': 'application/json',
      };

  /// 写操作要带 X-CSRF-Token（服务端 _csrf闸 硬性要求）。
  /// 页面加载时服务端往老 HTML 里下发一把；Flutter 这边没有那道注入，
  /// 就先 GET /api/csrf 取一把，缓存着用（服务端发的有时效，失效了下次重取）。
  static Future<void> _ensureCsrf() async {
    if (_csrf.isNotEmpty) return;
    final d = await get('/api/csrf');
    _csrf = (d['csrf'] ?? '').toString().trim();
  }

  static Uri _uri(String path, [Map<String, String>? query]) =>
      Uri.parse(baseUrl.isEmpty ? path : baseUrl + path).replace(queryParameters: query);

  static Future<Map<String, dynamic>> get(String path,
      [Map<String, String>? query]) async {
    try {
      final r = await http
          .get(_uri(path, query), headers: _headers())
          .timeout(const Duration(seconds: 25));
      return _decode(r);
    } catch (e) {
      return {'ok': false, 'message': '$e'};
    }
  }

  static Future<Map<String, dynamic>> post(String path,
      [Map<String, dynamic>? body]) async {
    await _ensureCsrf();
    try {
      final r = await http
          .post(_uri(path),
              headers: {
                ..._headers(),
                if (_csrf.isNotEmpty) 'X-CSRF-Token': _csrf,
                'Content-Type': 'application/json',
              },
              body: jsonEncode(body ?? const {}))
          .timeout(const Duration(seconds: 30));
      final d = _decode(r);
      // 服务端说缺写操作令牌 = 手里这把过期了：清掉，下一次自动重取
      if (d['ok'] != true &&
          '${d['message'] ?? ''}'.contains('写操作令牌')) {
        _csrf = '';
      }
      return d;
    } catch (e) {
      return {'ok': false, 'message': '$e'};
    }
  }

  static Map<String, dynamic> _decode(http.Response r) {
    try {
      final o = jsonDecode(utf8.decode(r.bodyBytes));
      if (o is Map<String, dynamic>) return o;
      return {'ok': false, 'message': '回包不是 JSON 对象'};
    } catch (e) {
      return {'ok': false, 'message': '回包解析不了：$e'};
    }
  }

  // ---- GET ----

  static Future<Map<String, dynamic>> overview([String persona = '']) =>
      get('/api/overview', {'人格': persona});
  static Future<Map<String, dynamic>> platform([String persona = '']) =>
      get('/api/platform', {'人格': persona});
  static Future<Map<String, dynamic>> chat(String persona, {int limit = 100}) =>
      get('/api/chat', {'人格': persona, '行数': '$limit'});
  static Future<Map<String, dynamic>> logs(String src, int lines, String uin,
          {String plat = '全部', String persona = ''}) =>
      get('/api/logs', {
        '源': src, '行数': '$lines', 'uin': uin, '平台': plat, '人格': persona
      });
  static Future<Map<String, dynamic>> persona(String name) =>
      get('/api/persona', {'人格': name});
  static Future<Map<String, dynamic>> memory(String name) =>
      get('/api/memory', {'人格': name});
  static Future<Map<String, dynamic>> mood(String name) =>
      get('/api/mood', {'人格': name});
  static Future<Map<String, dynamic>> model(String name) =>
      get('/api/model', {'人格': name});
  static Future<Map<String, dynamic>> modelModels(String name,
          {String kind = '大脑', String addr = '', String key = ''}) =>
      get('/api/model/models', {
        '人格': name,
        '类': kind,
        if (addr.isNotEmpty) '址': addr,
        if (key.isNotEmpty) '密钥': key,
      });
  static Future<Map<String, dynamic>> ext(String name) =>
      get('/api/ext', {'人格': name});
  static Future<Map<String, dynamic>> plugins() => get('/api/plugins');
  static Future<Map<String, dynamic>> pluginUI(String name) =>
      get('/api/plugin-ui', {'插件': name});
  static Future<Map<String, dynamic>> params(String name) =>
      get('/api/params', {'人格': name});
  static Future<Map<String, dynamic>> paramsRaw() => get('/api/params/raw');
  static Future<Map<String, dynamic>> config() => get('/api/config');
  static Future<Map<String, dynamic>> monet() => get('/api/monet');
  static Future<Map<String, dynamic>> visit() => get('/api/访问');
  static Future<Map<String, dynamic>> build() => get('/api/build');
  static Future<Map<String, dynamic>> clean() => get('/api/clean');

  // ---- POST ----

  static Future<Map<String, dynamic>> savePersona(Map<String, dynamic> form) =>
      post('/api/persona', form);
  static Future<Map<String, dynamic>> deletePersona(String name) =>
      post('/api/persona-delete', {'名': name});
  static Future<Map<String, dynamic>> personaRun(String name, bool on) =>
      post('/api/persona-run', {'名': name, '开': on});
  static Future<Map<String, dynamic>> testModel(Map<String, dynamic> form) =>
      post('/api/model/test', form);
  static Future<Map<String, dynamic>> sync(Map<String, dynamic> form) =>
      post('/api/同步', form);
  static Future<Map<String, dynamic>> endpoints(Map<String, dynamic> form) =>
      post('/api/endpoints', form);
  static Future<Map<String, dynamic>> saveExt(Map<String, dynamic> form) =>
      post('/api/ext', form);
  static Future<Map<String, dynamic>> importPlugin(Map<String, dynamic> form) =>
      post('/api/plugins/import', form);
  static Future<Map<String, dynamic>> deletePlugin(String path) =>
      post('/api/plugins/delete', {'路径': path});
  static Future<Map<String, dynamic>> reloadPlugin(String name) =>
      post('/api/plugins/reload', {'名': name});
  static Future<Map<String, dynamic>> togglePlugin(Map<String, dynamic> form) =>
      post('/api/plugins/toggle', form);
  static Future<Map<String, dynamic>> saveParams(Map<String, dynamic> form) =>
      post('/api/params', form);
  static Future<Map<String, dynamic>> saveParamsRaw(String text) =>
      post('/api/params/raw', {'内容': text});
  static Future<Map<String, dynamic>> cleanPost() => post('/api/clean', {});
  static Future<Map<String, dynamic>> restart() => post('/api/restart', {});
  static Future<Map<String, dynamic>> saveConfig(Map<String, dynamic> form) =>
      post('/api/config', form);
}

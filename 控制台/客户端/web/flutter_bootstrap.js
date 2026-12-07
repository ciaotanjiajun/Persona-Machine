{{flutter_js}}
{{flutter_build_config}}

// 本地工具页，不走离线缓存：不注册 service worker。
// 否则改完前端刷新还是旧包，看着像"改了没生效"。
_flutter.loader.load();

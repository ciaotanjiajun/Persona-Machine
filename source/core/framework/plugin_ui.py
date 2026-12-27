"""插件 UI Schema —— 插件自己定义 UI，框架只负责加载和显示。

参考 AstrBot 的插件页面机制：插件提供 HTML/JS/CSS，框架加载显示。
这里是 Flutter Web，所以插件提供 **JSON Schema** 描述 UI 结构，框架渲染。

## UI Schema 格式

```json
{
  "段": [
    {
      "标题": "这几件小功能",
      "类型": "chips",
      "数据源": "项",
      "字段": {
        "名": "名",
        "状态": "开"
      }
    },
    {
      "标题": "她攒下什么",
      "类型": "kv",
      "数据源": "计数",
      "字段": {
        "记忆条数": "记忆条数",
        "记过几人": "记过几个人",
        "卡片大小": "记忆卡大小",
        "日记篇数": "日记篇数",
        "日记原稿": "日记原稿",
        "账本条数": "账本条数",
        "经验条数": "经验条数",
        "最后维护": "最后维护"
      }
    }
  ]
}
```

## 类型

- `chips`：状态芯片（如「这几件小功能」）
- `kv`：键值对表格（如「她攒下什么」）
- `progress`：进度条（如「她什么滋味」的感觉）
- `text`：纯文本（如「她什么滋味」的原因）
- `pill`：状态药丸（如「她什么滋味」的心情）

## 数据源

- `项`：插件的小功能列表（来自 `/api/ext`）
- `计数`：记忆计数（来自 `/api/memory`）
- `心情`：心情数据（来自 `/api/mood`）
- `自定义`：插件自己提供的数据（通过 `/api/plugin-ui` 接口）

## 示例

### 记忆学习插件的 UI Schema

```json
{
  "段": [
    {
      "标题": "这几件小功能",
      "类型": "chips",
      "数据源": "项",
      "字段": {
        "名": "名",
        "状态": "开"
      }
    },
    {
      "标题": "她攒下什么",
      "类型": "kv",
      "数据源": "计数",
      "字段": {
        "记忆条数": "记忆条数",
        "记过几人": "记过几个人",
        "卡片大小": "记忆卡大小",
        "日记篇数": "日记篇数",
        "日记原稿": "日记原稿",
        "账本条数": "账本条数",
        "经验条数": "经验条数",
        "最后维护": "最后维护"
      }
    }
  ]
}
```

### 情绪引擎插件的 UI Schema

```json
{
  "段": [
    {
      "标题": "这几件小功能",
      "类型": "chips",
      "数据源": "项",
      "字段": {
        "名": "名",
        "状态": "开"
      }
    },
    {
      "标题": "她什么滋味",
      "类型": "text",
      "数据源": "心情",
      "字段": {
        "文本": "原因"
      }
    },
    {
      "标题": "",
      "类型": "pill",
      "数据源": "心情",
      "字段": {
        "文本": "心情",
        "级别": "心情"
      }
    },
    {
      "标题": "",
      "类型": "progress",
      "数据源": "心情.感觉",
      "字段": {
        "名": "名",
        "值": "值"
      }
    }
  ]
}
```

## 插件怎么提供 UI Schema

在插件的 `_注册能力()` 里注册 `ui_schema`：

```python
def _注册能力():
    from core.framework.capability import 注册能力
    注册能力("记忆学习.ui_schema", {
        "段": [
            {
                "标题": "这几件小功能",
                "类型": "chips",
                "数据源": "项",
                "字段": {"名": "名", "状态": "开"}
            },
            {
                "标题": "她攒下什么",
                "类型": "kv",
                "数据源": "计数",
                "字段": {
                    "记忆条数": "记忆条数",
                    "记过几人": "记过几个人",
                    "卡片大小": "记忆卡大小",
                    "日记篇数": "日记篇数",
                    "日记原稿": "日记原稿",
                    "账本条数": "账本条数",
                    "经验条数": "经验条数",
                    "最后维护": "最后维护"
                }
            }
        ]
    })
```

## 框架怎么加载 UI Schema

1. 从 `/api/ext` 获取插件列表
2. 对每个插件，调用 `/api/plugin-ui?插件=<插件名>` 获取 UI Schema
3. 渲染 UI Schema 里的「段」

## 框架怎么渲染 UI Schema

```dart
Widget _renderSection(Map<String, dynamic> section, Map<String, dynamic> data) {
  final title = section['标题'] as String? ?? '';
  final type = section['类型'] as String? ?? '';
  final dataSource = section['数据源'] as String? ?? '';
  final fields = (section['字段'] as Map?)?.cast<String, dynamic>() ?? {};

  // 根据数据源获取数据
  final sourceData = _getData(dataSource, data);

  // 根据类型渲染
  switch (type) {
    case 'chips':
      return _renderChips(title, sourceData, fields);
    case 'kv':
      return _renderKv(title, sourceData, fields);
    case 'progress':
      return _renderProgress(title, sourceData, fields);
    case 'text':
      return _renderText(title, sourceData, fields);
    case 'pill':
      return _renderPill(title, sourceData, fields);
    default:
      return const SizedBox.shrink();
  }
}
```
"""

# Codex Session Viewer

一个用于本地查看 Codex 会话历史的桌面工具。

## 项目背景

Codex 桌面端 app 中有些 thread 明明还在本地 `sessions` 里，却没有正常出现在左侧会话列表里。

最初排查时，怀疑过索引损坏、编码问题、历史自动删除，但进一步核对后发现，更核心的原因：

- 桌面端按工作目录 `cwd` 过滤 thread
- 已存在的 thread 本体还在，但 UI 不一定会完整显示
- 想继续利用旧 thread 的上下文时，单靠 app 界面并不稳定

## 解决方案

读取本地 `CODEX_HOME` 下的 session 索引和 rollout 文件，展示完整会话。


## 当前功能

- 读取 `session_index.jsonl`(会话索引)
- 扫描 `sessions/` 与 `archived_sessions/` 下的 rollout 文件
- 按 `cwd` 将 thread 分组显示
- 支持按标题、thread id、路径搜索
- 显示 thread 元信息
  - 更新时间
  - `cwd`
  - thread id
  - rollout 路径
  - title history
- 右侧对话区展示 user / assistant 消息
- assistant 消息支持 Markdown 渲染
- 外部链接点击时走系统默认浏览器，不会覆盖当前对话区
- 鼠标悬停链接时，状态栏显示目标 URL

## 技术路线


- `PySide6` 桌面 UI 框架
- `QTreeWidget` 左侧 session 分组栏
- `QWebEngineView` 或 `QTextBrowser` 右侧对话渲染容器
- `markdown` + `pygments` 负责 assistant 消息的 Markdown 与代码块渲染

右侧最初使用的是 `QTextBrowser`，后续升级成“优先使用 `QtWebEngine` WebView，缺失时自动回退到 `QTextBrowser`”的混合方案。

## 运行环境

建议：

- Python 3.10+
- Windows
- 一个本地可访问的 `CODEX_HOME`

安装依赖：

```powershell
python -m pip install -r .\requirements.txt
```

`requirements.txt` 覆盖：

- 本地源码运行所需依赖
- Markdown / 代码高亮依赖
- Windows 下打包 exe 所需依赖

## 启动方式

在当前目录下运行：

```powershell
python .\codex_session_viewer.py --codex-home <YOUR_CODEX_HOME>
```

做一次索引/rollout 自检，不打开 GUI：

```powershell
python .\codex_session_viewer.py --check --codex-home <YOUR_CODEX_HOME>
```

其中 `<YOUR_CODEX_HOME>` 表示你本机实际使用的 Codex 本地数据目录。


## 关于CODEX的Q&A

### 什么是 `CODEX_HOME`

`CODEX_HOME` 可以理解为 Codex 在本机上的“本地数据目录”。 

如果没有手动指定，落在默认位置；如果你配置过环境变量，或在不同入口里改过路径，实际目录也可能不同。

这个 viewer 正是通过读取 `CODEX_HOME` 下的文件来还原本地历史。

### 这个目录里通常保存什么

和本项目关系最密切的是这些：

- `session_index.jsonl`
  - 本地 thread 索引
- `sessions/`
  - 活动 thread 的 rollout 记录
- `archived_sessions/`
  - 已归档 thread 的 rollout 记录

简化理解就是：

- `session_index.jsonl` 像目录清单
- `sessions/` / `archived_sessions/` 像真正的会话内容正文

### Codex 的本地保存逻辑，可以怎么理解

在当前可观察到的行为下，可以把它理解为：

1. 每个 thread 都会有一个唯一 id
2. thread 的元信息会进入 `session_index.jsonl`
3. thread 的详细对话内容会保存在对应 rollout `.jsonl` 文件里
4. thread 是否显示在 app 里，不完全等于“文件是否存在”

也就是说，出现下面这种情况是完全可能的：

- thread 文件还在 `sessions/` 里
- 本地索引也还能搜到
- 但桌面端 app 左侧列表没有把它显示出来

### 为什么会出现“本地还在，但 app 里看不见”

结合这次项目的排查，最常见的原因通常是：

- app 侧按 `cwd` 过滤 thread
- UI 列表展示不完整
- thread 被归档了
- 当前查看的不是同一份 `CODEX_HOME`

所以这个项目的设计前提就是：

- 不把 app 左侧列表视为唯一真相
- 直接读取 `CODEX_HOME` 下的真实索引和 rollout 文件




## 后续可继续改进的方向

- 左侧 session 项做成更完整的自定义卡片
- 右侧增加“仅看 user / 仅看 assistant”过滤
- 支持导出当前 thread 为 Markdown / TXT
- 支持记忆分组展开状态
- 增加更多 thread 元数据统计
- 如果后续需要，也可以把主界面进一步 Web 化

## 总结

`Codex Session Viewer` 的核心价值不在于“重做一个聊天界面”，而在于：

- 把本地真实存在的 Codex thread 从底层文件里可靠读出来
- 用比当前桌面端更稳定的方式展示它们
- 帮助继续利用旧 thread 的上下文

对于“thread 明明没丢，但 app 里就是看不见”的情况，这个工具就是为这种场景做的。

# 抖音自动续火花工具 (Douyin Auto-Fire)

基于开源项目 [`unmev/douyin-auto-fire`](https://github.com/unmev/douyin-auto-fire) 的抖音网页版私信选择器与自动化思路重构，专为 **Windows 本地长期运行** 设计的智能抖音续火花助手。

## 核心特性

- **彻底本地化防风控**：使用 Playwright `launch_persistent_context` 复用本机 Edge/Chrome，独立持久化用户目录（`./browser_profile`），串行处理好友并加入随机等待间隔与拟人化输入节奏；触发登录失效或风控验证立即中止并告警。
- **今日已聊自动跳过**：进入聊天窗口后解析消息气泡归属（`[我]` / `[对方]`）与时间分隔符（支持“刚刚 / X分钟前 / HH:MM / 今天 / 昨天 / 日期”及跨零点歧义保护），当天只要我方发过消息即自动跳过，避免重复打扰。
- **大模型拟人化续火 + 兜底保护**：支持 OpenAI、DeepSeek、阿里云百炼、智谱 AI、Moonshot、Ollama、OpenRouter、硅基流动等 OpenAI 兼容接口，结合最近 5–8 条上下文、当前时段与好友人设生成 15 字以内的真人短消息；接口异常或校验未通过自动无缝降级为稳妥兜底文案。保留 **Dry Run（试跑模式）** 以便安全验证。
- **本地 Web 控制台**：内置 FastAPI + Tailwind CSS + Alpine.js 控制台（`http://127.0.0.1:8765`），支持扫码登录、好友 CRUD 与 AI 预览、模型供应商选择与列表拉取、运行日志实时查看及一键停止后台服务。
- **定时调度与开机静默自启**：支持每日随机时间窗执行、错过时间后的启动/每 15 分钟自动补检，以及基于 `pythonw.exe` 的无终端静默自启。
- **Windows 原生桌面通知**：基于 `winotify` 在登录失效/风控告警、每日续火汇总及严重异常时弹出 Windows 10/11 原生 Toast 通知。

## 快速开始（Windows）

1. 确保已安装 **Python 3.10+** 与 **Microsoft Edge**（或 Google Chrome）。
2. 首次运行双击 `start.bat`（会自动创建 `.venv` 虚拟环境、安装依赖、初始化 `config.yaml` 并打开 `http://127.0.0.1:8765`）。
3. 日常使用可通过桌面快捷方式调用 `.venv\Scripts\pythonw.exe launcher.py`（纯 Python 无黑框静默启动服务并打开控制台）。
4. 在控制台「概览与控制」点击 **打开浏览器扫码登录** 完成一次抖音扫码，随后在「系统设置」配置大模型与定时时间窗，并在「好友管理」添加好友后先点击 **立即试跑 Dry Run** 测试。

## 目录结构

```text
douyin-fire/
├─ start.bat             # 环境初始化与服务启动脚本
├─ launcher.py           # 纯 Python 无黑框静默启动入口（兼容 pythonw）
├─ main.py               # 服务入口（兼容 pythonw 无控制台运行）
├─ config.example.yaml   # 配置模板
├─ requirements.txt
├─ app/
│  ├─ autostart.py       # Windows 开机自启快捷方式管理
│  ├─ browser.py         # 持久化浏览器上下文与互斥锁
│  ├─ config.py          # YAML 配置读写与校验
│  ├─ douyin_bot.py      # 抖音私信自动化与消息列表解析
│  ├─ llm_client.py      # OpenAI 兼容接口调用与输出清洗
│  ├─ logger.py          # 滚动文件日志与内存环形缓冲
│  ├─ notifier.py        # Windows 原生 Toast 通知
│  ├─ runner.py          # 单次续火任务编排
│  ├─ scheduler.py       # APScheduler 每日随机排期与补检
│  ├─ selectors.py       # 集中管理的抖音网页版 DOM 选择器
│  ├─ state.py           # state.json 每日执行台账
│  ├─ time_parser.py     # 抖音聊天时间格式解析
│  └─ web_app.py         # FastAPI 后端接口
├─ web/
│  └─ index.html         # 单文件 Web 控制台前端
└─ tests/
   └─ test_core.py       # 核心逻辑单元测试
```

## 选择器维护说明

抖音网页版前端更新时，只需集中修改 `app/selectors.py` 中对应的多候选 CSS 选择器即可。

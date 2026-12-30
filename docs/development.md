# 开发 · 环境、测试与发布

[← 返回功能首页](../README.md)

## 源码环境准备

需要 **Python 3.8+**。在 Windows (Python 3.8.10) 下推荐使用以下兼容版本命令安装依赖：

```bash
py -m pip install "numpy<1.25" "pillow<10.5" "mss<10" pynput "onnxruntime==1.14.1" "rapidocr-onnxruntime==1.4.4"
```

Python 3.9+ 环境可直接安装：

```bash
pip install mss pillow numpy pynput rapidocr-onnxruntime
```

> **提示**：
> - 脚本已内置 Windows DPI 感知修正，无需手动调整系统缩放。
> - Windows 用户如遇游戏窗口在前台时无法捕获按键，请以**管理员身份**运行终端。
> - macOS 用户首次运行需在「系统设置 → 隐私与安全性」中为终端开启**屏幕录制**和**辅助功能**权限。

## 代码结构与测试

在仓库根目录运行 `python -m mhxy.baotu`，也可以沿用原脚本启动。请保留整个 `mhxy/` 目录。模板、调试截图和 JSON 结果仍相对于启动时的工作目录读写。

- `mhxy/market/` 包含桌面界面、扫描会话、OCR 和比价逻辑。
- `mhxy/capture.py` 负责屏幕区域截图和 Windows DPI 设置。
- `mhxy/ocr.py` 负责创建 RapidOCR 引擎和解析文本结果。需要文字位置的功能可以直接使用引擎返回的原始框坐标。
- `mhxy/baotu/` 包含挖宝图专用逻辑。扫描流程和快捷键在 `scanner.py`，绿字处理在 `recognition.py`，地名匹配在 `locations.py`，模板读写和匹配在 `templates.py`。
## 测试截图放在哪里

新增截图请放在对应的子目录，避免堆在仓库首页。只有第一行的示例图会随集成版发布。

| 目录 | 用途 |
| --- | --- |
| [market](../tests/fixtures/market/) | 5 张随包示例图，含 3 张出售、2 张求购 |
| [market_regression](../tests/fixtures/market_regression/) | 摆摊实测图按 `buy/` 求购、`sell/` 出售分类。历史报告保留原截图文件名，便于核对 |
| [tiandi](../tests/fixtures/tiandi/) | 天罡、地煞名牌 |
| [yacha](../tests/fixtures/yacha/) | 夜叉名牌，系统公告放在 [notices](../tests/fixtures/yacha/notices/) |

在仓库根目录运行 `python -m unittest discover -v`。如需同时验证真实截图的 OCR 结果，请先设置环境变量 `MARKET_OCR_TEST=1`。测试无需启动游戏或授权录屏。

## 发布集成版

将 `windows/VERSION` 中的版本号更新为新的三段数字（例如 `1.0.1`），随代码一起推送到 `main`。普通代码推送不会创建版本。集成版 ZIP 不提交到 Git。

[Windows assistant release](https://github.com/paullin20140930/baotu-helper/actions/workflows/assistant.yml) 会构建便携包，在 Windows 上打开五个页面并检查 OCR 和快捷键自检，成功后将同一份 ZIP 发布到 GitHub Releases。需要启用 GitHub Actions 并允许发布任务写入仓库内容。失败后可在 Actions 页面重新运行或从 main 手动触发，不会覆盖已发布版本。

### 更新测试

便携包须保留 `windows/VERSION` 和固定资产名 `MHXY-Win7-x64.zip`。更新只认该仓库 latest 接口返回的正式三段版本，校验 GitHub 资产 SHA-256 和包内版本。源码运行只支持手动查版本，不会替换源码。运行 `python -m unittest tests.test_update -v` 可离线验证版本比较、下载损坏、解压限制和回滚。Windows CI 另用本次构建的 ZIP 验证更新进程交接。

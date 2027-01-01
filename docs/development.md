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

按[截图目录说明](../tests/fixtures/README.md)分类上传。测试统一从 `tests/fixture_paths.py` 读取目录。集成版只附带 `market/buy` 和 `market/sell` 中的五张示例图。

在仓库根目录运行 `python -m unittest discover -v`。需要覆盖全部实图时，同时设置 `MARKET_OCR_TEST=1` 和 `GEAR_OCR_TEST=1`。测试无需启动游戏或授权录屏。

## 发版前场景验证

每次改动按用户的操作顺序在本地跑一遍关键场景。用临时目录、测试数据库、脱敏截图或模拟的窗口和输入事件覆盖正常流程及异常中断。性能问题按典型库存量、窗口数或刷新频率复现，优先断言耗时操作的调用范围，避免依赖不同机器上的绝对耗时。

发布前回看自上次版本更新以来的所有功能改动，重跑对应测试，记录未覆盖的实机行为。例如仓库用 `.venv/bin/python -m unittest tests.test_warehouse_scale -q` 模拟 6 个角色、2,400 格库存，在有桌面的环境另用 `WAREHOUSE_UI_TEST=1 .venv/bin/python -m unittest tests.test_warehouse -q` 检查界面。

## 发布集成版

将 `windows/VERSION` 中的版本号更新为新的三段数字（例如 `1.0.1`），随代码一起推送到 `main`。普通代码推送不会创建版本。集成版 ZIP 不提交到 Git。

[Windows assistant release](https://github.com/paullin20140930/baotu-helper/actions/workflows/assistant.yml) 会构建便携包，在 Windows 上打开各功能页面并检查 OCR 和快捷键自检，成功后将同一份 ZIP 发布到 GitHub Releases。需要启用 GitHub Actions 并允许发布任务写入仓库内容。失败后可在 Actions 页面重新运行或从 main 手动触发，不会覆盖已发布版本。

### 发布缓存

首次构建会校验依赖并缓存 Python 运行环境和启动器。修改依赖锁文件、构建脚本、启动器源码、图标或打包脚本后会重新构建。每次都从当前提交读取应用代码、版本、识别模板和说明文档。Windows 测试任务使用同次构建上传的测试脚本，只有测试通过的 ZIP 才会发布。

本地运行 `sh windows/prepare.sh` 默认完整构建。如果需要强制刷新 GitHub 缓存，可在工作流中递增缓存键的版本前缀。

### 更新测试

便携包须保留 `windows/VERSION` 和固定资产名 `MHXY-Win7-x64.zip`。更新只认该仓库 latest 接口返回的正式三段版本，校验 GitHub 资产 SHA-256 和包内版本。源码运行只支持手动查版本，不会替换源码。运行 `python -m unittest tests.test_update -v` 可离线验证版本比较、下载损坏、解压限制和回滚。Windows CI 另用本次构建的 ZIP 验证更新进程交接。

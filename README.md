# Wwise 简体中文界面补丁

适合一边看英文教程、一边使用中文界面的 Windows 用户。工具使用电脑上已安装的 Wwise 生成独立的中文副本，可以让 Audiokinetic Launcher 默认打开中文版。**英文原版和工程文件都保留。**

[下载汉化包 ZIP](https://github.com/Nanamichannel/Wwise-Chinese/archive/refs/heads/main.zip) · [交给 AI 安装](#交给-ai-安装) · [自己安装](#自己安装) · [恢复英文](#恢复英文)

## 汉化原则

汉化的目标是让你看懂界面，也能在教程只给出英文名称时找到对应的功能。

- **优先沿用官方译名。** 以 Audiokinetic 中文教程和帮助文档为准。例如，属性面板里的 `Attenuation` 译为“衰减”，内容编辑器里的 `Audio File` 译为“音频文件”。
- **含义明确的内容按场景补译。** 即使教程没讲到某个模块，也会根据按钮的用途、表格的内容和所在面板来翻译。例如，`Clear All Filters` 在性能分析器里译为“清除所有筛选器”，这里的 `Filters` 指筛选条件。
- **保留方便对照教程的英文。** 如果译成全中文会让人难以辨认，就保留英文关键词或缩写。例如，`Switch Editor` 显示为“Switch 编辑器”，`RTPC` 沿用原缩写。
- **保留工程名称和内部标识。** 对象名、事件名和素材文件名保持原样。部分界面文字还用于保存设置或识别快捷键，这些位置也保留英文。

## 支持版本与安装要求

| 支持的完整版本号 | 命令中填写 | 已验证的界面 |
| --- | --- | --- |
| 2024.1.19.9223 | `2024` | 定位、衰减、RTPC、内容编辑器、性能分析器 |
| 2026.1.5.9357 | `2026` | 定位、衰减、音频文件导入器、性能分析会话 |

仅支持表中两个构建及对应的英文原版程序。请先用 Launcher 安装所需版本的 Wwise Authoring。工具需要 **Windows x64 和 64 位 Python 3.10 或更新版本**，只用 Python 标准库。仓库只提供安装脚本和词表，不包含 Wwise 程序、SDK、离线手册或项目素材。

## 交给 AI 安装

把下面整段发给能操作你电脑的 AI。如果安装了两个版本，可以在最后加上“只装 2026 版”或“两个都装”。

```text
请帮我安装 https://github.com/Nanamichannel/Wwise-Chinese 的 Wwise 中文界面补丁。
先阅读 README 和安装脚本，检查 Windows、Python 和 Launcher 中的完整 Wwise 版本号。
用 install.py status 和 plan 检查目标目录与可用空间。只有一个受支持的原版就安装它，
多个版本先确认我要哪一个。保存工程后再退出 Wwise 和 Launcher，不要强制结束进程。
使用 install.py install 在独立目录生成中文副本并切换 Launcher，保留英文原版。
安装后用 status 验证并告诉我中文副本位置和恢复命令。不要打开或升级我的工程。
遇到不支持的版本或已有汉化，请停止并说明原因，不要绕过校验。
```

## 自己安装

1. [下载 ZIP](https://github.com/Nanamichannel/Wwise-Chinese/archive/refs/heads/main.zip) 并完整解压。在能看到 `install.py`、`engine.py` 和 `data` 的目录打开 PowerShell。
2. 查看安装状态和所需空间。下面以 2026 为例，安装 2024 时将命令末尾的 `2026` 换为 `2024`。

```powershell
python --version
python install.py status
python install.py plan 2026
```

3. 核对来源和目标路径。保存工程，完全退出 Wwise、WwiseConsole 和 Audiokinetic Launcher 后运行以下命令。

```powershell
python install.py install 2026
python install.py status
```

4. 看到“中文副本”后，重新打开 Launcher，在 **Wwise** 页选择对应版本并启动。看到“工程、编辑、视图”等中文菜单就说明切换成功。无需打开旧版工程验证。

如果系统用 `py` 启动 Python，可以将命令中的 `python` 换成 `py -3`。

### 选安装位置

默认在英文安装目录旁创建 `Wwise-zh-CN-完整版本号`。**整个安装目录都会复制一次**，包括已安装的 SDK、插件和文档。实际空间以 `plan` 结果为准。原目录不可写或空间不足时，用 `--target` 选择一个尚不存在、你有写入权限的目录。

```powershell
python install.py plan 2026 --target "D:\Audio\Wwise-CN-2026"
python install.py install 2026 --target "D:\Audio\Wwise-CN-2026"
```

### 只生成中文版，保留 Launcher 的英文入口

如果 Launcher 没找到原版，可以手动指定含有 `install-entry.json` 和 `Authoring` 的安装根目录。按实际情况修改下面两条路径。

```powershell
python install.py install 2024 --standalone --source "D:\Audio\Wwise2024.1.19.9223" --target "D:\Audio\Wwise-CN-2024"
```

直接打开副本里的 `Authoring\x64\Release\bin\Wwise.exe` 即可。若原版已在 Launcher 登记，之后也可以用 `activate` 切换。

## 恢复英文

关闭 Wwise 和 Launcher，运行对应年份的恢复命令，再重新启动 Launcher。

```powershell
python install.py restore 2026
python install.py status
```

恢复只切换当前版本的启动路径，中文副本会保留。要再次启用，填写之前安装的中文副本根目录。

```powershell
python install.py activate 2026 --target "D:\Audio\Wwise-CN-2026"
```

每次切换前，工具会将 `%APPDATA%\WwiseLauncher\Json\knownInstalls.json` 备份到同目录下的 `wwise-zh-cn-backups`，并打印备份路径。若使用了 `--standalone` 且没有切换入口，直接从 Launcher 启动原版即可。

## 使用须知

- 这是社区制作的非官方补丁。工具会更改**副本**的界面资源、部分程序与 DLL 中的显示文字以及本地帮助。改过的文件可能无法通过原厂数字签名验证。不要关闭系统保护或跳过版本校验。
- 更新 Wwise、增删 SDK 或插件前，建议先恢复英文入口。工具遇到已存在的目标目录会停止。构建中断时，检查终端打印的临时目录，确认无误后再清理。
- 两版都用测试工程验证过，生成的 SoundBank 与对应原版一致。尚未逐项测试所有插件和界面。若发现漏译，可在 [Issues](https://github.com/Nanamichannel/Wwise-Chinese/issues) 附上完整版本号、面板位置和遮去个人信息的截图。

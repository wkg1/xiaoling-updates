# 小灵 · Windows x64 更新

当前稳定版 **0.6.0**

修复长语音说完后未发送的问题，增加可编辑的长语音听写。支持确认后将单个文件移入回收站、使用 WinGet 更新指定软件。加入可关闭的更新提醒与签名增量更新。

## 已经安装小灵

已装 0.6.0 或更高版本的用户可以在小灵内开启联网，前往设置检查更新。看到版本说明并确认后，只下载变动的程序文件。界面更新可直接刷新，其他程序改动会提示重启。关闭联网后不再检查。

使用 0.5.0 或 0.5.1 的用户请先退出小灵，从下方获取一次性升级包。请核对校验值，将压缩包解压到单独的空目录，运行其中的“升级小灵.cmd”，按提示选择原来的“小灵.exe”。升级到 0.6.0 后可在应用内检查后续版本。

[下载 0.5.x → 0.6.0 的旧版升级包](https://github.com/wkg1/xiaoling-updates/raw/refs/heads/main/upgrade/xiaoling-0.6.0-win-x64.zip)

升级包 SHA-256  为 8e35ad2f62740b1902dfdc2ca56dc33767570ee0b8bad2bde1f44f543a521059

## 首次使用

请向原发布者索取 Windows x64 纯净版。这里仅保存签名版本清单、必要的增量文件和旧版升级工具。不要把本仓库的源码压缩包当作完整应用。

首次引入更新公钥时请通过可信渠道核对升级包。之后由应用验证签名和每个文件的 SHA-256。GitHub 可见常规下载请求，不需要上传对话、记忆或工作区内容。

## 源码和许可

小灵应用代码基于 Super Agent Party，按 GNU AGPLv3 提供。说明和许可见 [LICENSE](LICENSE) 以及完整包中的“授权与来源”。各文件按内容散列保存，清单 payload 解码后的 files 列出程序相对路径。回收站组件源文件为 Recycle.cs，可在程序根目录运行以下 PowerShell 命令重新编译。

    & "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe" /nologo /noconfig /t:exe /platform:x64 /optimize+ /debug- /codepage:65001 /reference:System.dll /out:Recycle-rebuilt.exe native\Recycle.cs

仓库不含完整模型、桌宠素材、用户数据库或发布私钥。

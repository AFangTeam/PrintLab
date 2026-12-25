# PrintLab macOS 应用

应用安装位置：`/Applications/PrintLab.app`。这是本机工作室的独立AppKit/WKWebView窗口，有专属Dock图标和正常的Mac窗口、菜单与快捷键。

- 默认打开 `http://127.0.0.1:8018/#/printer`。
- 启动时检查工作室健康状态；离线时尝试启动已有 `com.afang.printlab.studio` 服务。成功后唤起已有Bambuddy服务。使用 `launchctl kickstart`，没有 `-k`，不会为了打开窗口强制重启运行中的服务。
- 退出或关闭应用窗口不关闭工作室/打印服务。无需让应用保持前台。
- ⌘1–5 依次打开打印机、模型、项目、收藏、耗材。⌘R 重新连接。工作室菜单可打开浏览器或项目文件夹。
- 第三方页面、Bambuddy和下载在系统浏览器打开；主窗口只加载本机8018端口及内置状态页。应用不包含打印机或API密钥，不自行下发打印。

## 图标与重建

`DrawIcon.swift` 是可修改的原生矢量绘制源，延续网页的立方体标识；配色深绿、米白，立方体侧面带打印层线。

`Assets/PrintLab-1024.png` 是主图，`Assets/PrintLab.iconset` 包含16–1024像素适配，`Assets/PrintLab.icns` 是应用图标。

运行 `Harness/macos/build.sh` 使用本机Apple Swift编译器、AppKit和WebKit生成 `Runtime/macos-build/PrintLab.app`，本机临时签名并校验。将生成应用复制到 `/Applications/PrintLab.app`。更新现有应用前先退出它、保留旧包；不覆盖运行中的应用。该包只用于此Mac，未做公开分发签名或公证。

工作室网页仍来自原项目并随其升级。App独立保存窗口与网页偏好，不修改系统浏览器设置。

## 本机验收（2026-10-25）

已在访达「应用程序」看到专属图标并通过⌘O打开；独立窗口、项目图册快捷键和真实三维模型显示已目视检查。后台WebKit暂停动画时原先没有首帧，已在查看器补上模型载入后直接绘制并保留缓冲，避免空白。最终应用没有保留临时诊断脚本。图标/窗口证据在 `Runtime/evidence/macos-app/`。

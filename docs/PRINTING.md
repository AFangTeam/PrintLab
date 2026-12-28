# 打印能力与首次验证

## 首版的设备适配

PrintLab 工作台可在未连接设备时启动。接入 Bambuddy 后提供状态、材料与打印历史。本候选版已扩展官方模板解析与离线切片检查，A1、A1 mini、P1S、P2S、X1 Carbon 的 0.4 mm PLA 官方切片与独立文件检查已在 Mac 执行通过。相应硬件发送仍待现场验证。

| 路线 | 当前范围 |
| --- | --- |
| 官方 Studio，由 Codex 操作界面 | Agent 打开具体切片包，核对机型、板型、材料与发送选项，使用 PrintLab 的批准与单次预约记录，点击一次发送后读回设备。需要当前 Codex 具备桌面控制能力。 |
| 工作台按钮调用本机发送助手 | 中文 Studio 02.08.02.61、X2D、0.4 mm、单主料 PLA/PETG、AMS 左主喷嘴、纹理 PEI、单盘。需要 macOS 14+、用户登录且桌面解锁、辅助功能与屏幕读取权限。 |
| 工作台按钮提交 Bambuddy 模型队列 | Mac/Windows 共用 HTTP 发送代码，支持 A1、A1 Mini、P1S、P2S、X1C 的 AMS 路线。PrintLab 完成准备、切片与批准，把精确的 `.gcode.3mf` 交给 Bambuddy；Bambuddy 选择任意匹配机型的打印机并管理清板、设备状态、存储卡与物理装料。默认暂存等待在 Bambuddy 手动启动，可显式选择 ASAP 或“仅在上一次打印成功后启动”。耗材颜色匹配为建议，不阻断入队。 |
| 历史原生 MCP 发送 | 发布首版未提供可执行客户端。来源和独立安装边界见 DEPENDENCIES.md。 |

**A1 无 AMS / Ext 外挂：** v0.4.2 的通用 Mac 窗口助手支持读取、恢复、打开切片及发送准备页；最终自动发送仍不属于 X2D 适配器或 Bambuddy AMS 队列的支持范围。按 [窗口控制说明](STUDIO_COMPUTER_USE.md) 接续。不能伪造 AMS 映射或打印回执。

模型队列不绑定具体 `printer_id`。提交前只核对本地批准、切片指纹、Bambuddy 版本兼容性、写入凭据和至少一台活跃的同机型打印机；设备 `IDLE`、`FAILED`、HMS、清板保持、存储卡、物理 AMS 布局和队列占用不会阻断准备或入队。多个不同任务与无关队列项可以并存；单个任务仍受回执、活动状态和结果不明保护。未知上传、入队或读回结果必须先对账，禁止换通道重发。

## 默认发送路线与后备方案

优先选择「官方 Studio 切片 → PrintLab 检查与批准 → Bambuddy 发送」。先核对本版适配范围、实际机型和供料方式，再推荐授权。Bambuddy 支持某种设备，不代表 PrintLab 已接好同一种发送方式。

配置权限前，Codex 先运行只读路线判断：

```bash
./Harness/bin/printlab dispatch-plan --model A1 --feeding external
# 已确认使用 AMS 时才选择 ams
./Harness/bin/printlab dispatch-plan --model A1 --feeding ams
```

机型省略时读取本机设备档案，档案不代表实时状态。供料未知时返回待确认，不猜测 AMS。已有用户选择通过 `--bambuddy-permission granted` 或 `declined` 接续；用户要求保留云功能时加 `--keep-cloud`。这些参数记录本次已知条件，不授予权限。命令不连接设备、不修改任务，也不证明可以开始打印。

推荐授权时，说清下面两件事：

- **Bambuddy 控制权限：** 使用专用写入凭据，按安装版本授予文件上传与队列管理所需权限。PrintLab 不调用 Bambuddy 的队列启动接口，因此队列路线不需要启动任务权限。保留原有只读凭据。能读取设备不代表能发送打印。
- **打印机连接设置：** 按实际机型和固件核对 LAN Only / Developer Mode 要求。先说明对 Handy 云打印和云端功能的影响，再让用户选择。电脑的「完全访问」不等于打印机已授权，不能据此自动改变网络模式。[Bambuddy 官方说明](https://wiki.bambuddy.cool/reference/printers/)

| 实际情况 | 下一步 |
| --- | --- |
| 本版支持这套机型和供料方式，授权齐全，预检通过 | 通过 PrintLab 的 `bambuddy_queue` 发送，保留同一任务记录。 |
| 用户拒绝授权、需要保留云功能，或本版尚未适配 | 直接准备官方 Studio 后备路线，不要求用户反复排障。 |
| 连接或权限检查失败，且还没有上传、排队或发送 | 根据具体错误做一轮检查；仍不可用时准备 Studio 后备路线。 |
| 已产生上传、队列或启动请求，结果不明 | 先核对原回执、队列和设备。禁止另建任务换通道重发。 |
| Studio 自动控制缺权限或失败 | 建议授予实际控制程序所需的系统权限；用户拒绝或一次窗口恢复无效时，交接人工发送。 |

换通道前确认旧任务没有发送，且没有仍可启动的待发队列项。需要取消旧队列时，按已有授权处理并读回结果。旧记录保留，新任务关联旧任务及换通道原因，重新绑定通道和具体批准。仍然无法确定旧任务结果时，停止发送。

Studio 后备路线优先复用已核对的切片包。Mac 专用助手需要辅助功能与屏幕读取权限；Codex 桌面控制权限按其实际提示处理。只推荐缺少的权限，不要求给所有程序开放权限。具体操作见 [窗口控制说明](STUDIO_COMPUTER_USE.md)。

人工后备时，把准确文件路径、目标设备、板型和材料交给用户。用户确认清板后，在 Studio 中点击一次发送。记录这是人工操作，再查询实际任务；不要伪造自动发送回执。切片错误、材料不匹配、设备报警或清板未确认，换通道也不能绕过。

**当前 A1 / Ext 限制：** Bambuddy 上游有外挂料支持，但 PrintLab v0.4.3 的队列适配器仍要求 AMS。A1 无 AMS 直接走 Studio 后备，不为这条未接好的通道要求用户先切换网络模式。升级 v0.4.2 只新增窗口助手，不能承诺解决 A1 / Ext 自动发送。[Bambuddy 队列说明](https://wiki.bambuddy.cool/features/print-queue/)

## 独立离线检查

安装程序独立下载 bambu-printer-mcp 1.1.33。工作台预检和官方 Studio 预约通过公开 MCP 文件检查接口核对相同 SHA-256 与盘号；不会传入设备凭据、调用发送工具或启动打印。PrintLab 自身的官方模板、载料及温度检查继续执行。检查成功只证明文件检查通过，仍须核验实时设备、材料、授权及发送助手。

## 准备一次具体打印

1. Codex 根据当前版本、选定材料、板型、喷嘴和机器生成切片包，保存模型和切片 SHA。
2. 展示真实模型、关键尺寸、分盘、材料映射、预计耗时与用量。
3. 使用者确认打印这一版，并确认打印板清洁空置。当前流程校验 30 分钟有效期。
4. 使用 `printlab approve --help`、`printlab submit --help` 确认当前参数。`submit` 默认预检，真实执行需要明确 `--execute`。
5. 发送后使用任务 ID 读回设备，核对实际出料和首层，再等待完成与实物检查。出现超时或回执不明时先对账。

## 设置工作台发送助手

在仓库根目录运行以下命令。`build` 将专用助手安装到本机 `/Applications`，需要 Swift 命令行工具及相应目录写入权限。

```bash
./Harness/bin/printlab studio-bridge build
./Harness/bin/printlab studio-bridge capability
```

使用者选择启用系统权限后，再运行 `./Harness/bin/printlab studio-bridge permissions`，按 macOS 提示授予专用助手权限。随后重跑 `capability` 检查实际状态。`Runtime/config.json` 的 `studio_printer_name` 必须与 Studio 设备名一致。Agent 应读取窗口中的准确名称，并核对 Studio 所选设备与目标设备的序列号。Bambuddy 中的别名可能不同，不能直接代填。缺少名称时，`capability` 会报告配置缺项。

任务超出支持范围时，按具体提示核对并使用官方 Studio 界面工作流。首次配置完成后，使用者仍需对实际设备、材料与打印结果进行验证。

## 远程使用

默认服务仅监听本机 127.0.0.1。需要私人远程访问时，可自行配置 Tailscale 并把自己的地址写入 `tailscale_ip`，再重启服务。本机已登录、未锁屏与实体清板条件仍适用。请在可信私人网络使用工作台，连接规则在 `Harness/serve.py` 中。

连接模式与手机/电脑/Agent 的具体路径见 [连接与控制指南](CONNECTIONS.md)。

## 配置跨平台模型队列路线

先使用 `workspace profiles --model 机型` 找到实际官方预设，解析机型、工艺和材料配置后由 PrintLab 使用 Bambu Studio CLI 切片。Bambuddy 接收已切片的 `.gcode.3mf`，不负责切片。

队列任务使用 `mapping.transport = "bambuddy_queue"` 和 `use_ams: true`，不绑定 `printer_id`，不要求物理 AMS 映射、FTS 证据或设备卡型号匹配。任务从所选打印板的 `slice_info.config` 推导 `filament_requirements`（槽号、类型、颜色、变体、用量与支撑标记），并绑定从切片机型规范化的 `target_model`。

在 `Runtime/config.json` 中可保存队列默认策略：

```json
"queue": {
  "force_color_match": true,
  "manual_start": true,
  "require_previous_success": false
}
```

`approve` 默认使用已保存的 `force_color_match`，也可用 `--force-color-match` / `--no-force-color-match` 覆盖并写入批准指纹。`submit` 默认只做预检；`--manual-start`（默认）让队列项等待用户在 Bambuddy 手动启动，`--asap` 让 Bambuddy 调度器在匹配设备可用时启动，`--require-previous-success` / `--no-require-previous-success` 控制上次成功打印门槛，`--stage-only` 是手动暂存的别名且不能与 `--asap` 同用。命令行与工作台标志只影响本次操作，不改写 `Runtime/config.json`。

强制颜色匹配只按类型、颜色和变体/`tray_info_idx` 构造 `filament_overrides`，不绑定库存卷号；关闭时不发送覆盖项。PrintLab 不发送 `ams_mapping`，也不调用 `/queue/{id}/start`。Bambuddy 负责为队列项分配具体打印机并核对物理耗材。

预检、批准、提交和读回是可分离步骤：批准绑定内容，提交时选择调度策略。批准队列任务仍需明确打印授权，但不需要清板确认，也不设 30 分钟过期；旧的具体打印机队列批准不会迁移，需要重新切片和批准。批准后修改切片、版本、目标机型、耗材要求或强制颜色匹配需要重新批准。

干跑与工作台会只读查询同机型已装耗材和 Bambuddy 库存作为建议。缺失权限、端点不可用、Spoolman 模式或新耗材未登记只显示说明，不阻断切片、批准或入队。

提交前先写本地 `dispatch.json` 回执，再上传文件并创建队列项，然后读回核对文件、机型、板号、策略和覆盖项。首次网络写入后的任何失败或读回不一致都保留已知编号并标记 `dispatch_unknown`，不自动重试。核对队列项时允许 `printer_id` 从空变为已分配，并只观察被分配设备的实时状态；不执行固定设备就绪、清板、AMS 映射或耗材绑定检查。完成状态不等于实物验收，仍需使用者确认打印结果。

机型证据见 [支持范围](MACHINE_SUPPORT.md)，异常处理见 [排障与经验接续](TROUBLESHOOTING.md)。

如果冷启动后的设备卡暂时只显示 `X2D 0.4mm`，助手会在任务名和设备名一致时刷新一次设备卡，然后重新核对完整的双喷嘴信息、料位和打印选项。刷新后仍不匹配会返回错误。错误设备、错误任务和遮挡窗口的系统提示均需先处理。

助手通过本次请求独有的回执确认执行结果。缺少回执、启动异常或发送结果未知时，先核对设备和工作台记录。未知的发送结果保留在记录中，禁止自动再次发送。

## 模型队列的读回与对账

模型队列提交后读回唯一队列项，核对文件、目标机型、板号、`manual_start`、`require_previous_success`、`use_ams`、耗材校验/注入/完成确认选项及强制颜色覆盖。手动模式停留在 `staged_awaiting_manual_start`；ASAP 进入 `submitted`，可由 Bambuddy 保持等待、分配打印机或直接开始打印。`waiting_reason` 与 `filament_short` 作为观察记录，不视为错误。对账不会调用启动接口，也不会因无关队列项存在而阻止提交。

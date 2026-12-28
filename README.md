# SmartPick 智能装配工位物料拣选与防错仿真

这是 **BIT 2026-2027 秋季学期《工业物联与现场总线》课程结课项目**的可运行代码与仿真证据包。

项目面向多品种、小批量人工装配工位，使用 Python 标准库模拟 **1 个 Modbus RTU 主站、6 个智能料盒节点和 1 条 RS-485 总线**。系统通过重量寄存器判断取料数量，使用灯光和蜂鸣器状态提示操作结果，并提供浏览器交互界面、通信帧查看、故障注入、生产记录和 JSON 导出功能。

## 运行环境

- Windows、macOS 或 Linux
- Python 3.10 及以上
- Chrome、Edge 或其他现代浏览器
- 不需要安装第三方 Python 包，不需要真实串口，也不需要联网

## 一键启动

在本目录双击 `run_demo.cmd`，或者在 PowerShell 中执行：

```powershell
Set-Location .\smartpick_release
powershell -ExecutionPolicy Bypass -File .\run_demo.ps1
```

浏览器会自动打开：

```text
http://127.0.0.1:8765
```

默认端口为 `8765`。如果该端口已经被占用，服务会自动选择一个可用端口并打开实际地址，命令行也会显示切换后的端口。

如果没有自动打开，请在浏览器中手动输入上述地址。保持命令行窗口运行，关闭服务时按 `Ctrl+C`。

也可以直接进入 `app` 目录启动：

```powershell
Set-Location .\app
python -B -X utf8 .\server.py --open
```

### 更换端口或波特率

```powershell
powershell -ExecutionPolicy Bypass -File .\run_demo.ps1 -Port 8766 -Baud 9600
```

支持 `9600` 和 `19200` bit/s，默认值为 `19200` bit/s。

## 推荐演示流程

1. 在“拣料工作台”选择 `P01`，点击“启动任务”。
2. 依次点击 A 至 F 料盒的“取齐”，等待重量稳定和指示灯更新。
3. 六个料盒全部变绿后，点击“完成任务”。
4. 进入“总线通信”查看 03 读寄存器和 06 写单寄存器帧。
5. 进入“实时监测”查看重量、库存和轮询曲线。
6. 进入“故障调试”注入 CRC、断线、波动或错料故障。
7. 进入“生产记录”查看完成任务和操作事件，可导出 JSON 记录。

“取齐”按钮用于模拟一次取出当前所差数量。“取出 1 件”和“放回 1 件”用于模拟人工动作，适合演示少取、多取和离线恢复。

## 验收复核

验收脚本会独立运行阶段 2–4 的确定性场景，并更新 `app/evidence` 下的 CSV 结果：

```powershell
Set-Location .\app
python -B -X utf8 .\acceptance.py
```

正常情况下，19200 bit/s 和 9600 bit/s 两档速率的 T01–T11、R01–R11 场景均显示“通过”。已有的截图、通信帧、重量记录和验收表位于 `app/evidence`。

## 目录结构

```text
smartpick_release/
├─ app/
│  ├─ server.py       本机 HTTP/WebSocket 服务
│  ├─ smartpick.py    主站、配方、取料判定和故障处理
│  ├─ config.py       料盒、配方和故障配置
│  ├─ protocol.py     CRC16、Modbus RTU 帧级工具
│  ├─ rtu.py          虚拟总线和节点
│  ├─ acceptance.py   自动验收脚本
│  ├─ index.html      页面入口
│  ├─ app.js          五个交互页面
│  ├─ style.css       页面样式和响应式布局
│  └─ evidence/       验收 CSV、通信记录、重量记录和页面截图
├─ run_demo.cmd       Windows 双击启动入口
├─ run_demo.ps1       PowerShell 启动入口
├─ LICENSE            MIT 许可证
└─ .gitignore         Python 和本地运行文件忽略规则
```

## 仿真边界

项目模拟了 Modbus RTU 帧、CRC16、寄存器读写、重量换算、稳定判断、异常重试和故障状态。当前版本没有进行真实 RS-485 电气层测试、真实称重传感器标定或长期数据库部署。所有设备和数据均为软件仿真。

本发布目录只包含系统代码、网页资源和仿真证据，不包含课程报告、规格文档或个人身份信息。


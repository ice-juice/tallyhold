# TallyHold

*本机到期账本：服务器续费与信用卡订阅扣费，Telegram / 邮件 / Bark 提醒，数据只留本地。*

Windows 本机可视化资产管理：资产清单、月均/年化支出、续费与余额提醒、信用卡订阅扣费。M0–M5 为本地网页；M6 用同一套后端与前端做桌面窗口 + 托盘包装。

## 浏览器启动

```powershell
cd D:\coding_program\tools\tallyhold
.\start.ps1
```

打开 [http://127.0.0.1:8000](http://127.0.0.1:8000)。健康检查：`http://127.0.0.1:8000/api/health`。

开发（可选）：后端 `python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --reload`，前端 `cd frontend; npm run dev`（Vite 代理 `/api`）。

## 桌面模式（M6）

不要与 `start.ps1` 同时抢 `8000` 端口。若 8000 已有本软件在跑，桌面会接入已有后端，退出时不会杀掉外部进程。

```powershell
cd D:\coding_program\tools\tallyhold
python desktop.py
```

- 启动后拉起 uvicorn（`127.0.0.1:8000`），窗口加载已有 Web UI。
- **关闭窗口会退到托盘**，后端继续运行。
- 托盘：显示运行状态、打开窗口、退出。退出时停止本进程拉起的后端。
- 只要后端：`python desktop.py --server-only`。
- 启动后直接进托盘、不弹窗口：`python desktop.py --minimized`（开机自启动用这个）。

### 开机自启动

设置页的「开机自启动」开关即时生效，不用点保存。它写的是 `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` 下的 `TallyHold` 项，命令行带 `--minimized`，所以登录后直接进托盘。

状态只认注册表，不入库 —— 否则在任务管理器里禁用了启动项，库里还显示开着。换过安装目录后旧启动项会被标成失效，关掉再打开开关即可指向当前程序。安装包里的那个勾选框写的是同一个注册表项，两边不会各说各话。开发模式（没打包）没有固定的程序路径，开关会被禁用并给出原因。

## 打包 exe

```powershell
.\build-desktop.ps1
```

产物在 `dist\tallyhold\tallyhold.exe`（绿色免安装目录）。脚本不会打包 `data\secrets.enc`、`data\cards.enc`、`.local.key`、`app.db`。首次运行在 exe 旁创建 `data\`。

每次都会重新构建前端；要复用现有 `frontend\dist` 加 `-SkipFrontend`。

## 打包安装程序

需要先装一次 Inno Setup 6：

```powershell
winget install --id JRSoftware.InnoSetup -e
```

```powershell
.\build-desktop.ps1 -Installer
```

产物在 `dist\installer\tallyhold-setup-<版本>.exe`，脚本 `installer\tallyhold.iss`。

### 改版本号

Python 侧的唯一来源是 `backend/app/config.py` 的 `APP_VERSION`，`main.py` 和 `desktop.spec`（exe 的版本资源，右键属性能看到）都从它取。另外两处读不到 Python，要一起改：

- `frontend/package.json` 和 `frontend/package-lock.json`（顶层与 `packages[""]` 两个字段）
- `installer/tallyhold.iss` 的 `MyAppVersion`

漏改会被 `backend/tests/test_version.py` 拦下来。

- **按用户安装**，默认装到 `%LOCALAPPDATA%\Programs\TallyHold`，不需要管理员权限。程序要在 exe 旁写 `data\`，所以不要装到 `C:\Program Files\`。
- 可选勾选：桌面图标、开机自启动。
- 卸载**不会**删除 `{app}\data`，账本和通知密钥都留着。卸载会移除自启动注册表项，不管它是安装时勾的还是后来在设置页开的。

## 信用卡扣费管理

持卡账户 → 信用卡 → 订阅扣费 → 每期扣费，四级结构，和资产模块各自独立。

- **扣费计划**：订阅按周 / 月 / 季 / 年推进，启动和每天 09:00 自动补齐未来几期。月末日自动对齐短月（31 日 → 2 月 28 日）。
- **扣费前预提醒**：进入提前提醒窗口后，每张卡每天一条汇总通知，列出窗口内每笔扣费。**余额够不够都会发**，余额只决定文案里是「余额充足」还是「缺口 USD x，请充值」。提前天数按 订阅 → 卡 → 全局设置 取值。
- **到期确认**：计划日到了不自动判定结果。记录进入「待确认扣费」队列，应用内点 已扣费 / 未扣费 / 跳过本期，也支持批量。未确认的次日继续提醒。
- **取消订阅**：取消当月已生成的计划保留（仍需确认），次月起不再生成、不再提醒，历史记录全部保留。
- **卡余额**：单值覆盖式更新，填当前最新余额即可，不记流水，只用于判断是否够下一轮扣费。
- **统计**：按周（ISO 周）/ 月 / 年统计每张卡，并汇总所有卡。已扣费按实际扣费日落桶，待扣费按计划日落桶，未扣费与已跳过两边都不计入。可导出 Excel。

### 卡号存放

完整卡号**不入数据库**，加密存在本机 `data\cards.enc`（Windows 用 DPAPI 绑定当前用户）。数据库里只有末四位。卡号不进 Excel 导出、不进通知正文、不进通知日志、不进打包产物。不保存 CVV、有效期和支付密码。

> DPAPI 密文绑定当前 Windows 用户和本机，重装系统或换账户后 `data\cards.enc` 无法解开（数据库仍可用，只是卡号丢失，末四位还在）。卡号请自己另留一份离线备份。


## 测试

```powershell
python -m pytest
```

数据文件在 `data\app.db`。不保存服务器或服务商密码。通知密钥加密存在本机 `data\secrets.enc`（Windows DPAPI），不入库、不进导出、不进打包。

# GCM 启动器（Decky 插件）

GCM 启动器将**官方 Windows 版 Game Cheats Manager Portable（便携版）**安装到用户目录，并在 Steam 中创建一个非 Steam 游戏快捷方式，通过 Proton 启动 GCM。修改器在 GCM 内下载，再通过 CheatDeck 随对应的游戏启动。

本插件不对 GCM 进行逆向工程，不调用其私有数据服务，也不附带原生 Linux 实现。

## 目录结构

```text
gcm-launcher/
├── main.py                 # Decky 后端入口
├── plugin.json             # Decky 插件信息
├── py_modules/
│   ├── vdf/                # 随插件附带的 ValvePython/vdf（MIT）
│   └── gcm_launcher_backend/
│       ├── service.py      # 后端服务接口
│       ├── installer.py    # 便携版 ZIP 的安装与更新
│       ├── shortcuts.py    # shortcuts.vdf 管理
│       ├── launcher.py     # Proton 启动脚本生成
│       ├── proton.py       # 查找已安装的 Proton
│       ├── releases.py     # GitHub Release 接口
│       └── paths.py        # 用户目录中的数据路径
├── src/index.tsx           # React 页面
├── package.json
└── rollup.config.js
```

运行数据保存在 `~/.local/share/gcm-launcher/`：

* `gcm/` — 官方 GCM 文件（`gcm/Game Cheats Manager.exe`）
* `prefix/` — GCM 专用的 Proton 运行目录
* `bin/gcm-launcher` — Steam 快捷方式使用的启动脚本
* `config.json`、`downloads/`、`logs/`、`backups/`

## 开发

后端测试：

```bash
cd ..
.venv/bin/python -m pytest gcm-launcher/tests -q
```

生成页面（需要 pnpm）：

```bash
cd gcm-launcher
pnpm install
pnpm run build
```

开发环境中手动安装到 Decky：

```bash
mkdir -p ~/homebrew/plugins/GCM-Launcher
cp -r gcm-launcher/* ~/homebrew/plugins/GCM-Launcher/
```

完整插件 ZIP（用于分发）的目录结构：

```text
dist/index.js
dist/relink/
artwork/
LICENSE
NOTICE
THIRD-PARTY-NOTICES.txt
licenses/
sources/
main.py
py_modules/
plugin.json
package.json
```

## 使用方法

1. 打开插件，点击**安装官方 GCM**，从 GitHub Releases 下载最新的便携版 ZIP。
2. 选择一个 Proton 版本（优先检测 GE-Proton）。
3. 点击**创建 Steam 快捷方式**。插件会同时给这个非 Steam 快捷方式添加竖封面、横封面、详情页背景、透明字标和图标，然后完整重启一次 Steam。旧快捷方式可以点**补齐 Steam 封面与图标**，不用删掉重加。已有图像不会被覆盖。
4. 在 Steam 游戏库中启动 **Game Cheats Manager**。
5. 在 GCM 内下载修改器，然后在 CheatDeck 中为游戏选择 `~/.local/share/gcm-launcher/prefix/.../GCM Trainers/` 下的 Trainer.exe。

## 美术资产

图片源文件在 `defaults/artwork/`，安装后位于 `artwork/`，离线应用，不访问外部图片服务。`promo.png` 用于宣传，不写入 Steam。需要重新导出时，可在有 CairoSVG 的 Python 环境执行 `python tools/build_artwork.py`。

## 许可证

打包时请保留 [第三方声明](defaults/THIRD-PARTY-NOTICES.txt)、许可文本和重建所需的源文件。该说明列出了 Decky API、React Icons、Babel、Font Awesome 图标及 Python 组件的来源和许可。

插件代码采用 GPL-3.0-or-later，与本仓库一致。随插件附带的 `py_modules/vdf` 采用 MIT 许可证（见 `py_modules/VDF-LICENSE`）。GCM 本体在使用时从上游下载，不随本插件分发。

## v1.0.0 安装与升级

从 GitHub Releases 获取插件 ZIP。Decky 的开发者设置中选择“从 ZIP 安装插件”，无需解压。升级前可留存原插件 ZIP；回退时用同名旧版 ZIP 覆盖插件，保留 GCM 和 Proton 数据。

- 从旧版升级时，可点击一次当前 Proton 来更新启动脚本，再点「补齐 Steam 封面与图标」补齐空白项，不需重建快捷方式。在新增／移除快捷方式或补齐图像后，完全退出并重启 Steam。
- 关闭 GCM 再检查更新。上游发布的 ZIP 必须能验证 SHA-256，验证或安装失败时保留旧安装；成功更换后上一版保存在 `gcm.previous` 下，独立 Proton 前缀不动。
- 新的修改器导出存放在 `~/GCM-Trainers/名称-来源标识/`；已有旧路径不删除，若希望 CheatDeck 用新路径，需要重新选择一次。只在源目录恰好有一个非安装／卸载 EXE 时将导出副本命名为 `Trainer.exe`（不复制第二个 EXE）；多入口不会猜。已验证归插件管理且未手改的 rc.1 导出会在下次同步时原地去重，原始下载不变。用户自己改动的导出目录原样保留。
- 手动实测：检查安装、重启后快捷方式、切换 Proton 后再次启动、离线单机导出识别。出现异常时记下系统渠道、Decky/Proton 版本和插件错误。不要使用联机游戏或反作弊绕过来验收。

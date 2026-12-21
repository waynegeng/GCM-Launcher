import { ButtonItem, PanelSection, PanelSectionRow, staticClasses } from "@decky/ui";
import { callable, definePlugin, toaster } from "@decky/api";
import { useEffect, useState } from "react";
import { FaGamepad, FaDownload, FaSyncAlt, FaTrash } from "react-icons/fa";

type ProtonOption = {
  root: string;
  name: string;
  display: string;
};

type Status = {
  installed: boolean;
  version: string;
  latest: { tag: string; name: string } | null;
  latest_error: string;
  shortcut: boolean;
  shortcut_appid: number | null;
  proton_options: ProtonOption[];
  proton_path: string;
  trainer_dir: string;
  export_dir: string;
  log_file: string;
  home: string;
  backend_error?: string;
};

const title = "GCM 启动器";
const errorMessage = (summary: string, error: unknown) =>
  `${summary}\n原始错误：${String(error)}`;

const fetchStatus = callable<[], Status>("status");
const installGCM = callable<[], { version: string; exe: string; changed: boolean }>("install");
const updateGCM = callable<[], { version: string; exe: string; changed: boolean }>("update");
const chooseProton = callable<[root: string], { proton_path: string }>("set_proton");
type ShortcutResult = {
  appid: number;
  shortcuts_path: string;
  restart_required: boolean;
  artwork_added: string[];
  artwork_warnings: string[];
};
const createShortcut = callable<[], ShortcutResult>("ensure_shortcut");
const deleteShortcut = callable<[], { removed: boolean }>("remove_shortcut");
const syncTrainers = callable<[], { game: string; trainer: string; warning?: string }[]>("sync_trainers");

function Content() {
  const [status, setStatus] = useState<Status | null>(null);
  const [busy, setBusy] = useState<boolean>(false);

  const refresh = async () => {
    setBusy(true);
    try {
      const result = await fetchStatus();
      if (result.backend_error) {
        throw new Error(result.backend_error);
      }
      setStatus(result);
    } catch (error) {
      toaster.toast({ title, body: errorMessage("获取状态失败。", error) });
    } finally {
      setBusy(false);
    }
  };

  useEffect(() => {
    refresh();
  }, []);

  const run = async <T,>(
    successMessage: string | ((value: T) => string),
    failureMessage: string,
    operation: () => Promise<T>
  ) => {
    setBusy(true);
    try {
      const result = await operation();
      toaster.toast({
        title,
        body: typeof successMessage === "function" ? successMessage(result) : successMessage,
      });
    } catch (error) {
      toaster.toast({ title, body: errorMessage(failureMessage, error) });
    } finally {
      setBusy(false);
      await refresh();
    }
  };

  const installed = status?.installed ?? false;
  const shortcut = status?.shortcut ?? false;
  const hasProton = (status?.proton_options.length ?? 0) > 0;

  return (
    <PanelSection title={title}>
      {installed && (
        <PanelSectionRow>
          <ButtonItem
            layout="below"
            disabled={busy}
            onClick={() => run(
              (items: Awaited<ReturnType<typeof syncTrainers>>) => {
                if (items.length === 0) return "没有找到可同步的修改器。";
                const warnings = items.filter((item) => item.warning);
                const ready = items.filter((item) => item.trainer).length;
                return warnings.length ? `可用 ${ready} 项，${warnings.length} 项需检查：${warnings[0].game}，${warnings[0].warning}`
                  : `同步完成：${ready} 项可用。`;
              },
              "同步修改器失败。", () => syncTrainers()
            )}
          >
            <FaDownload /> 同步修改器
          </ButtonItem>
        </PanelSectionRow>
      )}
      <PanelSectionRow>
        <div style={{ color: "#b8b8b8", marginBottom: "8px" }}>
          {status
            ? installed
              ? `已安装：${status.version || "版本未知"}`
              : "尚未安装官方 GCM。"
            : busy
              ? "正在获取状态…"
              : "暂时无法获取状态。"}
        </div>
      </PanelSectionRow>

      {!installed && (
        <PanelSectionRow>
          <ButtonItem
            layout="below"
            disabled={busy || !hasProton}
            onClick={() => run("GCM 安装完成。", "安装 GCM 失败。", () => installGCM())}
          >
            <FaDownload /> 安装官方 GCM
          </ButtonItem>
        </PanelSectionRow>
      )}

      {installed && (
        <>
          <PanelSectionRow>
            <ButtonItem
              layout="below"
              disabled={busy}
              onClick={() => run(
                (result: { changed: boolean; version: string }) => result.changed
                  ? `GCM 已更新到 ${result.version}。`
                  : `保留当前版本 ${result.version}，无需更新。`,
                "检查并更新 GCM 失败。",
                () => updateGCM()
              )}
            >
              <FaSyncAlt /> 检查并更新
            </ButtonItem>
          </PanelSectionRow>
          <PanelSectionRow>
            <ButtonItem
              layout="below"
              disabled={busy}
              onClick={() =>
                run(
                  (result: ShortcutResult) => {
                    const summary = shortcut
                      ? result.artwork_added.length ? "已补齐缺少的 Steam 图像。" : "没有需要补齐的 Steam 图像。"
                      : "Steam 快捷方式已创建。";
                    if (result.artwork_warnings.length) return `${summary} 部分图像未能添加。`;
                    return summary + (result.restart_required ? "重启 Steam 后查看。" : "");
                  },
                  shortcut ? "补齐 Steam 图像失败。" : "创建 Steam 快捷方式失败。",
                  () => createShortcut()
                )
              }
            >
              {shortcut ? "补齐 Steam 封面与图标" : "创建 Steam 快捷方式"}
            </ButtonItem>
          </PanelSectionRow>
          <PanelSectionRow>
            <ButtonItem
              layout="below"
              disabled={busy || !shortcut}
              onClick={() =>
                run("Steam 快捷方式已移除。", "移除 Steam 快捷方式失败。", () => deleteShortcut())
              }
            >
              <FaTrash /> 移除 Steam 快捷方式
            </ButtonItem>
          </PanelSectionRow>
        </>
      )}

      <PanelSection title="Proton 版本">
        {status?.proton_options.map((option) => (
          <PanelSectionRow key={option.root}>
            <ButtonItem
              layout="below"
              disabled={busy}
              onClick={() =>
                run(
                  `下次启动将使用 ${option.display}。`,
                  "选择 Proton 失败。",
                  () => chooseProton(option.root)
                )
              }
            >
              {status.proton_path === option.root ? "✓ " : ""}
              {option.display}{status.proton_path === option.root ? "（点击重新应用）" : ""}
            </ButtonItem>
          </PanelSectionRow>
        ))}
        {!hasProton && (
          <PanelSectionRow>
            <div style={{ color: "#b8b8b8" }}>未检测到已安装的 Proton。</div>
          </PanelSectionRow>
        )}
      </PanelSection>

      {installed && status && (
        <PanelSection title="修改器同步">
          <PanelSectionRow>
            <div style={{ color: "#b8b8b8" }}>
              <div>修改器原始目录</div>
              <div style={{ overflowWrap: "anywhere" }}>{status.trainer_dir}</div>
            </div>
          </PanelSectionRow>
          <PanelSectionRow>
            <div style={{ color: "#b8b8b8", overflowWrap: "anywhere" }}>
              同步到 {status.export_dir}。只有一个明确入口时，导出副本使用 Trainer.exe，
              不重复保留原名；遇到多个 EXE 不猜入口。旧导出和手工修改过的目录保持原样。
            </div>
          </PanelSectionRow>
        </PanelSection>
      )}

      <PanelSectionRow>
        <ButtonItem layout="below" disabled={busy} onClick={() => refresh()}>
          <FaGamepad /> 刷新状态
        </ButtonItem>
      </PanelSectionRow>
    </PanelSection>
  );
}

export default definePlugin(() => {
  console.log("GCM Launcher frontend loaded");
  return {
    name: "GCM Launcher",
    titleView: <div className={staticClasses.Title}>{title}</div>,
    content: <Content />,
    icon: <FaGamepad />,
    onDismount() {
      console.log("GCM Launcher frontend unloading");
    },
  };
});

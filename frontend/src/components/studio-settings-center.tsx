import { useEffect, useRef } from "react";
import { ArrowUpRight, Bot, ChevronRight, Moon, Palette, Sun, X } from "lucide-react";
import { settingsSections } from "../settings-navigation";

export function StudioSettingsCenter({
  appearance, onAppearanceChange, onClose, onOpenModels, onOpenAdvanced,
}: {
  appearance: "light" | "dark";
  onAppearanceChange: (next: "light" | "dark") => void;
  onClose: () => void;
  onOpenModels: () => void;
  onOpenAdvanced: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    const target = dialog.current;
    if (!target) return;
    target.showModal();
    return () => { if (target.open) target.close(); };
  }, []);

  return (
    <dialog ref={dialog} className="studio-settings-modal studio-settings-compact"
      aria-label="RoAgent 设置"
      onCancel={(event) => { event.preventDefault(); onClose(); }}>
      <header className="studio-settings-compact-header">
        <h2>设置</h2>
        <button type="button" className="studio-settings-dismiss"
          aria-label="关闭设置" onClick={onClose}>
          <X size={18} aria-hidden="true" />
        </button>
      </header>
      <div className="studio-settings-compact-body">
        <div className="studio-settings-row">
          <strong className="studio-settings-row-label">
            <Palette size={17} aria-hidden="true" />
            {settingsSections[0].label}
          </strong>
          <div className="studio-settings-appearance" role="group" aria-label="设置颜色模式">
            <button type="button" aria-pressed={appearance === "light"}
              className={appearance === "light" ? "selected" : ""}
              onClick={() => onAppearanceChange("light")}>
              <Sun size={15} aria-hidden="true" /> 浅色
            </button>
            <button type="button" aria-pressed={appearance === "dark"}
              className={appearance === "dark" ? "selected" : ""}
              onClick={() => onAppearanceChange("dark")}>
              <Moon size={15} aria-hidden="true" /> 深色
            </button>
          </div>
        </div>
        <button type="button" className="studio-settings-compact-link"
          onClick={onOpenModels}>
          <span className="studio-settings-row-label">
            <Bot size={17} aria-hidden="true" />
            {settingsSections[1].label}
          </span>
          <ChevronRight size={17} aria-hidden="true" />
        </button>
      </div>
      <footer className="studio-settings-compact-footer">
        <button type="button" onClick={onOpenAdvanced}>
          观察台 <ArrowUpRight size={14} aria-hidden="true" />
        </button>
      </footer>
    </dialog>
  );
}

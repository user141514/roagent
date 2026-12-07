import { useEffect, useRef, useState } from "react";

/** Browser and Electron share this accessible, unprivileged dialog layer. */
function useModal() {
  const ref = useRef<HTMLDialogElement | null>(null);
  useEffect(() => {
    const target = ref.current;
    if (!target) return;
    target.showModal();
    return () => { if (target.open) target.close(); };
  }, []);
  return ref;
}

export function StudioConfirmDialog({
  title, description, confirmLabel = "确认", destructive = false,
  onConfirm, onCancel,
}: {
  title: string;
  description: string;
  confirmLabel?: string;
  destructive?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  const ref = useModal();
  return (
    <dialog ref={ref} className="studio-native-dialog" aria-label={title}
      onCancel={(event) => { event.preventDefault(); onCancel(); }}>
      <form onSubmit={(event) => { event.preventDefault(); onConfirm(); }}>
        <strong>{title}</strong>
        <p>{description}</p>
        <div className="studio-native-dialog-actions">
          <button type="button" onClick={onCancel}>取消</button>
          <button type="submit" className={destructive ? "danger" : "primary"}>
            {confirmLabel}
          </button>
        </div>
      </form>
    </dialog>
  );
}

export function StudioInputDialog({
  title, description, initialValue = "", label, minLength = 1,
  maxLength = 2048, confirmLabel = "确认", onSubmit, onCancel,
}: {
  title: string;
  description?: string;
  label: string;
  initialValue?: string;
  minLength?: number;
  maxLength?: number;
  confirmLabel?: string;
  onSubmit: (value: string) => void;
  onCancel: () => void;
}) {
  const ref = useModal();
  const [value, setValue] = useState(initialValue);
  const id = useRef("studio-native-dialog-input");
  return (
    <dialog ref={ref} className="studio-native-dialog" aria-label={title}
      onCancel={(event) => { event.preventDefault(); onCancel(); }}>
      <form onSubmit={(event) => {
        event.preventDefault();
        if (value.trim().length >= minLength) onSubmit(value.trim());
      }}>
        <strong>{title}</strong>
        {description ? <p>{description}</p> : null}
        <label htmlFor={id.current}>{label}</label>
        <input id={id.current} aria-label={label} autoFocus
          type="text" maxLength={maxLength} value={value}
          spellCheck={false} onChange={(event) => setValue(event.target.value)} />
        <div className="studio-native-dialog-actions">
          <button type="button" onClick={onCancel}>取消</button>
          <button type="submit" className="primary"
            disabled={value.trim().length < minLength}>
            {confirmLabel}
          </button>
        </div>
      </form>
    </dialog>
  );
}

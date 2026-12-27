import { useEffect, useRef } from "react";

/** Modal confirmation with exactly two buttons (used by Logout, D12; reused by alert deletion in Session 4). */
export default function ConfirmDialog({ open, message, confirmLabel, cancelLabel, onConfirm, onCancel }) {
  const cancelRef = useRef(null);

  useEffect(() => {
    if (!open) return undefined;
    cancelRef.current?.focus();
    const esc = (e) => e.key === "Escape" && onCancel();
    document.addEventListener("keydown", esc);
    return () => document.removeEventListener("keydown", esc);
  }, [open, onCancel]);

  if (!open) return null;
  return (
    <div className="fixed inset-0 z-[90] flex items-center justify-center bg-navy-950/45 px-4" onMouseDown={onCancel}>
      <div
        role="alertdialog"
        aria-modal="true"
        aria-label={message}
        onMouseDown={(e) => e.stopPropagation()}
        className="w-full max-w-[420px] rounded-2xl bg-white p-7 shadow-[0_20px_50px_rgba(12,27,51,0.3)]"
      >
        <p className="text-[18px] font-medium text-ink">{message}</p>
        {/* Button order as written in the spec: confirm first, then Cancel. */}
        <div className="mt-7 flex justify-end gap-3">
          <button
            type="button"
            onClick={onConfirm}
            className="min-w-[96px] rounded-xl bg-primary px-5 py-2.5 text-[16px] font-medium text-white hover:bg-[#155bd0]"
          >
            {confirmLabel}
          </button>
          <button
            ref={cancelRef}
            type="button"
            onClick={onCancel}
            className="min-w-[96px] rounded-xl border border-slate-300 px-5 py-2.5 text-[16px] font-medium text-ink hover:bg-slate-50"
          >
            {cancelLabel}
          </button>
        </div>
      </div>
    </div>
  );
}

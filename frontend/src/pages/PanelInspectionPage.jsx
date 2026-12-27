import { useCallback, useEffect, useRef, useState } from "react";
import { useOutletContext } from "react-router-dom";
import {
  Camera, ChartNoAxesColumnIncreasing, Check, ImageIcon, LoaderCircle, Percent, RefreshCw, Search, ShieldCheck, Trash2,
  TriangleAlert,
} from "lucide-react";
import PageHeader from "../components/PageHeader.jsx";
import ConfirmDialog from "../components/ConfirmDialog.jsx";
import { analyzeImage, confirmFault } from "../api/inspections.js";
import { getSystemSettings } from "../api/settings.js";
import { fmtPct, NA } from "../utils/format.js";
import { INSPECTION, UPLOAD_MAX_MB } from "../utils/texts.js";

const ALLOWED_TYPES = ["image/jpeg", "image/png", "image/webp"];
const ALLOWED_EXT = /\.(jpe?g|png|webp)$/i;
// The loading card stays at least this long so that it is readable; the result is never invented.
export const MIN_LOADING_MS = 600;

function isValidImage(file) {
  if (!file || file.size <= 0 || file.size > UPLOAD_MAX_MB * 1024 * 1024) return false;
  return file.type ? ALLOWED_TYPES.includes(file.type) : ALLOWED_EXT.test(file.name);
}

function newRequestId() {
  if (globalThis.crypto?.randomUUID) return globalThis.crypto.randomUUID();
  return `${Date.now().toString(16)}-${Math.random().toString(16).slice(2, 14)}`;
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// Column template of the upload section: the preview and Analyze Image on the left, Replace/Delete on the right.
const GRID = "grid grid-cols-1 gap-x-6 md:grid-cols-[minmax(0,1fr)_170px]";
// Session 15: every card of the page (upload section, loading, failure, uncertain and result cards) has the same
// width, corner radius, padding, shadow and spacing, so they read as one design.
const CARD = "mt-6 rounded-[22px] p-5 shadow-[0_6px_20px_rgba(20,40,75,0.08)] ring-1 sm:p-6";

/**
 * Panel Inspection (spec §9.4). States: initial -> image selected -> analyzing -> result (or failure).
 * Analysis never starts by itself. Classification comes from the backend (ImageClassifier). Since
 * Session 11 it is the trained image model: class and confidence (the model's probability) come from
 * the photo's content (C100). With image_classifier: filename it is the Phase 1 file-name rule with a
 * demonstration confidence, 88.0-98.0 (C59).
 */
export default function PanelInspectionPage() {
  const outlet = useOutletContext() ?? {};
  const setBellCount = outlet.setAlertCount;
  const cameraInput = useRef(null);
  const galleryInput = useRef(null);
  const [file, setFile] = useState(null);
  const [previewUrl, setPreviewUrl] = useState(null);
  const [fileError, setFileError] = useState(null);
  const [phase, setPhase] = useState("idle"); // idle | analyzing | result | failed
  const [result, setResult] = useState(null);
  const [failMessage, setFailMessage] = useState(null);
  // Session 16: the panel the photo shows (1..panel count from System Settings); its result replaces only that
  // panel's previous condition.
  const [panelCount, setPanelCount] = useState(1);
  const [panelNumber, setPanelNumber] = useState(1);

  useEffect(() => {
    let alive = true;
    getSystemSettings()
      .then((s) => { if (alive && Number.isInteger(s?.panel_count) && s.panel_count > 0) setPanelCount(s.panel_count); })
      .catch(() => {}); // without the settings only Panel 1 can be chosen; the server checks the number anyway
    return () => { alive = false; };
  }, []);
  useEffect(() => { if (panelNumber > panelCount) setPanelNumber(1); }, [panelCount, panelNumber]);

  // Release the preview URL when it is replaced or the page closes.
  useEffect(() => () => previewUrl && URL.revokeObjectURL(previewUrl), [previewUrl]);

  const select = useCallback((e) => {
    const chosen = e.target.files?.[0];
    e.target.value = ""; // choosing the same file again still fires a change
    if (!chosen) return;
    if (!isValidImage(chosen)) {
      setFileError(INSPECTION.invalidFile); // the current selection stays as it was
      return;
    }
    setFileError(null);
    setFile(chosen);
    setPreviewUrl(URL.createObjectURL(chosen));
    setPhase("idle");
    setResult(null);
    setFailMessage(null);
  }, []);

  const reset = useCallback(() => {
    setFile(null);
    setPreviewUrl(null);
    setFileError(null);
    setPhase("idle");
    setResult(null);
    setFailMessage(null);
  }, []);

  const analyze = async () => {
    if (!file || phase === "analyzing") return;
    setPhase("analyzing");
    setFailMessage(null);
    try {
      const [res] = await Promise.all([analyzeImage(file, newRequestId(), panelNumber), sleep(MIN_LOADING_MS)]);
      setResult(res);
      setPhase("result");
      if (Number.isInteger(res?.active_count)) setBellCount?.(res.active_count);
      outlet.checkChanges?.(); // refresh at once after the user's own action (spec §10)
    } catch (err) {
      // Unreachable server: the connection message. Otherwise the analysis-failed text (or the server's
      // file-validation message). The selected image stays; nothing was stored.
      const msg = err?.kind === "network" ? err.message
        : [INSPECTION.invalidFile, INSPECTION.notAPanel, INSPECTION.panelInvalid(panelCount)].includes(err?.message)
          ? err.message : INSPECTION.failed;
      setFailMessage(msg);
      setPhase("failed");
    }
  };

  const busy = phase === "analyzing";
  const hasImage = !!file;
  const sourceBtn = "flex h-[52px] items-center justify-center gap-3 rounded-xl px-6 text-[17px] font-medium disabled:opacity-60";

  return (
    <div className="mx-auto w-full max-w-[1150px]">
      <PageHeader page="inspection" />

      {/* Hidden file inputs: Take Photo opens the camera on phones; Gallery is a normal image chooser. */}
      <input ref={cameraInput} type="file" accept="image/*" capture="environment" className="hidden" onChange={select} data-testid="camera-input" />
      <input ref={galleryInput} type="file" accept="image/jpeg,image/png,image/webp" className="hidden" onChange={select} data-testid="gallery-input" />

      <section data-testid="upload-card" className={`${CARD} bg-white ring-slate-200/60`}>
        <div className={GRID}>
          <div className="flex flex-col gap-3 sm:flex-row sm:gap-5">
            <button type="button" disabled={busy} onClick={() => cameraInput.current?.click()} className={`${sourceBtn} bg-primary text-white hover:bg-[#155bd0] sm:min-w-[260px]`}>
              <Camera className="h-6 w-6" strokeWidth={2} aria-hidden="true" />
              {INSPECTION.takePhoto}
            </button>
            <button type="button" disabled={busy} onClick={() => galleryInput.current?.click()} className={`${sourceBtn} border-2 border-primary/70 bg-white text-primary hover:bg-[#eef4fe] sm:min-w-[290px]`}>
              <ImageIcon className="h-6 w-6" strokeWidth={2} aria-hidden="true" />
              {INSPECTION.chooseGallery}
            </button>
          </div>
          <div />

          <label className="mt-4 flex items-center gap-3 text-[17px] font-medium text-ink md:col-start-1">
            {INSPECTION.panelLabel}
            <select value={panelNumber} disabled={busy} onChange={(e) => setPanelNumber(Number(e.target.value))}
              data-testid="panel-select"
              className="h-[44px] min-w-[140px] rounded-xl border border-slate-300 bg-white px-3 text-[16px] text-ink disabled:opacity-60">
              {Array.from({ length: panelCount }, (_, i) => i + 1).map((n) => (
                <option key={n} value={n}>{INSPECTION.panelName(n)}</option>
              ))}
            </select>
          </label>

          {fileError && (
            <p role="alert" className="mt-3 text-[15px] font-medium text-danger md:col-start-1">{fileError}</p>
          )}

          <div className="mt-4 md:col-start-1">
            {previewUrl ? (
              <div className="flex h-[230px] items-center justify-center overflow-hidden rounded-2xl bg-slate-100 sm:h-[260px]">
                <img src={previewUrl} alt={INSPECTION.previewAlt} className="h-full w-full object-contain" data-testid="preview" />
              </div>
            ) : (
              <div className="flex h-[230px] flex-col items-center justify-center gap-3 rounded-2xl border-2 border-dashed border-slate-300 bg-slate-50 text-slate-500 sm:h-[260px]" data-testid="empty-frame">
                <ImageIcon className="h-12 w-12" strokeWidth={1.4} aria-hidden="true" />
                <p className="text-[17px]">{INSPECTION.noImage}</p>
              </div>
            )}
          </div>

          {hasImage && (
            <div className="mt-4 flex flex-row gap-3 md:flex-col md:justify-center md:gap-5">
              <button type="button" disabled={busy} onClick={() => galleryInput.current?.click()} className="flex h-[54px] flex-1 items-center justify-center gap-2.5 rounded-xl border border-slate-300 bg-white text-[17px] font-medium text-ink shadow-sm hover:bg-slate-50 disabled:opacity-60 md:flex-none">
                <RefreshCw className="h-5 w-5" strokeWidth={2.4} aria-hidden="true" />
                {INSPECTION.replace}
              </button>
              <button type="button" disabled={busy} onClick={reset} className="flex h-[54px] flex-1 items-center justify-center gap-2.5 rounded-xl border border-[#f3b9b4] bg-[#fdeceb] text-[17px] font-medium text-[#d93025] hover:bg-[#fbdedb] disabled:opacity-60 md:flex-none">
                <Trash2 className="h-5 w-5" strokeWidth={2.2} aria-hidden="true" />
                {INSPECTION.delete}
              </button>
            </div>
          )}

          {hasImage && (
            <button type="button" disabled={busy} onClick={analyze} className="mt-4 flex h-[52px] items-center justify-center gap-3 rounded-xl bg-primary text-[17px] font-medium text-white hover:bg-[#155bd0] disabled:opacity-60 md:col-start-1">
              <Search className="h-6 w-6" strokeWidth={2.2} aria-hidden="true" />
              {INSPECTION.analyze}
            </button>
          )}
        </div>
      </section>

      {/* Loading and result cards: same width and card style as the upload section above. */}
      <div>
        {busy && (
          <section role="status" data-testid="loading-card" className={`${CARD} flex flex-col items-center bg-[#f1f6fd] text-center ring-[#d9e5f7]`}>
            <LoaderCircle className="h-11 w-11 animate-spin text-primary" strokeWidth={2.4} aria-hidden="true" />
            <p className="mt-2 text-[20px] font-semibold text-ink">{INSPECTION.analyzingTitle}</p>
            <p className="text-[16px] text-slate-600">{INSPECTION.analyzingText}</p>
          </section>
        )}

        {phase === "failed" && (
          <section role="alert" data-testid="failure-card" className={`${CARD} bg-[#fde2e0] text-[17px] font-medium text-danger ring-[#f6c3bf]`}>
            {failMessage}
          </section>
        )}

        {phase === "result" && result?.outcome === "uncertain" && (
          <UncertainResult result={result} previewUrl={previewUrl} onReset={reset} />
        )}

        {phase === "result" && result && result.outcome !== "uncertain" && (
          <ResultCard result={result} previewUrl={previewUrl} onReset={reset} onConfirmed={() => outlet.checkChanges?.()} />
        )}
      </div>
    </div>
  );
}

/**
 * The result of a valid analysis (spec §9.4; Session 15 order): the class, then the DAMAGE PERCENTAGE (the estimated
 * affected share of the panel surface, never the confidence) with its fixed description, then the confidence score.
 * Clean is always 0 %; Electrical Fault has no percentage. An Electrical Fault can be confirmed independently here.
 * Session 16: the panel number, and the recommendation directly below the damage percentage (only above 5 %).
 */
function ResultCard({ result, previewUrl, onReset, onConfirmed }) {
  const [confirmed, setConfirmed] = useState(!!result.fault_confirmed);
  const [asking, setAsking] = useState(false);
  const [confirmError, setConfirmError] = useState(null);
  const damage = result.damage;
  const pct = damage?.pct;
  const estimated = typeof pct === "number" && result.class_name !== "Clean";
  const canConfirm = result.class_name === "Electrical Fault" && result.stored && Number.isInteger(result.inspection_id)
    && result.affected_area !== null;

  const doConfirm = async () => {
    setAsking(false);
    setConfirmError(null);
    try {
      const res = await confirmFault(result.inspection_id);
      setConfirmed(!!res?.fault_confirmed);
      onConfirmed?.();
    } catch (err) {
      setConfirmError(err?.kind === "network" ? err.message : err?.message || INSPECTION.confirmFailed);
    }
  };

  return (
    <section data-testid="result-card" className={`${CARD} bg-[#e5f6ea] ring-[#bfe5ca]`}>
      <div className="flex flex-col gap-5 sm:flex-row sm:items-center">
        <div className="flex items-center gap-5">
          <span className="flex h-[60px] w-[60px] shrink-0 items-center justify-center rounded-full bg-[#2fa24f]">
            <Check className="h-9 w-9 text-white" strokeWidth={3.4} aria-hidden="true" />
          </span>
          <span className="hidden h-24 w-px bg-[#b7d9c1] sm:block" aria-hidden="true" />
          {previewUrl && (
            <img src={previewUrl} alt={INSPECTION.resultAlt} className="h-[120px] w-[180px] shrink-0 rounded-xl object-cover" data-testid="result-thumbnail" />
          )}
        </div>
        <span className="hidden h-24 w-px bg-[#b7d9c1] sm:block" aria-hidden="true" />
        <div className="min-w-0 flex-1">
          <span className="inline-block rounded-full bg-[#bfe8cb] px-3 py-0.5 text-[14px] font-semibold text-[#1e7a3c]">
            {INSPECTION.classification}
          </span>
          {Number.isInteger(result.panel_number) && (
            <span className="ml-2 inline-block rounded-full bg-white/70 px-3 py-0.5 text-[14px] font-semibold text-ink" data-testid="result-panel">
              {INSPECTION.panelName(result.panel_number)}
            </span>
          )}
          <p className="mt-1 text-[32px] font-bold leading-tight text-ink" data-testid="result-class">{result.class_name}</p>

          <div data-testid="result-damage" className="mt-2">
            <p className="flex items-center gap-2 text-[16px] font-medium text-ink">
              <Percent className="h-5 w-5 text-primary" strokeWidth={3} aria-hidden="true" />
              {INSPECTION.damageTitle}
              {estimated && (
                <span className="rounded-full bg-white/70 px-2 py-0.5 text-[12px] font-semibold text-slate-600" data-testid="damage-estimate">
                  {INSPECTION.estimate}
                </span>
              )}
            </p>
            <p className="text-[36px] font-bold leading-tight text-ink" data-testid="damage-pct">
              {typeof pct === "number" ? `${pct}%` : NA}
            </p>
            {damage?.description && (
              <p className="text-[16px] text-ink" data-testid="damage-description">{damage.description}</p>
            )}
            {/* Session 16: directly below the damage percentage; only above 5 % (decided by the server) */}
            {result.recommendation && (
              <p className="mt-1 text-[15px] text-slate-700" data-testid="result-recommendation">
                <span className="font-semibold text-ink">{INSPECTION.recommendation}</span> {result.recommendation}
              </p>
            )}
          </div>

          <div data-testid="result-confidence-block" className="mt-2">
            <p className="flex items-center gap-2 text-[16px] font-medium text-ink">
              <ChartNoAxesColumnIncreasing className="h-5 w-5 text-primary" strokeWidth={3} aria-hidden="true" />
              {INSPECTION.confidence}
            </p>
            <p className="text-[28px] font-bold leading-tight text-[#2b9a49]" data-testid="result-confidence">{fmtPct(result.confidence)}</p>
          </div>

          {result.limitation && (
            <p className="mt-1 text-[14px] text-slate-700" data-testid="fault-limitation">{result.limitation}</p>
          )}
          {canConfirm && (confirmed ? (
            <p className="mt-2 inline-flex items-center gap-2 rounded-full bg-[#fde2e0] px-3 py-1 text-[14px] font-semibold text-danger" data-testid="fault-confirmed">
              <ShieldCheck className="h-4 w-4" strokeWidth={2.6} aria-hidden="true" />
              {INSPECTION.faultConfirmed}
            </p>
          ) : (
            <button type="button" onClick={() => setAsking(true)} data-testid="confirm-fault"
              className="mt-2 rounded-xl border border-[#f3b9b4] bg-white px-4 py-2 text-[15px] font-medium text-danger hover:bg-[#fdeceb]">
              {INSPECTION.confirmFault}
            </button>
          ))}
          {confirmError && <p role="alert" className="mt-1 text-[14px] font-medium text-danger">{confirmError}</p>}
        </div>
      </div>
      <div className="mt-4 flex justify-end">
        <button type="button" onClick={onReset} className="rounded-xl bg-primary px-5 py-2.5 text-[16px] font-medium text-white hover:bg-[#155bd0]">
          {INSPECTION.analyzeAnother}
        </button>
      </div>
      <ConfirmDialog open={asking} message={INSPECTION.confirmFaultMessage} confirmLabel={INSPECTION.confirmYes}
        cancelLabel={INSPECTION.confirmCancel} onConfirm={doConfirm} onCancel={() => setAsking(false)} />
    </section>
  );
}

/** Session 14: a result below the confidence threshold. Shown with a warning; nothing was stored. */
function UncertainResult({ result, previewUrl, onReset }) {
  return (
    <section role="status" data-testid="uncertain-card" className={`${CARD} bg-[#fff6e0] ring-[#f3dca0]`}>
      <div className="flex flex-col gap-5 sm:flex-row sm:items-center">
        <div className="flex items-center gap-5">
          <span className="flex h-[60px] w-[60px] shrink-0 items-center justify-center rounded-full bg-[#e0a100]">
            <TriangleAlert className="h-8 w-8 text-white" strokeWidth={2.6} aria-hidden="true" />
          </span>
          {previewUrl && (
            <img src={previewUrl} alt={INSPECTION.resultAlt} className="h-[120px] w-[180px] shrink-0 rounded-xl object-cover" />
          )}
        </div>
        <div className="min-w-0 flex-1">
          <p className="text-[26px] font-bold leading-tight text-ink" data-testid="uncertain-title">{INSPECTION.uncertainTitle}</p>
          <p className="mt-1 text-[16px] text-ink">
            {INSPECTION.mostLikely} <span className="font-semibold" data-testid="result-class">{result.class_name}</span>
          </p>
          <p className="mt-1 text-[16px] text-ink">
            {INSPECTION.confidence}: <span className="font-semibold" data-testid="result-confidence">{fmtPct(result.confidence)}</span>
          </p>
          <p className="mt-2 text-[15px] text-[#8a5a00]" data-testid="uncertain-warning">{result.warning}</p>
        </div>
      </div>
      <div className="mt-4 flex justify-end">
        <button type="button" onClick={onReset} className="rounded-xl bg-primary px-5 py-2.5 text-[16px] font-medium text-white hover:bg-[#155bd0]">
          {INSPECTION.analyzeAnother}
        </button>
      </div>
    </section>
  );
}

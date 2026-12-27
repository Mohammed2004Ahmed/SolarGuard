import { apiFetch } from "./client.js";

/** POST /api/inspections/analyze: multipart image + client-generated request id (spec §5.6, §7, §9.4) + the panel
 * the photo shows (Session 16). */
export function analyzeImage(file, requestId, panelNumber) {
  const form = new FormData();
  form.append("file", file, file.name);
  form.append("request_id", requestId);
  if (Number.isInteger(panelNumber)) form.append("panel_number", String(panelNumber));
  return apiFetch("/inspections/analyze", { method: "POST", body: form });
}

/** Session 15: POST /api/inspections/{id}/confirm-fault - an Electrical Fault confirmed independently, panel stopped. */
export function confirmFault(inspectionId) {
  return apiFetch(`/inspections/${inspectionId}/confirm-fault`, { method: "POST", body: { panel_stopped: true } });
}

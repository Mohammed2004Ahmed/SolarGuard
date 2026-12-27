import { useEffect, useRef, useState } from "react";
import { useOutletContext } from "react-router-dom";
import {
  Camera, ChevronDown, ChevronUp, Lock, Mail, MapPin, Save, Scale, SolarPanel, UserRound, Wrench, Zap,
} from "lucide-react";
import PageHeader from "../components/PageHeader.jsx";
import Card from "../components/Card.jsx";
import {
  changePassword, getAccount, getSystemSettings, saveAccount, saveSystemSettings, uploadAvatar,
} from "../api/settings.js";
import { useApiData } from "../hooks/useApiData.js";
import { useAuth } from "../hooks/useAuth.jsx";
import { useAvatarSrc } from "../hooks/useAvatarSrc.js";
import { fmtNumber2 } from "../utils/format.js";
import { SETTINGS } from "../utils/texts.js";
import { isValidName, isValidPhone, isValidPhoto } from "../utils/validation.js";

const FIELD = "h-[50px] w-full rounded-xl border border-slate-200 bg-[#eef2f8] px-4 text-[17px] text-ink outline-none";

function Label({ icon: Icon, children, htmlFor }) {
  return (
    <label htmlFor={htmlFor} className="flex items-center gap-3 text-[17px] font-medium text-ink">
      <Icon className="h-6 w-6 shrink-0 text-[#1a5fd0]" strokeWidth={2.2} aria-hidden="true" />
      {children}
    </label>
  );
}

/** Solar System Settings: fully working in Phase 1 (spec §9.7). */
function SolarSystemCard({ onSaved }) {
  const { data, error } = useApiData(getSystemSettings);
  const [form, setForm] = useState(null);
  const [saving, setSaving] = useState(false);
  const [result, setResult] = useState(null); // {ok, text}

  useEffect(() => {
    if (data) setForm({ panel_count: data.panel_count, location: data.location, tariff_type: data.tariff_type });
  }, [data]);

  const opts = data?.options;
  const change = (patch) => {
    setForm((f) => ({ ...f, ...patch }));
    setResult(null);
  };
  const step = (delta) => {
    const next = form.panel_count + delta;
    if (next >= opts.panel_count_min && next <= opts.panel_count_max) change({ panel_count: next });
  };
  // Shown at once while the stepper changes; the saved capacity is always computed by the server.
  const capacity = form && opts ? (form.panel_count * opts.panel_watts) / 1000 : null;

  const save = async () => {
    setSaving(true);
    setResult(null);
    try {
      const saved = await saveSystemSettings(form);
      setForm({ panel_count: saved.panel_count, location: saved.location, tariff_type: saved.tariff_type });
      setResult({ ok: true, text: SETTINGS.saved });
      onSaved?.(); // refresh at once after the user's own action (spec §10)
    } catch (err) {
      setResult({ ok: false, text: err?.kind === "network" ? err.message : SETTINGS.saveFailed });
    } finally {
      setSaving(false);
    }
  };

  const loadMessage = error ? error.message : null;
  const ready = !!form && !!opts;

  return (
    <Card className="flex flex-col px-6 py-6 sm:px-8" data-testid="card-solar-system">
      <div className="flex items-center gap-4">
        <SolarPanel className="h-14 w-14 shrink-0 text-[#1a5fd0]" strokeWidth={1.6} aria-hidden="true" />
        <div>
          <h2 className="text-[26px] font-semibold leading-tight text-ink">{SETTINGS.systemTitle}</h2>
          <p className="text-[16px] text-slate-600">{SETTINGS.systemSubtitle}</p>
        </div>
      </div>

      {loadMessage && <p role="alert" className="mt-5 rounded-xl bg-[#fde2e0] px-4 py-3 text-[15px] text-danger">{loadMessage}</p>}

      <div className="mt-6 flex flex-col gap-5">
        <div className="flex flex-col gap-2">
          <Label icon={SolarPanel} htmlFor="panel-count">{SETTINGS.panels}</Label>
          <div className="relative sm:ml-9">
            {/* Typing is disabled: only the arrows change the value (spec §9.7). */}
            <input id="panel-count" className={`${FIELD} pr-14`} value={ready ? form.panel_count : ""} readOnly aria-readonly="true" />
            <div className="absolute inset-y-0 right-2 flex flex-col justify-center">
              <button type="button" aria-label={SETTINGS.increase} onClick={() => step(1)} disabled={!ready || saving || form.panel_count >= opts.panel_count_max} className="rounded p-0.5 text-ink hover:bg-white disabled:text-slate-300">
                <ChevronUp className="h-4 w-4" strokeWidth={3} />
              </button>
              <button type="button" aria-label={SETTINGS.decrease} onClick={() => step(-1)} disabled={!ready || saving || form.panel_count <= opts.panel_count_min} className="rounded p-0.5 text-ink hover:bg-white disabled:text-slate-300">
                <ChevronDown className="h-4 w-4" strokeWidth={3} />
              </button>
            </div>
          </div>
        </div>

        <div className="flex flex-col gap-2">
          <Label icon={Zap} htmlFor="capacity">{SETTINGS.capacity}</Label>
          <input id="capacity" className={`${FIELD} sm:ml-9 sm:w-[calc(100%-2.25rem)]`} value={capacity === null ? "" : `${fmtNumber2(capacity)} kWp`} readOnly aria-readonly="true" data-testid="capacity" />
        </div>

        <div className="flex flex-col gap-2">
          <Label icon={MapPin} htmlFor="location">{SETTINGS.location}</Label>
          <select id="location" className={`${FIELD} sm:ml-9 sm:w-[calc(100%-2.25rem)]`} value={ready ? form.location : ""} disabled={!ready || saving} onChange={(e) => change({ location: e.target.value })}>
            {(opts?.locations ?? []).map((l) => <option key={l} value={l}>{l}</option>)}
          </select>
        </div>

        <fieldset className="flex flex-col gap-3">
          <legend className="mb-3 flex items-center gap-3 text-[17px] font-medium text-ink">
            <Scale className="h-6 w-6 shrink-0 text-[#1a5fd0]" strokeWidth={2} aria-hidden="true" />
            {SETTINGS.tariff}
          </legend>
          <div className="flex flex-wrap gap-x-12 gap-y-2 sm:ml-9">
            {(opts?.tariff_types ?? []).map((t) => (
              <label key={t} className="flex cursor-pointer items-center gap-3 text-[17px] text-ink">
                <input type="radio" name="tariff" value={t} checked={form?.tariff_type === t} disabled={!ready || saving} onChange={() => change({ tariff_type: t })} className="h-5 w-5 accent-primary" />
                {t}
              </label>
            ))}
          </div>
        </fieldset>
      </div>

      <div className="mt-8 flex flex-col items-center gap-3">
        <button type="button" onClick={save} disabled={!ready || saving} className="flex h-[54px] w-full max-w-[330px] items-center justify-center gap-3 rounded-xl bg-primary-dark text-[18px] font-medium text-white hover:bg-[#0b3d8a] disabled:opacity-60">
          <Save className="h-6 w-6" strokeWidth={2} aria-hidden="true" />
          {saving ? SETTINGS.saving : SETTINGS.save}
        </button>
        {result && (
          <p role={result.ok ? "status" : "alert"} className={`text-[15px] font-medium ${result.ok ? "text-[#2b9a49]" : "text-danger"}`} data-testid="settings-result">
            {result.text}
          </p>
        )}
      </div>
    </Card>
  );
}

/**
 * Account Settings (spec §9.7). Save Changes saves the profile photo (choose, preview, Cancel; C56-C58),
 * the name and the phone number; the Top Bar then shows the new name and photo. Change Password sends the
 * three password fields; the server checks every rule and its message is shown (Session 12, C104-C105).
 * The email is never editable.
 */
function AccountCard() {
  const { user, refreshUser } = useAuth();
  const field = `${FIELD} cursor-default`;
  const { data: account, error } = useApiData(getAccount);
  const photoInput = useRef(null);

  const [name, setName] = useState("");
  const [nameError, setNameError] = useState(null);
  const [phone, setPhone] = useState("");
  const [phoneError, setPhoneError] = useState(null);
  const [photoFile, setPhotoFile] = useState(null); // pending photo, saved with Save Changes
  const [previewUrl, setPreviewUrl] = useState(null);
  const [photoError, setPhotoError] = useState(null);
  const [saving, setSaving] = useState(false);
  const [result, setResult] = useState(null); // {ok, text}

  const [pw, setPw] = useState({ current: "", next: "", confirm: "" }); // empty by default (spec §9.7)
  const [pwBusy, setPwBusy] = useState(false);
  const [pwResult, setPwResult] = useState(null); // {ok, text}

  useEffect(() => {
    if (account) {
      setName(account.name ?? "");
      setPhone(account.phone ?? "");
    }
  }, [account]);
  // Release the preview URL when it is replaced or the page closes.
  useEffect(() => () => previewUrl && URL.revokeObjectURL(previewUrl), [previewUrl]);

  // The saved photo is the one the Top Bar shows (user.avatar_url, refreshed after saving).
  const savedSrc = useAvatarSrc(user?.avatar_url ?? null);
  const shownSrc = previewUrl ?? savedSrc;
  const maxMb = account?.options?.avatar_max_mb ?? 2;
  const nameMin = account?.options?.name_min ?? 2;
  const nameMax = account?.options?.name_max ?? 60;
  const minPassword = account?.options?.min_password_length ?? 6;
  const ready = !!account;

  const choosePhoto = (e) => {
    const chosen = e.target.files?.[0];
    e.target.value = ""; // choosing the same file again still fires a change
    if (!chosen) return;
    setResult(null);
    if (!isValidPhoto(chosen, maxMb)) {
      setPhotoError(SETTINGS.invalidPhoto(maxMb)); // the current picture stays as it was
      return;
    }
    setPhotoError(null);
    setPhotoFile(chosen);
    setPreviewUrl(URL.createObjectURL(chosen));
  };

  const cancelPhoto = () => {
    setPhotoFile(null);
    setPreviewUrl(null); // restores the saved picture
    setPhotoError(null);
  };

  const save = async () => {
    setResult(null);
    const nameOk = isValidName(name, nameMin, nameMax);
    const phoneOk = isValidPhone(phone);
    setNameError(nameOk ? null : SETTINGS.nameRequired);
    setPhoneError(phoneOk ? null : SETTINGS.phoneInvalid);
    if (!nameOk || !phoneOk) return;
    setSaving(true);
    try {
      if (photoFile) await uploadAvatar(photoFile);
      const saved = await saveAccount({ name, phone });
      setName(saved.name);
      setPhone(saved.phone);
      await refreshUser().catch(() => {}); // the Top Bar shows the new name and photo
      setPhotoFile(null);
      setPreviewUrl(null);
      setResult({ ok: true, text: SETTINGS.accountSaved });
    } catch (err) {
      if (err?.message === SETTINGS.phoneInvalid) setPhoneError(err.message);
      else if (err?.message === SETTINGS.nameRequired) setNameError(err.message);
      else if (err?.message === SETTINGS.invalidPhoto(maxMb)) setPhotoError(err.message);
      setResult({ ok: false, text: err?.kind === "network" ? err.message : SETTINGS.accountSaveFailed });
    } finally {
      setSaving(false);
    }
  };

  const typePassword = (key) => (e) => {
    const value = e.target.value;
    setPw((p) => ({ ...p, [key]: value }));
    setPwResult(null);
  };

  const submitPassword = async () => {
    setPwResult(null);
    setPwBusy(true);
    try {
      // Every rule is checked by the server (current password first, then length, then confirmation).
      await changePassword({ current_password: pw.current, new_password: pw.next, confirm_password: pw.confirm });
      setPw({ current: "", next: "", confirm: "" }); // cleared after success (spec §9.7)
      setPwResult({ ok: true, text: SETTINGS.passwordChanged });
    } catch (err) {
      const known = [SETTINGS.passwordIncorrect, SETTINGS.passwordTooShort(minPassword), SETTINGS.passwordsDoNotMatch];
      const text = err?.kind === "network" ? err.message : known.includes(err?.message) ? err.message : SETTINGS.passwordChangeFailed;
      setPwResult({ ok: false, text });
    } finally {
      setPwBusy(false);
    }
  };

  return (
    <Card className="flex flex-col px-6 py-6 sm:px-8" data-testid="card-account">
      <div className="flex items-center gap-4">
        <UserRound className="h-14 w-14 shrink-0 fill-[#1a5fd0] text-[#1a5fd0]" strokeWidth={1.4} aria-hidden="true" />
        <div>
          <h2 className="text-[26px] font-semibold leading-tight text-ink">{SETTINGS.accountTitle}</h2>
          <p className="text-[16px] text-slate-600">{SETTINGS.accountSubtitle}</p>
        </div>
      </div>

      {error && <p role="alert" className="mt-5 rounded-xl bg-[#fde2e0] px-4 py-3 text-[15px] text-danger">{error.message}</p>}

      <div className="mt-5 flex items-center gap-8">
        <div className="relative">
          <span className="flex h-[130px] w-[130px] items-center justify-center overflow-hidden rounded-full bg-slate-200 text-slate-500" data-testid="account-avatar">
            {shownSrc ? (
              <img src={shownSrc} alt="" className="h-full w-full object-cover" data-testid="account-avatar-photo" />
            ) : (
              <UserRound className="h-16 w-16" strokeWidth={1.6} aria-hidden="true" />
            )}
          </span>
          <span className="absolute bottom-1 right-1 flex h-9 w-9 items-center justify-center rounded-full bg-white shadow">
            <Camera className="h-5 w-5 text-primary" strokeWidth={2.2} aria-hidden="true" />
          </span>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <input ref={photoInput} type="file" accept="image/jpeg,image/png,image/webp" className="hidden" onChange={choosePhoto} aria-label={SETTINGS.photoInput} data-testid="avatar-input" />
          <button type="button" onClick={() => photoInput.current?.click()} disabled={!ready || saving} className="flex h-[52px] items-center gap-3 rounded-xl border-2 border-primary/70 bg-[#eef4fe] px-6 text-[17px] font-medium text-primary hover:bg-[#e2ecfd]">
            <Camera className="h-6 w-6 fill-primary text-white" strokeWidth={1.6} aria-hidden="true" />
            {SETTINGS.changePhoto}
          </button>
          {/* Only while a new photo is pending (spec §9.7): restores the old picture. */}
          {photoFile && (
            <button type="button" onClick={cancelPhoto} disabled={saving} className="h-9 rounded-lg border border-slate-300 bg-white px-3 text-[15px] font-medium text-slate-600 hover:bg-slate-50">
              {SETTINGS.cancelPhoto}
            </button>
          )}
        </div>
      </div>
      {photoError && <p role="alert" className="mt-2 text-[15px] text-danger" data-testid="photo-error">{photoError}</p>}

      <div className="mt-5 grid grid-cols-1 gap-x-5 gap-y-4 sm:grid-cols-2">
        <div className="flex flex-col gap-1.5 sm:col-span-2">
          <Label icon={UserRound} htmlFor="account-name">{SETTINGS.name}</Label>
          <input
            id="account-name" className={FIELD} value={name} maxLength={nameMax} autoComplete="name"
            disabled={!ready || saving} aria-invalid={!!nameError}
            onChange={(e) => {
              setName(e.target.value);
              setNameError(null);
              setResult(null);
            }}
          />
          {nameError && <p role="alert" className="text-[15px] text-danger" data-testid="name-error">{nameError}</p>}
        </div>
        <div className="flex flex-col gap-1.5">
          <Label icon={Mail} htmlFor="account-email">{SETTINGS.email}</Label>
          {/* Never editable (spec §9.7). */}
          <input id="account-email" className={field} value={user?.email ?? ""} readOnly />
        </div>
        <div className="flex flex-col gap-1.5">
          <label htmlFor="account-phone" className="text-[17px] font-medium text-ink">{SETTINGS.phone}</label>
          <input
            id="account-phone" type="tel" inputMode="tel" autoComplete="tel" className={FIELD} value={phone}
            placeholder={SETTINGS.phone} disabled={!ready || saving} aria-invalid={!!phoneError}
            onChange={(e) => {
              setPhone(e.target.value);
              setPhoneError(null);
              setResult(null);
            }}
          />
          {phoneError && <p role="alert" className="text-[15px] text-danger" data-testid="phone-error">{phoneError}</p>}
        </div>
        {/* Change Password (Session 12): empty by default, sent only with the Change Password button. */}
        <div className="flex flex-col gap-1.5">
          <Label icon={Lock} htmlFor="current-password">{SETTINGS.currentPassword}</Label>
          <input id="current-password" type="password" autoComplete="current-password" className={FIELD} value={pw.current} placeholder={SETTINGS.currentPassword} disabled={!ready || pwBusy} onChange={typePassword("current")} />
        </div>
        <div className="flex flex-col gap-1.5">
          <label htmlFor="new-password" className="text-[17px] font-medium text-ink">{SETTINGS.newPassword}</label>
          <input id="new-password" type="password" autoComplete="new-password" className={FIELD} value={pw.next} placeholder={SETTINGS.newPassword} disabled={!ready || pwBusy} onChange={typePassword("next")} />
        </div>
        <div className="flex flex-col gap-1.5 sm:col-span-2">
          <Label icon={Lock} htmlFor="confirm-password">{SETTINGS.confirmPassword}</Label>
          <input id="confirm-password" type="password" autoComplete="new-password" className={FIELD} value={pw.confirm} placeholder={SETTINGS.confirmPassword} disabled={!ready || pwBusy} onChange={typePassword("confirm")} />
        </div>
      </div>

      <div className="mt-6 grid grid-cols-1 gap-4 sm:grid-cols-2">
        <button type="button" onClick={submitPassword} disabled={!ready || pwBusy} className="flex h-[54px] items-center justify-center gap-3 rounded-xl border-2 border-primary-dark bg-white text-[18px] font-medium text-primary-dark hover:bg-[#eef4fe]">
          <Wrench className="h-5 w-5" strokeWidth={2.2} aria-hidden="true" />
          {SETTINGS.changePassword}
        </button>
        <button type="button" onClick={save} disabled={!ready || saving} className="flex h-[54px] items-center justify-center gap-3 rounded-xl bg-primary-dark text-[18px] font-medium text-white hover:bg-[#0b3d8a]">
          <Save className="h-6 w-6" strokeWidth={2} aria-hidden="true" />
          {saving ? SETTINGS.saving : SETTINGS.save}
        </button>
      </div>
      {pwResult && (
        <p role={pwResult.ok ? "status" : "alert"} className={`mt-3 text-center text-[15px] font-medium ${pwResult.ok ? "text-[#2b9a49]" : "text-danger"}`} data-testid="password-result">
          {pwResult.text}
        </p>
      )}
      {result && (
        <p role={result.ok ? "status" : "alert"} className={`mt-3 text-center text-[15px] font-medium ${result.ok ? "text-[#2b9a49]" : "text-danger"}`} data-testid="account-result">
          {result.text}
        </p>
      )}
    </Card>
  );
}

/** Settings (spec §9.7): two cards side by side, each with its own Save Changes. */
export default function SettingsPage() {
  const { checkChanges } = useOutletContext() ?? {};
  return (
    <div className="mx-auto w-full max-w-[1400px]">
      <PageHeader page="settings" />
      <div className="mt-6 grid grid-cols-1 gap-6 xl:grid-cols-2">
        <SolarSystemCard onSaved={checkChanges} />
        <AccountCard />
      </div>
    </div>
  );
}

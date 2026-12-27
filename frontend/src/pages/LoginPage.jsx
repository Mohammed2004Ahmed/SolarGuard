import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { Eye, EyeOff, LogIn } from "lucide-react";
import loginBg from "../assets/login_bg.jpeg";
import { LoginLogo } from "../components/Logo.jsx";
import { useAuth } from "../hooks/useAuth.jsx";
import { useNotice } from "../hooks/useNotice.jsx";
import { LOGIN, UNDER_DEVELOPMENT } from "../utils/texts.js";
import { validateLoginForm } from "../utils/validation.js";

// Curved boundary between the photo and the form panel (spec §9.1, `Login` reference). Drawn in a
// 1600 x 865 box (the reference proportions) and stretched to the viewport.
const PANEL_PATH = "M735 0 C 650 150 600 310 612 480 C 624 650 690 785 770 865 L 1600 865 L 1600 0 Z";
const GREEN_BAND = "M612 500 C 626 660 690 790 770 865";
const BLUE_BAND = "M650 760 C 700 830 760 865 820 865 L 1600 865 L 1600 845 C 1300 860 1000 860 780 845 C 730 830 690 800 650 760 Z";

function Leaf({ className, rotate = 0 }) {
  return (
    <svg viewBox="0 0 60 100" className={className} style={{ transform: `rotate(${rotate}deg)` }} aria-hidden="true">
      <path d="M30 2 C 58 30 58 70 30 98 C 2 70 2 30 30 2 Z" fill="#5fb85a" opacity="0.55" />
      <path d="M30 8 L30 94" stroke="#3f9a3d" strokeWidth="2" opacity="0.5" />
    </svg>
  );
}

// Solid navy field icons with white details, as in the `Login` reference.
function EnvelopeIcon() {
  return (
    <svg viewBox="0 0 32 24" className="h-[24px] w-[32px]" aria-hidden="true">
      <rect x="1" y="1" width="30" height="22" rx="3" fill="#1b3561" />
      <path d="M3.5 4 L16 13.5 L28.5 4" fill="none" stroke="#ffffff" strokeWidth="2.4" strokeLinejoin="round" />
    </svg>
  );
}

function PadlockIcon() {
  return (
    <svg viewBox="0 0 26 32" className="h-[30px] w-[24px]" aria-hidden="true">
      <path d="M6.5 14 V9.5 a6.5 6.5 0 0 1 13 0 V14" fill="none" stroke="#1b3561" strokeWidth="3.4" />
      <rect x="1.5" y="13" width="23" height="18" rx="3" fill="#1b3561" />
      <circle cx="13" cy="20.5" r="2.6" fill="#ffffff" />
      <rect x="11.8" y="21" width="2.4" height="5.5" rx="1" fill="#ffffff" />
    </svg>
  );
}

function FieldError({ id, message }) {
  if (!message) return null;
  return (
    <p id={id} role="alert" className="mt-1.5 pl-1 text-[14px] text-danger">
      {message}
    </p>
  );
}

export default function LoginPage() {
  const navigate = useNavigate();
  const { login } = useAuth();
  const notify = useNotice();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [remember, setRemember] = useState(false); // visual only (spec §8)
  const [errors, setErrors] = useState({}); // nothing is shown when the screen first opens
  const [formError, setFormError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const onSubmit = async (e) => {
    e.preventDefault();
    if (submitting) return;
    const fieldErrors = validateLoginForm(email, password);
    setErrors(fieldErrors);
    setFormError("");
    if (Object.keys(fieldErrors).length) return;

    setSubmitting(true); // the button is disabled while the request runs; no spinner, no delay
    try {
      await login(email, password);
      navigate("/dashboard", { replace: true });
    } catch (err) {
      setSubmitting(false);
      if (err.status === 401) setFormError(LOGIN.invalidCredentials);
      else setFormError(err.message);
    }
  };

  const underDevelopment = (e) => {
    e.preventDefault();
    notify(UNDER_DEVELOPMENT); // no navigation, nothing created
  };

  const inputBox =
    "flex h-[58px] items-center rounded-xl border bg-white shadow-[0_2px_6px_rgba(20,40,75,0.06)] focus-within:border-primary focus-within:ring-2 focus-within:ring-primary/20";

  return (
    <div className="relative min-h-screen overflow-hidden bg-[#eaf1fa]">
      {/* Left: the solar-field photo. */}
      <img
        src={loginBg}
        alt=""
        className="absolute inset-y-0 left-0 hidden h-full w-[58%] object-cover object-[20%_center] min-[900px]:block"
      />

      {/* Right: the form panel with its curved edge and the blue/green bands. */}
      <svg
        viewBox="0 0 1600 865"
        preserveAspectRatio="none"
        className="absolute inset-0 hidden h-full w-full min-[900px]:block"
        aria-hidden="true"
      >
        <defs>
          <linearGradient id="sg-login-panel" x1="0" y1="0" x2="1" y2="1">
            <stop offset="0%" stopColor="#f7fafe" />
            <stop offset="60%" stopColor="#eef4fb" />
            <stop offset="100%" stopColor="#e2ecf8" />
          </linearGradient>
        </defs>
        <path d={PANEL_PATH} fill="url(#sg-login-panel)" />
        <path d={PANEL_PATH} fill="none" stroke="#ffffff" strokeWidth="10" opacity="0.7" />
        <path d={GREEN_BAND} fill="none" stroke="#38a34a" strokeWidth="9" />
        <path d={BLUE_BAND} fill="#0d47a1" />
      </svg>
      <Leaf className="pointer-events-none absolute -right-2 top-6 hidden h-20 w-12 min-[900px]:block" rotate={35} />
      <Leaf className="pointer-events-none absolute bottom-10 right-8 hidden h-24 w-14 min-[900px]:block" rotate={-25} />

      <div className="relative flex min-h-screen items-center justify-center px-5 py-10 min-[900px]:justify-end min-[900px]:pr-[6.5%]">
        <div className="w-full max-w-[600px] min-[900px]:w-[44%]">
          <LoginLogo />

          <form onSubmit={onSubmit} noValidate className="mt-10">
            <div>
              <div className={`${inputBox} ${errors.email ? "border-danger" : "border-slate-300"}`}>
                <span className="flex h-full w-[68px] items-center justify-center border-r border-slate-200">
                  <EnvelopeIcon />
                </span>
                <input
                  type="email"
                  name="email"
                  autoComplete="username"
                  placeholder={LOGIN.emailPlaceholder}
                  aria-label={LOGIN.emailPlaceholder}
                  aria-invalid={!!errors.email}
                  aria-describedby={errors.email ? "email-error" : undefined}
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  className="h-full flex-1 rounded-r-xl bg-transparent px-5 text-[18px] text-ink placeholder:text-slate-500 focus:outline-none"
                />
              </div>
              <FieldError id="email-error" message={errors.email} />
            </div>

            <div className="mt-6">
              <div className={`${inputBox} ${errors.password ? "border-danger" : "border-slate-300"}`}>
                <span className="flex h-full w-[68px] items-center justify-center border-r border-slate-200">
                  <PadlockIcon />
                </span>
                <input
                  type={showPassword ? "text" : "password"}
                  name="password"
                  autoComplete="current-password"
                  placeholder={LOGIN.passwordPlaceholder}
                  aria-label={LOGIN.passwordPlaceholder}
                  aria-invalid={!!errors.password}
                  aria-describedby={errors.password ? "password-error" : undefined}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  className="h-full min-w-0 flex-1 bg-transparent px-5 text-[18px] text-ink placeholder:text-slate-500 focus:outline-none"
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((v) => !v)}
                  aria-label={showPassword ? "Hide password" : "Show password"}
                  className="mr-3 rounded-lg p-2 text-navy-800 hover:bg-slate-100"
                >
                  {/* The icon shows the current state: open eye = password visible, closed eye = hidden. */}
                  {showPassword ? (
                    <Eye className="h-7 w-7" strokeWidth={2.2} data-testid="eye-open" />
                  ) : (
                    <EyeOff className="h-7 w-7" strokeWidth={2.2} data-testid="eye-closed" />
                  )}
                </button>
              </div>
              <FieldError id="password-error" message={errors.password} />
            </div>

            <div className="mt-6 flex items-center justify-between">
              <label className="flex cursor-pointer select-none items-center gap-3 text-[17px] text-ink">
                <input
                  type="checkbox"
                  checked={remember}
                  onChange={(e) => setRemember(e.target.checked)}
                  className="h-6 w-6 cursor-pointer rounded-md border-slate-400 accent-primary"
                />
                {LOGIN.rememberMe}
              </label>
              <a href="#" onClick={underDevelopment} className="text-[17px] font-medium text-link hover:underline">
                {LOGIN.forgotPassword}
              </a>
            </div>

            <button
              type="submit"
              disabled={submitting}
              className="mt-7 flex h-[62px] w-full items-center justify-center gap-4 rounded-xl bg-gradient-to-b from-[#1356b8] to-primary-dark text-[24px] font-medium text-white shadow-[0_8px_18px_rgba(13,71,161,0.35)] hover:brightness-110 disabled:cursor-not-allowed disabled:opacity-80"
            >
              <LogIn className="h-8 w-8" strokeWidth={1.8} aria-hidden="true" />
              {LOGIN.button}
            </button>
            {formError && (
              <p role="alert" className="mt-3 text-center text-[15px] text-danger">
                {formError}
              </p>
            )}

            <hr className="mt-8 border-slate-300" />
            <p className="mt-7 text-center text-[17px] text-ink">
              {LOGIN.noAccount}{" "}
              <a href="#" onClick={underDevelopment} className="ml-1 font-medium text-link hover:underline">
                {LOGIN.register}
              </a>
            </p>
          </form>
        </div>
      </div>
    </div>
  );
}

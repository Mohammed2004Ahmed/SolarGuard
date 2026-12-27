import { LOGIN } from "./texts.js";

// Same email shape rule as the backend (backend/app/services/calculations.py).
const EMAIL_RE = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;

export function isValidEmail(value) {
  return EMAIL_RE.test(value);
}

/**
 * Login form validation (spec §9.1). Returns an object with a message per invalid field
 * ({} when valid). Both fields are checked so each message appears under its own field.
 */
export function validateLoginForm(email, password) {
  const errors = {};
  const e = (email ?? "").trim();
  if (!e) errors.email = LOGIN.emailRequired;
  else if (!isValidEmail(e)) errors.email = LOGIN.emailInvalid;
  if (!password) errors.password = LOGIN.passwordRequired;
  return errors;
}

// Phone number (spec §9.7, C56): optional; when given it starts with Jordan's code +962, uses only
// digits, spaces and "-", and has 8 or 9 digits after the code. Same rule as the backend
// (backend/app/services/account_service.py normalise_phone); the server always checks again.
const PHONE_CHARS_RE = /^\+[0-9][0-9 -]*$/;

export function isValidPhone(value) {
  const phone = (value ?? "").trim().replace(/\s+/g, " ");
  if (phone === "") return true;
  if (phone.length > 32 || !PHONE_CHARS_RE.test(phone)) return false;
  const digits = phone.replace(/\D/g, "");
  return digits.startsWith("962") && [8, 9].includes(digits.length - 3);
}

/** Name (spec §9.7): required, min..max characters after trimming (same rule as the server). */
export function isValidName(value, min = 2, max = 60) {
  const name = (value ?? "").trim().replace(/\s+/g, " ");
  return name.length >= min && name.length <= max;
}

const PHOTO_TYPES = ["image/jpeg", "image/png", "image/webp"];
const PHOTO_EXT = /\.(jpe?g|png|webp)$/i;

/** Profile photo (spec §9.7, A8): JPG, PNG or WEBP, not empty, at most maxMb megabytes. */
export function isValidPhoto(file, maxMb) {
  if (!file || file.size <= 0 || file.size > maxMb * 1024 * 1024) return false;
  return file.type ? PHOTO_TYPES.includes(file.type) : PHOTO_EXT.test(file.name);
}

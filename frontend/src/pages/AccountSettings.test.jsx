// Account Settings: profile photo, phone number and button order (spec §9.7; additional Phase 1 task,
// docs/ASSUMPTIONS.md C56-C58). The backend is a fetch mock with its own state, so nothing real is touched.
import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import App from "../App.jsx";
import { loadSession, saveSession } from "../utils/session.js";
import { isValidPhone, isValidPhoto } from "../utils/validation.js";

const BASE_USER = { id: 1, name: "Mohammed Ahmed", email: "admin@solarguard.com", avatar_url: null };
const FUTURE = () => new Date(Date.now() + 8 * 3600_000).toISOString();
const json = (status, body) =>
  Promise.resolve(new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } }));
const OPTIONS = { avatar_max_mb: 2, avatar_types: ["image/jpeg", "image/png", "image/webp"] };
const INVALID_PHOTO = "Please select a valid image file (JPG, PNG or WEBP, up to 2 MB).";
const INVALID_PHONE = "Please enter a valid phone number.";

const photo = (name = "me.png", type = "image/png", size = 1024) => new File([new Uint8Array(size)], name, { type });

/** A small in-memory backend: account state, avatar upload, /auth/me, alerts. */
function backend({ phone = "+962 790000000", avatarUrl = null, uploadStatus = 200, putStatus = 200, down = false } = {}) {
  const state = { name: BASE_USER.name, phone, avatarUrl, uploads: [], puts: [], avatarGets: [], version: 0 };
  const user = () => ({ ...BASE_USER, name: state.name, avatar_url: state.avatarUrl });
  const account = () => ({ name: state.name, email: BASE_USER.email, phone: state.phone, avatar_url: state.avatarUrl, options: OPTIONS });
  const fn = vi.fn((url, opts = {}) => {
    if (down) return Promise.reject(new TypeError("Failed to fetch"));
    const method = opts.method ?? "GET";
    if (url === "/api/auth/me") return json(200, user());
    if (url === "/api/alerts") return json(200, { alerts: [], active_count: 0, error: null });
    if (url === "/api/settings/system") return json(404, { detail: "Not Found" }); // not under test here
    if (url === "/api/settings/account" && method === "GET") return json(200, account());
    if (url === "/api/settings/account" && method === "PUT") {
      const body = JSON.parse(opts.body);
      state.puts.push(body);
      if (putStatus !== 200) return json(putStatus, { detail: INVALID_PHONE });
      state.phone = body.phone.trim().replace(/\s+/g, " ");
      if (body.name !== undefined) state.name = body.name.trim().replace(/\s+/g, " ");
      return json(200, account());
    }
    if (url === "/api/settings/account/avatar" && method === "POST") {
      const file = opts.body.get("file");
      state.uploads.push({ file, auth: opts.headers.Authorization });
      if (uploadStatus !== 200) return json(uploadStatus, { detail: INVALID_PHOTO });
      state.version += 1;
      state.avatarUrl = `/api/settings/account/avatar?v=photo${state.version}`;
      return json(200, account());
    }
    if (url.startsWith("/api/settings/account/avatar?v=")) {
      state.avatarGets.push({ url, auth: opts.headers?.Authorization });
      return Promise.resolve(new Response(new Blob(["img"], { type: "image/png" }), { status: 200 }));
    }
    return json(404, { detail: "Not Found" });
  });
  fn.state = state;
  return fn;
}

function renderAt(path, user = BASE_USER) {
  saveSession({ token: "tok", expiresAt: FUTURE(), user });
  return render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  );
}

let objectUrls = 0;
beforeEach(() => {
  localStorage.clear();
  sessionStorage.clear();
  objectUrls = 0;
  URL.createObjectURL = vi.fn(() => `blob:url-${++objectUrls}`);
  URL.revokeObjectURL = vi.fn();
});

async function openAccount(api) {
  globalThis.fetch = api;
  const view = renderAt("/settings");
  const card = await screen.findByTestId("card-account");
  const phoneInput = within(card).getByLabelText("Phone Number");
  await waitFor(() => expect(phoneInput).toBeEnabled());
  return { view, card, phoneInput };
}

describe("validation rules (same as the backend)", () => {
  it("accepts Jordan numbers with +962 and an empty phone", () => {
    for (const ok of ["+962 790000000", "+962790000000", "+962 79-000-0000", " +962  6 5551234 ", ""]) {
      expect(isValidPhone(ok)).toBe(true);
    }
  });
  it("rejects numbers without +962, wrong lengths and other characters", () => {
    for (const bad of ["0790000000", "+1 2025550123", "+962 7900000", "+962 7900000001", "+962 79000000a",
      "+962 (79) 0000000", "962 790000000", "+962 790+000000", "+"]) {
      expect(isValidPhone(bad)).toBe(false);
    }
  });
  it("accepts JPG, PNG and WEBP up to the limit only", () => {
    expect(isValidPhoto(photo("a.jpg", "image/jpeg"), 2)).toBe(true);
    expect(isValidPhoto(photo("a.webp", "image/webp"), 2)).toBe(true);
    expect(isValidPhoto(photo("a.png", "image/png", 2 * 1024 * 1024), 2)).toBe(true);
    expect(isValidPhoto(photo("a.png", "image/png", 2 * 1024 * 1024 + 1), 2)).toBe(false);
    expect(isValidPhoto(photo("a.gif", "image/gif"), 2)).toBe(false);
    expect(isValidPhoto(photo("a.png", "image/png", 0), 2)).toBe(false);
  });
});

describe("Account Settings: buttons", () => {
  it("shows Change Password first and Save Changes second with their unchanged styles", async () => {
    const { card } = await openAccount(backend());
    const buttons = within(card).getAllByRole("button").filter((b) => ["Change Password", "Save Changes"].includes(b.textContent));
    expect(buttons.map((b) => b.textContent)).toEqual(["Change Password", "Save Changes"]);
    const [changePassword, save] = buttons;
    expect(changePassword.className).toBe(
      "flex h-[54px] items-center justify-center gap-3 rounded-xl border-2 border-primary-dark bg-white text-[18px] font-medium text-primary-dark hover:bg-[#eef4fe]",
    );
    expect(save.className).toBe(
      "flex h-[54px] items-center justify-center gap-3 rounded-xl bg-primary-dark text-[18px] font-medium text-white hover:bg-[#0b3d8a]",
    );
    // Same parent grid, Change Password in the first cell.
    expect(changePassword.parentElement).toBe(save.parentElement);
    expect(changePassword.nextElementSibling).toBe(save);
  });
});

describe("Account Settings: phone number", () => {
  it("shows the saved number, saves an edited one and keeps the email read-only", async () => {
    const user = userEvent.setup();
    const api = backend();
    const { card, phoneInput } = await openAccount(api);
    expect(phoneInput).toHaveValue("+962 790000000");
    expect(phoneInput).not.toHaveAttribute("readonly");
    expect(within(card).getByLabelText("Email")).toHaveAttribute("readonly");

    await user.clear(phoneInput);
    await user.type(phoneInput, "+962 77 123 4567");
    await user.click(within(card).getByRole("button", { name: "Save Changes" }));
    expect(await within(card).findByText("Account updated successfully.")).toBeInTheDocument();
    expect(api.state.puts).toEqual([{ name: "Mohammed Ahmed", phone: "+962 77 123 4567" }]); // Session 12: name too
    expect(api.state.uploads).toHaveLength(0); // no pending photo, nothing uploaded
  });

  it("is kept after reopening the page (loaded from the server)", async () => {
    const user = userEvent.setup();
    const api = backend();
    const first = await openAccount(api);
    await user.clear(first.phoneInput);
    await user.type(first.phoneInput, "+962 6 5551234");
    await user.click(within(first.card).getByRole("button", { name: "Save Changes" }));
    await within(first.card).findByText("Account updated successfully.");
    first.view.unmount();

    const second = await openAccount(api);
    expect(second.phoneInput).toHaveValue("+962 6 5551234");
  });

  it("an invalid number shows the message and is not sent", async () => {
    const user = userEvent.setup();
    const api = backend();
    const { card, phoneInput } = await openAccount(api);
    await user.clear(phoneInput);
    await user.type(phoneInput, "0790000000");
    await user.click(within(card).getByRole("button", { name: "Save Changes" }));
    expect(await within(card).findByTestId("phone-error")).toHaveTextContent(INVALID_PHONE);
    expect(api.state.puts).toHaveLength(0);
    // Typing again clears the message.
    await user.type(phoneInput, "1");
    expect(within(card).queryByTestId("phone-error")).toBeNull();
  });

  it("a rejection by the server shows the message under the field and the failure message", async () => {
    const user = userEvent.setup();
    const { card } = await openAccount(backend({ putStatus: 422 }));
    await user.click(within(card).getByRole("button", { name: "Save Changes" }));
    expect(await within(card).findByTestId("phone-error")).toHaveTextContent(INVALID_PHONE);
    expect(within(card).getByTestId("account-result")).toHaveTextContent("Failed to update account. Please try again.");
  });
});

describe("Account Settings: profile photo", () => {
  it("previews a chosen photo, saves it with Save Changes and shows it in the Top Bar", async () => {
    const user = userEvent.setup();
    const api = backend();
    const { card } = await openAccount(api);
    expect(within(card).queryByTestId("account-avatar-photo")).toBeNull();
    expect(screen.getByTestId("default-avatar")).toBeInTheDocument();

    const file = photo("me.png");
    await user.upload(within(card).getByTestId("avatar-input"), file);
    expect(within(card).getByTestId("account-avatar-photo")).toHaveAttribute("src", "blob:url-1"); // preview
    expect(api.state.uploads).toHaveLength(0); // nothing is saved before Save Changes
    expect(within(card).getByRole("button", { name: "Cancel" })).toBeInTheDocument();
    expect(screen.getByTestId("default-avatar")).toBeInTheDocument(); // Top Bar unchanged until saved

    await user.click(within(card).getByRole("button", { name: "Save Changes" }));
    expect(await within(card).findByText("Account updated successfully.")).toBeInTheDocument();
    expect(api.state.uploads).toHaveLength(1);
    expect(api.state.uploads[0].file.name).toBe("me.png");
    expect(api.state.uploads[0].auth).toBe("Bearer tok");
    expect(within(card).queryByRole("button", { name: "Cancel" })).toBeNull();

    // The Top Bar now shows the saved photo, loaded with the session token.
    expect(await screen.findByTestId("topbar-avatar-photo")).toBeInTheDocument();
    expect(screen.queryByTestId("default-avatar")).toBeNull();
    expect(api.state.avatarGets.every((g) => g.auth === "Bearer tok")).toBe(true);
    expect(loadSession().user.avatar_url).toBe("/api/settings/account/avatar?v=photo1");
  });

  it("Cancel restores the previous picture and nothing is uploaded", async () => {
    const user = userEvent.setup();
    const api = backend();
    const { card } = await openAccount(api);
    await user.upload(within(card).getByTestId("avatar-input"), photo());
    await user.click(within(card).getByRole("button", { name: "Cancel" }));
    expect(within(card).queryByTestId("account-avatar-photo")).toBeNull();
    expect(within(card).queryByRole("button", { name: "Cancel" })).toBeNull();
    await user.click(within(card).getByRole("button", { name: "Save Changes" }));
    await within(card).findByText("Account updated successfully.");
    expect(api.state.uploads).toHaveLength(0);
  });

  it("rejects a wrong type or a file over 2 MB and keeps the current picture", async () => {
    const user = userEvent.setup({ applyAccept: false });
    const api = backend();
    const { card } = await openAccount(api);
    for (const bad of [photo("a.gif", "image/gif"), photo("big.png", "image/png", 2 * 1024 * 1024 + 1)]) {
      await user.upload(within(card).getByTestId("avatar-input"), bad);
      expect(within(card).getByTestId("photo-error")).toHaveTextContent(INVALID_PHOTO);
      expect(within(card).queryByTestId("account-avatar-photo")).toBeNull();
      expect(within(card).queryByRole("button", { name: "Cancel" })).toBeNull();
    }
    // A valid photo afterwards clears the message.
    await user.upload(within(card).getByTestId("avatar-input"), photo());
    expect(within(card).queryByTestId("photo-error")).toBeNull();
    expect(api.state.uploads).toHaveLength(0);
  });

  it("a photo the server rejects shows the message and the failure message, nothing else changes", async () => {
    const user = userEvent.setup();
    const api = backend({ uploadStatus: 422 });
    const { card } = await openAccount(api);
    await user.upload(within(card).getByTestId("avatar-input"), photo());
    await user.click(within(card).getByRole("button", { name: "Save Changes" }));
    expect(await within(card).findByTestId("photo-error")).toHaveTextContent(INVALID_PHOTO);
    expect(within(card).getByTestId("account-result")).toHaveTextContent("Failed to update account. Please try again.");
    expect(api.state.puts).toHaveLength(0); // phone not saved after a failed photo
    expect(screen.getByTestId("default-avatar")).toBeInTheDocument();
  });

  it("a saved photo is shown in the card and the Top Bar when the app opens (refresh / new login)", async () => {
    const api = backend({ avatarUrl: "/api/settings/account/avatar?v=saved" });
    globalThis.fetch = api;
    renderAt("/settings", { ...BASE_USER, avatar_url: "/api/settings/account/avatar?v=saved" });
    const card = await screen.findByTestId("card-account");
    expect(await within(card).findByTestId("account-avatar-photo")).toBeInTheDocument();
    expect(await screen.findByTestId("topbar-avatar-photo")).toBeInTheDocument();
  });

  it("the backend being down shows the connection message", async () => {
    globalThis.fetch = backend({ down: true });
    renderAt("/settings");
    const card = await screen.findByTestId("card-account");
    expect(await within(card).findByText(/Cannot connect/i)).toBeInTheDocument();
    expect(within(card).getByRole("button", { name: "Save Changes" })).toBeDisabled();
  });
});

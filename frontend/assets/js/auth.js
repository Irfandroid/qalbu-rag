// Google sign-in: reflect the server session across pages and gate chat input.

const AUTH_ERRORS = {
  state: "Sesi masuk kedaluwarsa. Coba lagi.",
  denied: "Akses Google dibatalkan.",
  exchange: "Google belum bisa menyelesaikan proses masuk. Coba lagi.",
  email: "Email Google belum terverifikasi.",
};
const SIGNED_OUT_NOTE =
  "Masuk dengan Google untuk mulai refleksi. Riwayat tetap tersimpan di browser ini.";

const account = document.querySelector("#account");
const signInButton = document.querySelector("#account-signin");
const userBox = document.querySelector("#account-user");
const avatar = document.querySelector("#account-avatar");
const emailLabel = document.querySelector("#account-email");
const signOutButton = document.querySelector("#account-signout");
const note = document.querySelector("#auth-note");
const messageInput = document.querySelector("#message");
const sendButton = document.querySelector("#send");
const suggestions = document.querySelectorAll(".suggestion");
const page = document.body.dataset.page || "";

function showNote(text) {
  if (!note) return;
  note.textContent = text;
  note.hidden = !text;
}

function setComposerEnabled(enabled) {
  if (!messageInput || !sendButton) return;
  messageInput.disabled = !enabled;
  sendButton.disabled = !enabled;
  suggestions.forEach((button) => {
    button.disabled = !enabled;
  });
  messageInput.dispatchEvent(new Event("input", { bubbles: true }));
}

function readableName(user) {
  if (user?.name) return user.name;
  if (user?.email) return user.email.split("@")[0];
  return "Sahabat";
}

function initialsFor(user) {
  const source = readableName(user).trim();
  const parts = source.split(/[\s._-]+/).filter(Boolean);
  if (!parts.length) return "Q";
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase();
}

function updateAccountDisplays(user) {
  const signedIn = Boolean(user);
  const status = signedIn ? "Akun Google" : "Akun belum terhubung";
  document.querySelectorAll("[data-account-name]").forEach((node) => {
    node.textContent = signedIn ? readableName(user) : "Tamu";
  });
  document.querySelectorAll("[data-account-initials]").forEach((node) => {
    node.textContent = signedIn ? initialsFor(user) : "Q";
  });
  document.querySelectorAll("[data-account-email]").forEach((node) => {
    node.textContent = signedIn ? user.email || "" : "Belum masuk";
  });
  document.querySelectorAll("[data-account-status]").forEach((node) => {
    node.textContent = status;
  });
  document.querySelectorAll("[data-greeting-name]").forEach((node) => {
    node.textContent = signedIn ? ", " + readableName(user).split(" ")[0] : "";
  });
  document
    .querySelectorAll("[data-auth-signed-out]")
    .forEach((node) => (node.hidden = signedIn));
  document
    .querySelectorAll("[data-auth-signed-in]")
    .forEach((node) => (node.hidden = !signedIn));
  document
    .querySelectorAll("[data-auth-disabled]")
    .forEach((node) => (node.hidden = true));
}

function setSignedIn(user) {
  if (account) account.hidden = false;
  if (signInButton) signInButton.hidden = true;
  if (userBox) userBox.hidden = false;
  if (emailLabel) {
    emailLabel.textContent = user.email || "";
    emailLabel.title = user.email || "";
  }
  if (avatar) {
    if (user.picture) {
      avatar.src = user.picture;
      avatar.hidden = false;
    } else {
      avatar.hidden = true;
    }
  }
  updateAccountDisplays(user);
  showNote("");
  setComposerEnabled(true);
}

function setSignedOut(message = SIGNED_OUT_NOTE) {
  if (account) account.hidden = false;
  if (signInButton) signInButton.hidden = false;
  if (userBox) userBox.hidden = true;
  updateAccountDisplays(null);
  showNote(page === "masuk" ? "" : message);
  setComposerEnabled(false);
}

function setAuthDisabled() {
  if (account) account.hidden = true;
  updateAccountDisplays(null);
  document
    .querySelectorAll("[data-auth-signed-out]")
    .forEach((node) => (node.hidden = true));
  document
    .querySelectorAll("[data-auth-signed-in]")
    .forEach((node) => (node.hidden = true));
  document
    .querySelectorAll("[data-auth-disabled]")
    .forEach((node) => (node.hidden = false));
  showNote("");
  setComposerEnabled(true);
}

function readAuthErrorFromUrl() {
  const params = new URLSearchParams(window.location.search);
  const code = params.get("auth_error");
  if (!code) return "";
  params.delete("auth_error");
  const query = params.toString();
  window.history.replaceState(
    {},
    "",
    window.location.pathname + (query ? `?${query}` : "") + window.location.hash,
  );
  return code;
}

function startGoogleLogin(nextPath) {
  const next =
    nextPath || window.location.pathname + window.location.search;
  window.location.assign(
    `/api/v1/auth/google/start?next=${encodeURIComponent(next)}`,
  );
}

async function loadSession() {
  const authError = readAuthErrorFromUrl();
  if (authError && window.location.pathname === "/") {
    window.location.replace(
      `/masuk?auth_error=${encodeURIComponent(authError)}`,
    );
    return;
  }
  try {
    const response = await fetch("/api/v1/auth/me", {
      headers: { Accept: "application/json" },
    });
    if (!response.ok) throw new Error("auth endpoint unavailable");
    const data = await response.json();
    if (!data.enabled) {
      setAuthDisabled();
      return;
    }
    if (data.user) {
      setSignedIn(data.user);
    } else {
      setSignedOut(page === "masuk" ? "" : SIGNED_OUT_NOTE);
      if (page === "masuk" && authError && AUTH_ERRORS[authError]) {
        showNote(AUTH_ERRORS[authError]);
      }
    }
  } catch {
    // Keep the app usable when auth is not configured or the API is offline.
    setAuthDisabled();
    if (page === "masuk" && authError) showNote(AUTH_ERRORS[authError] || "");
  }
}

const signInTargets = new Set([signInButton, ...document.querySelectorAll("[data-auth-signin]")]);
signInTargets.forEach((button) => {
  if (!button) return;
  button.addEventListener("click", () => startGoogleLogin(button.dataset.next));
});

const signOutTargets = new Set([signOutButton, ...document.querySelectorAll("[data-auth-signout]")]);
signOutTargets.forEach((button) => {
  if (!button) return;
  button.addEventListener("click", async () => {
    button.disabled = true;
    try {
      await fetch("/api/v1/auth/logout", { method: "POST" });
    } finally {
      window.location.reload();
    }
  });
});

avatar?.addEventListener("error", () => {
  avatar.hidden = true;
});

loadSession();

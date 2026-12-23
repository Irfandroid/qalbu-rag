// Google sign-in: reflect the server session in the header and composer.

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

function showNote(text) {
  if (!note) return;
  note.textContent = text;
  note.hidden = !text;
}

function setComposerEnabled(enabled) {
  messageInput.disabled = !enabled;
  sendButton.disabled = !enabled;
  suggestions.forEach((button) => {
    button.disabled = !enabled;
  });
  messageInput.dispatchEvent(new Event("input", { bubbles: true }));
}

function setSignedIn(user) {
  signInButton.hidden = true;
  userBox.hidden = false;
  emailLabel.textContent = user.email || "";
  emailLabel.title = user.email || "";
  if (user.picture) {
    avatar.src = user.picture;
    avatar.hidden = false;
  } else {
    avatar.hidden = true;
  }
  showNote("");
  setComposerEnabled(true);
}

function setSignedOut(message = SIGNED_OUT_NOTE) {
  signInButton.hidden = false;
  userBox.hidden = true;
  showNote(message);
  setComposerEnabled(false);
}

function cleanAuthErrorFromUrl() {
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

function startGoogleLogin() {
  const next = window.location.pathname + window.location.search;
  window.location.assign(
    `/api/v1/auth/google/start?next=${encodeURIComponent(next)}`,
  );
}

async function loadSession() {
  const authError = cleanAuthErrorFromUrl();
  try {
    const response = await fetch("/api/v1/auth/me", {
      headers: { Accept: "application/json" },
    });
    if (!response.ok) throw new Error("auth endpoint unavailable");
    const data = await response.json();
    if (!data.enabled) {
      account.hidden = true;
      showNote("");
      return;
    }
    account.hidden = false;
    if (data.user) {
      setSignedIn(data.user);
    } else {
      setSignedOut(AUTH_ERRORS[authError] || SIGNED_OUT_NOTE);
    }
  } catch {
    // Keep the app usable when auth is not configured or the API is offline.
    account.hidden = true;
  }
}

signInButton?.addEventListener("click", startGoogleLogin);
signOutButton?.addEventListener("click", async () => {
  signOutButton.disabled = true;
  try {
    await fetch("/api/v1/auth/logout", { method: "POST" });
  } finally {
    window.location.reload();
  }
});
avatar?.addEventListener("error", () => {
  avatar.hidden = true;
});

loadSession();

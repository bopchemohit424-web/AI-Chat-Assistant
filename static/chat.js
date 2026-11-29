const form = document.querySelector("#chat-form");
const input = document.querySelector("#message");
const send = document.querySelector("#send");
const conversation = document.querySelector("#conversation");
const messages = document.querySelector("#messages");
const welcome = document.querySelector("#welcome");
const loading = document.querySelector("#loading");
const error = document.querySelector("#error");
const accessCodeField = document.querySelector("#access-code-field");
const accessCode = document.querySelector("#access-code");
const storageKey = "ai-chat-transcript";
let transcript = [];
let pending = null;

try {
  transcript = JSON.parse(sessionStorage.getItem(storageKey) ?? "[]");
  if (!Array.isArray(transcript)) transcript = [];
} catch {
  transcript = [];
}

function saveTranscript() {
  try {
    sessionStorage.setItem(storageKey, JSON.stringify(transcript));
  } catch {
    // The open page can still keep the conversation in memory.
  }
}

function appendMessage({ role, text }) {
  welcome.hidden = true;
  const turn = document.createElement("article");
  turn.classList.add("turn", role);
  const speaker = document.createElement("p");
  speaker.className = "speaker";
  speaker.textContent = role === "user" ? "You" : "Gemini";
  const bubble = document.createElement("p");
  bubble.className = "bubble";
  bubble.textContent = text;
  turn.append(speaker, bubble);
  messages.append(turn);
  conversation.scrollTop = conversation.scrollHeight;
  return turn;
}

function updateControls() {
  send.disabled = pending !== null || !input.value.trim();
  loading.hidden = pending === null;
}

transcript.forEach(appendMessage);
input.addEventListener("input", updateControls);
input.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    if (!send.disabled) form.requestSubmit();
  }
});

document.querySelectorAll(".suggestions button").forEach((button) => {
  button.addEventListener("click", () => {
    input.value = button.textContent;
    updateControls();
    input.focus();
  });
});

document.querySelector("#new-chat").addEventListener("click", () => {
  pending?.abort();
  pending = null;
  transcript = [];
  saveTranscript();
  messages.replaceChildren();
  welcome.hidden = false;
  error.hidden = true;
  input.value = "";
  updateControls();
  input.focus();
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const text = input.value.trim();
  if (pending || !text || text.length > 4000) return;

  const controller = new AbortController();
  const userMessage = { role: "user", text };
  const turn = appendMessage(userMessage);
  pending = controller;
  input.value = "";
  error.hidden = true;
  updateControls();

  try {
    const headers = { "Content-Type": "application/json" };
    if (accessCode.value) headers["X-Chat-Access-Code"] = accessCode.value;
    const recent = transcript.slice(-24).map((message) => ({
      ...message,
      text: message.text.slice(0, 4000).trimEnd(),
    }));
    const response = await fetch("/api/chat", {
      method: "POST",
      headers,
      body: JSON.stringify({ messages: [...recent, userMessage] }),
      signal: controller.signal,
    });
    const result = await response.json().catch(() => ({}));
    if (controller.signal.aborted) return;
    if (response.status === 401) {
      accessCodeField.hidden = false;
      accessCode.focus();
    }
    if (!response.ok || typeof result.reply !== "string" || !result.reply.trim()) {
      throw new Error(typeof result.detail === "string" ? result.detail : "The assistant could not respond. Try again.");
    }
    const assistantMessage = { role: "assistant", text: result.reply };
    transcript.push(userMessage, assistantMessage);
    saveTranscript();
    appendMessage(assistantMessage);
  } catch (failure) {
    if (controller.signal.aborted) return;
    turn.remove();
    welcome.hidden = transcript.length > 0;
    if (!input.value) input.value = text;
    error.textContent = failure instanceof TypeError ? "Could not reach the chat server." : failure.message;
    error.hidden = false;
  } finally {
    if (pending === controller) {
      pending = null;
      updateControls();
    }
  }
});

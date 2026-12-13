const $ = (selector) => document.querySelector(selector);
const messagesEl = $("#messages");
const welcomeEl = $("#welcome");
const promptBox = $("#prompt");
const STORAGE_KEY = "cheezyt.chat.v1";
let mode = "chat";
let history = [];

function saveHistory() {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(history.slice(-40)));
  } catch {
    // Private browsing or storage limits should not break chat.
  }
}

function addMessage(role, text) {
  const el = document.createElement("div");
  el.className = "message " + role;
  el.textContent = text;
  messagesEl.appendChild(el);
  $("#chat-view").scrollTop = $("#chat-view").scrollHeight;
  return el;
}

function restoreHistory() {
  try {
    const saved = JSON.parse(localStorage.getItem(STORAGE_KEY) || "[]");
    if (!Array.isArray(saved)) return;
    history = saved.filter((m) =>
      m && (m.role === "user" || m.role === "assistant") &&
      typeof m.content === "string"
    ).slice(-40);
    if (history.length) {
      welcomeEl.classList.add("hidden");
      history.forEach((m) => addMessage(m.role, m.content));
    }
  } catch {
    history = [];
  }
}

function setMode(next) {
  mode = next;
  $("#mode-title").textContent = ({chat:"Chat",code:"Coding",study:"Homework",mcp:"MCP connections"})[mode];
  $("#chat-view").classList.toggle("hidden", mode === "mcp");
  $("#mcp-view").classList.toggle("hidden", mode !== "mcp");
  document.querySelectorAll(".nav").forEach((b) => b.classList.toggle("active", b.dataset.mode === mode));
  $("#sidebar").classList.remove("open");
  promptBox.placeholder = mode === "code"
    ? "Describe the code you want to build or fix..."
    : mode === "study"
      ? "What topic or homework question are you working on?"
      : "Message CheezyT...";
}

document.querySelectorAll(".nav").forEach((b) => b.addEventListener("click", () => setMode(b.dataset.mode)));
$("#menu").addEventListener("click", () => $("#sidebar").classList.toggle("open"));
$("#new-chat").addEventListener("click", () => {
  messagesEl.replaceChildren();
  history = [];
  saveHistory();
  welcomeEl.classList.remove("hidden");
  setMode("chat");
});
document.querySelectorAll("[data-prompt]").forEach((b) => b.addEventListener("click", () => {
  promptBox.value = b.dataset.prompt;
  promptBox.focus();
}));
promptBox.addEventListener("input", () => {
  promptBox.style.height = "auto";
  promptBox.style.height = Math.min(promptBox.scrollHeight, 160) + "px";
});

$("#composer").addEventListener("submit", async (event) => {
  event.preventDefault();
  const text = promptBox.value.trim();
  if (!text || mode === "mcp") return;
  welcomeEl.classList.add("hidden");
  promptBox.value = "";
  promptBox.style.height = "auto";
  addMessage("user", text);
  history.push({role:"user", content:text});
  saveHistory();

  const waiting = addMessage("assistant", "Thinking…");
  $("#send").disabled = true;
  try {
    const response = await fetch("/api/chat", {
      method: "POST",
      headers: {"Content-Type":"application/json"},
      body: JSON.stringify({messages:history, mode})
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.detail || "Request failed");
    waiting.textContent = data.reply || "The AI returned an empty response.";
    history.push({role:"assistant", content:waiting.textContent});
    saveHistory();
  } catch (error) {
    waiting.textContent = "I couldn't reach the CheezyT AI backend. " + error.message +
      "\n\nCheck that the service is deployed and its AI provider settings are correct.";
  } finally {
    $("#send").disabled = false;
  }
});

restoreHistory();
if ("serviceWorker" in navigator && location.protocol === "https:") {
  navigator.serviceWorker.register("/sw.js").catch(() => {});
}

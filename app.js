const $ = (selector) => document.querySelector(selector);
const messagesEl = $("#messages");
const welcomeEl = $("#welcome");
const promptBox = $("#prompt");
const STORAGE_KEY = "cheezyt.chat.v1";
const PERSONALITY_KEY = "cheezyt.personality.v1";
let mode = "chat";
let history = [];
let generatedApp = null;

function saveHistory() {
  try { localStorage.setItem(STORAGE_KEY, JSON.stringify(history.slice(-40))); } catch {}
}
function addMessage(role, text) {
  const el = document.createElement("div");
  el.className = "message " + role;
  el.textContent = text;
  messagesEl.appendChild(el);
  $("#chat-view").scrollTop = $("#chat-view").scrollHeight;
  return el;
}
function getPersonality() {
  try { return localStorage.getItem(PERSONALITY_KEY) || ""; } catch { return ""; }
}
function restoreHistory() {
  try {
    const saved = JSON.parse(localStorage.getItem(STORAGE_KEY) || "[]");
    if (!Array.isArray(saved)) return;
    history = saved.filter((m) => m && (m.role === "user" || m.role === "assistant") && typeof m.content === "string").slice(-40);
    if (history.length) {
      welcomeEl.classList.add("hidden");
      history.forEach((m) => addMessage(m.role, m.content));
    }
  } catch { history = []; }
}
function setMode(next) {
  mode = next;
  $("#mode-title").textContent = ({chat:"Chat",code:"Coding",study:"Homework",mcp:"MCP connections"})[mode];
  $("#chat-view").classList.toggle("hidden", mode === "mcp");
  $("#mcp-view").classList.toggle("hidden", mode !== "mcp");
  document.querySelectorAll(".nav").forEach((b) => b.classList.toggle("active", b.dataset.mode === mode));
  $("#sidebar").classList.remove("open");
  promptBox.placeholder = mode === "code" ? "Describe the code you want to build or fix..." : mode === "study" ? "What topic or homework question are you working on?" : "Message CheezyT...";
}
function openDialog(id) { $(id).classList.remove("hidden"); }
function closeDialog(id) { $(id).classList.add("hidden"); }

document.querySelectorAll(".nav").forEach((b) => b.addEventListener("click", () => setMode(b.dataset.mode)));
$("#menu").addEventListener("click", () => $("#sidebar").classList.toggle("open"));
$("#new-chat").addEventListener("click", () => {
  messagesEl.replaceChildren(); history = []; saveHistory(); welcomeEl.classList.remove("hidden"); setMode("chat");
});
document.querySelectorAll("[data-prompt]").forEach((b) => b.addEventListener("click", () => {
  promptBox.value = b.dataset.prompt; promptBox.focus();
}));
promptBox.addEventListener("input", () => {
  promptBox.style.height = "auto"; promptBox.style.height = Math.min(promptBox.scrollHeight, 160) + "px";
});

// The Create App button is the first step; only after it is tapped do we ask what to build.
$("#create-app-open").addEventListener("click", () => openDialog("#app-builder-dialog"));
$("#app-builder-close").addEventListener("click", () => closeDialog("#app-builder-dialog"));
$("#personality-open").addEventListener("click", () => {
  $("#personality-text").value = getPersonality();
  openDialog("#personality-dialog");
});
$("#personality-close").addEventListener("click", () => closeDialog("#personality-dialog"));
$("#personality-save").addEventListener("click", () => {
  try { localStorage.setItem(PERSONALITY_KEY, $("#personality-text").value.trim()); } catch {}
  closeDialog("#personality-dialog");
  $("#personality-status").textContent = "Personalization saved on this device.";
});
$("#app-builder-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const description = $("#app-description").value.trim();
  if (description.length < 8) return;
  const button = $("#build-app");
  button.disabled = true; button.textContent = "Building your app…";
  $("#app-build-error").textContent = "";
  try {
    const response = await fetch("/api/create-app", {
      method: "POST", headers: {"Content-Type":"application/json"},
      body: JSON.stringify({prompt: description, personality: getPersonality()})
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.detail || "App creation failed.");
    generatedApp = data;
    $("#generated-title").textContent = data.title;
    $("#generated-description").textContent = data.description;
    $("#app-preview").srcdoc = data.html;
    $("#generated-app-panel").classList.remove("hidden");
    closeDialog("#app-builder-dialog");
    $("#generated-app-panel").scrollIntoView({behavior:"smooth", block:"start"});
  } catch (error) {
    $("#app-build-error").textContent = error.message;
  } finally {
    button.disabled = false; button.textContent = "Build my app";
  }
});
$("#download-app").addEventListener("click", () => {
  if (!generatedApp) return;
  const blob = new Blob([generatedApp.html], {type:"text/html;charset=utf-8"});
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url; a.download = (generatedApp.title || "cheezyt-app").toLowerCase().replace(/[^a-z0-9]+/g,"-") + ".html";
  a.click(); URL.revokeObjectURL(url);
});
$("#install-app").addEventListener("click", () => {
  $("#install-result").textContent = "";
  $("#confirm-install").disabled = false;
  $("#confirm-install").textContent = "Install";
  openDialog("#install-dialog");
});
$("#install-close").addEventListener("click", () => closeDialog("#install-dialog"));
$("#confirm-install").addEventListener("click", () => {
  $("#install-result").textContent = "This is a visual preview. CheezyT cannot install an app through this simulated dialog.";
  $("#confirm-install").textContent = "OK";
  $("#confirm-install").disabled = true;
});

async function readEventStream(response, onToken) {
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw new Error(data.detail || "Request failed");
  }
  if (!response.body) throw new Error("Streaming is not supported by this browser.");
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  while (true) {
    const {value, done} = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, {stream:true});
    const events = buffer.split("\n\n");
    buffer = events.pop() || "";
    for (const event of events) {
      const line = event.split("\n").find((part) => part.startsWith("data: "));
      if (!line) continue;
      const payload = line.slice(6);
      if (payload === "[DONE]") return;
      const data = JSON.parse(payload);
      if (data.error) throw new Error(data.error);
      if (data.token) onToken(data.token);
    }
  }
}

$("#composer").addEventListener("submit", async (event) => {
  event.preventDefault();
  const text = promptBox.value.trim();
  if (!text || mode === "mcp") return;
  welcomeEl.classList.add("hidden");
  promptBox.value = ""; promptBox.style.height = "auto";
  addMessage("user", text);
  history.push({role:"user", content:text}); saveHistory();
  const answer = addMessage("assistant", "");
  $("#send").disabled = true;
  try {
    await readEventStream(await fetch("/api/chat", {
      method:"POST", headers:{"Content-Type":"application/json"},
      body:JSON.stringify({messages:history, mode, personality:getPersonality()})
    }), (token) => {
      answer.textContent += token;
      $("#chat-view").scrollTop = $("#chat-view").scrollHeight;
    });
    if (!answer.textContent) answer.textContent = "The AI returned an empty response.";
    history.push({role:"assistant", content:answer.textContent}); saveHistory();
  } catch (error) {
    answer.textContent = "I couldn't reach the CheezyT AI backend. " + error.message + "\n\nCheck the service and AI provider settings.";
  } finally { $("#send").disabled = false; }
});

restoreHistory();
if ("serviceWorker" in navigator && location.protocol === "https:") {
  navigator.serviceWorker.register("/sw.js").catch(() => {});
}

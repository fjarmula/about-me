const form = document.querySelector("#chat-form");
const input = document.querySelector("#message");
const send = document.querySelector("#send");
const messages = document.querySelector("#messages");
const history = [];

function sourceBar(sources) {
  if (!sources.length) return null;
  const bar = document.createElement("div");
  bar.className = "response-sources";
  sources.forEach(({ kind, label }) => {
    const tag = document.createElement("span");
    tag.className = `source-tag ${kind}`;
    tag.textContent = label;
    bar.append(tag);
  });
  return bar;
}

function addMessage(role, content, { error = false, html = false, sources = [] } = {}) {
  document.querySelector("#welcome")?.remove();
  const row = document.createElement("div");
  row.className = `message ${role}${error ? " error" : ""}`;
  if (role === "assistant") {
    const avatar = document.createElement("div");
    avatar.className = "avatar";
    avatar.textContent = "AI";
    row.append(avatar);
  }
  const wrapper = document.createElement("div");
  wrapper.className = "message-content";
  const provenance = sourceBar(sources);
  if (provenance) wrapper.append(provenance);
  const bubble = document.createElement("div");
  bubble.className = "bubble";
  if (html) {
    bubble.innerHTML = content;
    bubble.querySelectorAll("a").forEach((link) => {
      link.target = "_blank";
      link.rel = "noopener noreferrer";
    });
  } else bubble.textContent = content;
  wrapper.append(bubble);
  row.append(wrapper);
  messages.append(row);
  messages.scrollTop = messages.scrollHeight;
  return row;
}

function showThinking() {
  const row = addMessage("assistant", "");
  row.querySelector(".bubble").innerHTML = '<div class="activity"><span></span>Thinking…</div>';
  return row;
}

function resizeInput() {
  input.style.height = "auto";
  input.style.height = `${Math.min(input.scrollHeight, 150)}px`;
}

function setLoading(value) {
  send.disabled = input.disabled = value;
  if (!value) input.focus();
}

document.querySelectorAll("[data-question]").forEach((button) => button.addEventListener("click", () => {
  input.value = button.dataset.question;
  resizeInput();
  input.focus();
}));
input.addEventListener("input", resizeInput);
input.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey) {
    event.preventDefault();
    form.requestSubmit();
  }
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const message = input.value.trim();
  if (!message || send.disabled) return;
  const priorHistory = history.slice(-20);
  addMessage("user", message);
  history.push({ role: "user", content: message });
  input.value = "";
  resizeInput();
  setLoading(true);
  const thinking = showThinking();
  try {
    const response = await fetch("/chat", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ message, history: priorHistory }) });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || "Something went wrong.");
    addMessage("assistant", data.reply_html, { html: true, sources: data.sources || [] });
    history.push({ role: "assistant", content: data.reply });
  } catch (error) {
    addMessage("assistant", error.message || "Unable to reach the assistant.", { error: true });
  } finally {
    thinking.remove();
    setLoading(false);
  }
});

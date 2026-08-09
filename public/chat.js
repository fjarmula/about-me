const form = document.querySelector("#chat-form");
const input = document.querySelector("#message");
const sendButton = document.querySelector("#send");
const messages = document.querySelector("#messages");
const history = [];

function addMessage(role, content, isError = false, isHtml = false) {
  document.querySelector("#welcome")?.remove();

  const row = document.createElement("div");
  row.className = `message ${role}${isError ? " error" : ""}`;

  if (role === "assistant") {
    const avatar = document.createElement("div");
    avatar.className = "avatar";
    avatar.textContent = "AI";
    row.append(avatar);
  }

  const bubble = document.createElement("div");
  bubble.className = "bubble";
  if (isHtml) {
    bubble.innerHTML = content;
    bubble.querySelectorAll("a").forEach((link) => {
      link.target = "_blank";
      link.rel = "noopener noreferrer";
    });
  } else {
    bubble.textContent = content;
  }
  row.append(bubble);
  messages.append(row);
  messages.scrollTop = messages.scrollHeight;
  return row;
}

function showTyping() {
  const row = addMessage("assistant", "");
  const indicator = document.createElement("div");
  indicator.className = "typing";
  indicator.append(...Array.from({ length: 3 }, () => document.createElement("span")));
  row.querySelector(".bubble").append(indicator);
  return row;
}

function resizeInput() {
  input.style.height = "auto";
  input.style.height = `${Math.min(input.scrollHeight, 150)}px`;
}

function setLoading(loading) {
  sendButton.disabled = loading;
  input.disabled = loading;
  if (!loading) input.focus();
}

input.addEventListener("input", resizeInput);
document.querySelectorAll("[data-question]").forEach((button) => {
  button.addEventListener("click", () => {
    input.value = button.dataset.question;
    resizeInput();
    input.focus();
  });
});
input.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey) {
    event.preventDefault();
    form.requestSubmit();
  }
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const message = input.value.trim();
  if (!message || sendButton.disabled) return;

  const priorHistory = history.slice(-20);
  addMessage("user", message);
  history.push({ role: "user", content: message });
  input.value = "";
  resizeInput();
  setLoading(true);
  const typing = showTyping();

  try {
    const response = await fetch("/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message, history: priorHistory }),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || "Something went wrong.");

    addMessage("assistant", data.reply_html, false, true);
    history.push({ role: "assistant", content: data.reply });
  } catch (error) {
    addMessage("assistant", error.message || "Unable to reach the assistant.", true);
  } finally {
    typing.remove();
    setLoading(false);
  }
});

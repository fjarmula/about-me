const form = document.querySelector("#chat-form");
const input = document.querySelector("#message");
const sendButton = document.querySelector("#send");
const messages = document.querySelector("#messages");
const history = [];
const metaQuestions = new Set([
  "hello",
  "hey",
  "hi",
  "how are you",
  "thank you",
  "thanks",
  "who are you",
  "what are you",
  "what is your name",
  "introduce yourself",
]);
const githubTerms = [
  "github",
  "repository",
  "repositories",
  "repo",
  "project",
  "projects",
  "stack",
  "source code",
  "codebase",
  "commit",
  "commits",
];

function createSourceBar(sources) {
  if (sources.length === 0) return null;

  const bar = document.createElement("div");
  bar.className = "response-sources";

  for (const { kind, label } of sources) {
    const tag = document.createElement("span");
    tag.className = `source-tag ${kind}`;
    tag.textContent = label;
    bar.append(tag);
  }
  return bar;
}

function addMessage(role, content, options = {}) {
  const { error = false, html = false, sources = [] } = options;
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

  const sourceBar = createSourceBar(sources);
  if (sourceBar) wrapper.append(sourceBar);

  const bubble = document.createElement("div");
  bubble.className = "bubble";
  if (html) {
    bubble.innerHTML = content;
    for (const link of bubble.querySelectorAll("a")) {
      link.target = "_blank";
      link.rel = "noopener noreferrer";
    }
  } else {
    bubble.textContent = content;
  }

  wrapper.append(bubble);
  row.append(wrapper);
  messages.append(row);
  messages.scrollTop = messages.scrollHeight;
  return row;
}

function getActivity(message) {
  const normalized = message.toLowerCase().trim().replace(/[?.!]+$/, "");
  if (metaQuestions.has(normalized)) {
    return { kind: "neutral", label: "Thinking…" };
  }

  const usesGithub = githubTerms.some((term) =>
    new RegExp(`\\b${term.replace(" ", "\\s+")}\\b`).test(normalized),
  );
  return usesGithub
    ? { kind: "github", label: "Scanning GitHub repositories…" }
    : { kind: "documents", label: "Retrieving from Vector DB…" };
}

function showThinkingIndicator(message) {
  const activity = getActivity(message);
  const row = addMessage("assistant", "");
  row.querySelector(".bubble").innerHTML =
    `<div class="activity ${activity.kind}"><span></span>${activity.label}</div>`;
  return row;
}

function resizeInput() {
  input.style.height = "auto";
  input.style.height = `${Math.min(input.scrollHeight, 150)}px`;
}

function setLoading(isLoading) {
  sendButton.disabled = isLoading;
  input.disabled = isLoading;
  if (!isLoading) input.focus();
}

for (const button of document.querySelectorAll("[data-question]")) {
  button.addEventListener("click", () => {
    input.value = button.dataset.question;
    resizeInput();
    input.focus();
  });
}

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
  if (!message || sendButton.disabled) return;

  const previousMessages = history.slice(-20);
  addMessage("user", message);
  history.push({ role: "user", content: message });
  input.value = "";
  resizeInput();
  setLoading(true);
  const thinkingIndicator = showThinkingIndicator(message);

  try {
    const response = await fetch("/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message, history: previousMessages }),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || "Something went wrong.");

    addMessage("assistant", data.reply_html, {
      html: true,
      sources: data.sources || [],
    });
    history.push({ role: "assistant", content: data.reply });
  } catch (error) {
    addMessage("assistant", error.message || "Unable to reach the assistant.", {
      error: true,
    });
  } finally {
    thinkingIndicator.remove();
    setLoading(false);
  }
});

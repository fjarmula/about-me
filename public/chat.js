import { AssistantError, ask } from "./js/assistant.js";
import { pictureFor } from "./js/shapes.js";
import { Stage } from "./js/stage.js";

const HISTORY_LIMIT = 20;
const MESSAGE_LIMIT = 4000;
const TIMELINE_STARTS = 0.8; // screens scrolled

const find = (selector) => document.querySelector(selector);
const page = find("#page");
const pin = find("#pin");
const copy = find("#copy");
const talk = find("#talk");
const turns = find("#turns");
const caption = find("#caption");
const hint = find("#hint");
const form = find("#ask");
const input = find("#message");
const askButton = find("#send");
const apartButton = find("#apart");
const status = find("#status");
const ideas = document.querySelectorAll("#ideas button");

const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
const narrow = matchMedia(
  "(max-width: 759px) and (max-aspect-ratio: 13/10), (max-width: 899px) and (orientation: portrait)",
);
const touch = matchMedia("(hover: none)");

const history = [];
let busy = false;
let stage = null;
let glide = null; // the running movement of the conversation

/* ---------- the conversation ---------- */

const element = (tag, className, text = "") => {
  const node = document.createElement(tag);
  node.className = className;
  node.textContent = text;
  return node;
};

/** Change the conversation and let what is already there glide to its new place. */
function updateTalk(change, turn) {
  const anchor = turns.contains(turn) ? turn : (turns.lastElementChild ?? find("#name"));
  const before = anchor.getBoundingClientRect().top;
  glide?.cancel();
  change();
  talk.classList.toggle("started", turns.childElementCount > 0);
  showTurn(turn);
  markOverflow();
  const isGone = anchor.offsetHeight === 0;
  const moved = before - anchor.getBoundingClientRect().top;
  if (calm || isGone || Math.abs(moved) < 1) return;
  glide = find("#talk-inner").animate(
    [{ transform: `translateY(${moved}px)` }, { transform: "none" }],
    { duration: 260, easing: "cubic-bezier(.23, 1, .32, 1)" },
  );
  glide.onfinish = markOverflow;
}

/** Show the end of a short turn, or the beginning of one that does not fit. */
function showTurn(turn) {
  if (!turn.isConnected) return;
  const top = (node) =>
    node.getBoundingClientRect().top - talk.getBoundingClientRect().top + talk.scrollTop;
  const question = turn.querySelector(".question");
  const answer = turn.querySelector(".answer");
  // A very long question must not push its answer out of view.
  const start = question && answer && question.offsetHeight > 120 ? answer : turn;
  // The end of the previous answer stays in sight, to show that it is there.
  talk.scrollTop = top(start) - 38;
}

function markOverflow() {
  // While the text glides, its height is not the real one.
  if (glide?.playState === "running") return;
  const below = talk.scrollHeight - talk.clientHeight - talk.scrollTop;
  talk.classList.toggle("more-above", talk.scrollTop > 4);
  talk.classList.toggle("more-below", below > 4);
}

function sourceLine(sources) {
  const names = { documents: "his documents", github: "GitHub" };
  const used = [...new Set(sources.map(({ kind }) => names[kind]).filter(Boolean))];
  return used.length
    ? `From ${used.join(" and ")}`
    : "Answered without his documents or GitHub";
}

/** Screen readers hear one text per question instead of every step of it. */
function announce(text) {
  status.textContent = text;
  clearTimeout(status.clearing);
  // Later it would only be a second copy of what the page says.
  status.clearing = setTimeout(() => (status.textContent = ""), 5000);
}

/** What is wider than the column can be scrolled with the keyboard too. */
function reachWide() {
  for (const box of turns.querySelectorAll(".formula, pre")) {
    const isWide = box.scrollWidth > box.clientWidth;
    box.toggleAttribute("tabindex", isWide);
    if (!isWide) continue;
    box.tabIndex = 0;
    box.setAttribute("role", "group");
    box.setAttribute("aria-label", box.matches("pre") ? "Code" : "Formula");
  }
}

function renderAnswer(turn, { reply, reply_html: html, sources = [] }) {
  const answer = element("div", "answer");
  answer.innerHTML = html;
  answer.classList.toggle("long", reply.length > 320);
  for (const link of answer.querySelectorAll("a")) {
    link.target = "_blank";
    link.rel = "noopener noreferrer";
  }
  // Safari does not scroll a formula by itself.
  for (const formula of answer.querySelectorAll('math[display="block"]')) {
    const scroller = element("div", "formula");
    formula.replaceWith(scroller);
    scroller.append(formula);
  }
  const source = sourceLine(sources);
  turn.querySelector(".note").replaceWith(answer, element("p", "note", source));
  announce(`${answer.textContent.trim()} ${source}.`);
}

function renderError(turn, question, detail) {
  const retry = element("button", "plain", "Ask again");
  retry.type = "button";
  retry.addEventListener("click", () => {
    if (busy) return;
    turn.remove();
    // The button that had the focus is gone.
    talk.focus({ preventScroll: true });
    send(question);
  });
  turn.classList.add("failed");
  turn.querySelector(".note").replaceWith(element("p", "answer", detail), retry);
  announce(detail);
}

const STATUS = {
  documents: "Reading his documents",
  github: "Reading his GitHub",
  both: "Reading his documents and GitHub",
};

/** Follow the steps of one question, on the page and in the dots. */
async function follow(question, status) {
  const reading = new Set();
  for await (const event of ask(question, history.slice(-HISTORY_LIMIT))) {
    if (event.type === "answer") return event;
    if (event.type === "route") {
      stage?.showRoute(event.route);
      status(event.route === "general" ? "Writing the answer" : "Working on the answer");
    } else if (event.type === "source" && event.state === "reading") {
      reading.add(event.kind);
      stage?.showReading(event.kind);
      status(reading.size > 1 ? STATUS.both : STATUS[event.kind]);
    } else if (event.type === "source" && event.state === "done") {
      reading.delete(event.kind);
      stage?.showRead(event.kind);
      status(reading.size ? STATUS[[...reading][0]] : "Writing the answer");
    }
  }
  throw new AssistantError("The answer was cut off.");
}

function setBusy(isBusy) {
  busy = isBusy;
  document.body.classList.toggle("busy", isBusy);
  // A really disabled button would lose the keyboard focus.
  for (const button of [askButton, apartButton, ...ideas]) {
    button.setAttribute("aria-disabled", isBusy);
  }
}

async function send(question) {
  if (busy) return;
  setBusy(true);
  closeApart();
  page.scrollTop = 0;
  stage?.backToTop();

  const turn = element("article", "turn");
  const note = element("p", "note", "Reading the question");
  turn.append(element("h2", "question", question), note);
  updateTalk(() => {
    turns.append(turn);
    document.body.classList.add("talking");
  }, turn);
  announce("Working on the answer.");
  stage?.ask();

  try {
    const answer = await follow(question, (text) => {
      if (text) note.textContent = text;
    });
    updateTalk(() => renderAnswer(turn, answer), turn);
    reachWide();
    history.push(
      { role: "user", content: question },
      // The server accepts messages of at most this length.
      { role: "assistant", content: answer.reply.slice(0, MESSAGE_LIMIT) },
    );
    stage?.finish(pictureFor(question, answer.reply), answer.sources);
  } catch (error) {
    const detail =
      error instanceof AssistantError ? error.message : "Something went wrong.";
    if (!(error instanceof AssistantError)) console.error(error);
    updateTalk(() => renderError(turn, question, detail), turn);
    stage?.finish("portrait");
  } finally {
    setBusy(false);
  }
}

/* ---------- the question field ---------- */

function resizeInput() {
  input.style.height = "auto";
  // The border is not part of scrollHeight.
  input.style.height = `${Math.min(input.scrollHeight + 4, 140)}px`;
  markOverflow();
}

function submit(question) {
  const text = question.trim().slice(0, MESSAGE_LIMIT);
  if (!text || busy) return false;
  // On a phone the keyboard would cover the answer.
  if (touch.matches) input.blur();
  send(text);
  return true;
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
  if (!submit(input.value)) return;
  input.value = "";
  resizeInput();
});
input.addEventListener("input", resizeInput);
input.addEventListener("keydown", (event) => {
  if (event.key !== "Enter" || event.shiftKey || event.isComposing) return;
  event.preventDefault();
  form.requestSubmit();
});
for (const idea of ideas) {
  idea.addEventListener("click", () => submit(idea.textContent));
}

// iOS lays the keyboard over the page, so the page is fitted into what is left.
// On a phone held sideways that is room for the field alone.
const CRAMPED = 150;
let wasCramped = false;
function fitKeyboard() {
  const { height, pageTop, scale } = window.visualViewport;
  // Not innerHeight, because in Safari it shrinks together with the visible part.
  const covered = document.documentElement.clientHeight - height;
  const open = document.activeElement === input && scale === 1 && covered > 120;
  const cramped = open && height < CRAMPED;
  document.body.classList.toggle("typing", open);
  if (document.body.classList.toggle("cramped", cramped) !== wasCramped) resizeInput();
  wasCramped = cramped;
  pin.style.height = open ? `${height}px` : "";
  pin.style.transform = open && pageTop ? `translateY(${pageTop}px)` : "";
}
if (window.visualViewport) {
  window.visualViewport.addEventListener("resize", fitKeyboard);
  window.visualViewport.addEventListener("scroll", fitKeyboard);
  input.addEventListener("blur", fitKeyboard);
}

/* ---------- the assistant taken apart ---------- */

const apartNote = element(
  "p",
  "turn answer",
  "Every question goes to the router. It decides whether to read his documents, his GitHub, both or neither.",
);

function closeApart() {
  apartButton.textContent = "Take the assistant apart";
  if (apartNote.isConnected) updateTalk(() => apartNote.remove(), apartNote);
}

apartButton.addEventListener("click", () => {
  if (busy) return;
  page.scrollTop = 0;
  stage?.backToTop();
  if (apartNote.isConnected) {
    closeApart();
    stage?.showPortrait();
    return;
  }
  apartButton.textContent = "Put Filip back together";
  updateTalk(() => turns.append(apartNote), apartNote);
  announce(apartNote.textContent);
  stage?.takeApart();
});

/* ---------- the timeline ---------- */

function swapText(node, text) {
  if (node.dataset.text === text) return;
  node.dataset.text = text;
  node.classList.add("off");
  clearTimeout(node.swap);
  node.swap = setTimeout(() => {
    node.textContent = text;
    node.classList.remove("off");
  }, calm ? 0 : 160);
}

function showProgress(progress) {
  const inTimeline = progress > TIMELINE_STARTS;
  talk.classList.toggle("off", inTimeline);
  // What becomes inert loses the focus, and then the keyboard scrolls nothing.
  if (inTimeline && talk.contains(document.activeElement)) page.focus({ preventScroll: true });
  talk.inert = inTimeline;
  caption.classList.toggle("off", !inTimeline);
  hint.classList.toggle("gone", progress > 0.13);
  if (!inTimeline) return;
  const { title, text, date } = stage.timeline.caption();
  swapText(caption.querySelector("h2"), title);
  swapText(caption.querySelector(".answer"), text);
  swapText(caption.querySelector(".note"), date);
}

const screensScrolled = () => page.scrollTop / (page.clientHeight || 1);
page.addEventListener("scroll", () => stage?.scrollTo(screensScrolled()), { passive: true });
page.addEventListener("pointermove", (event) => {
  if (event.pointerType === "mouse") stage?.dots.movePointer(event.clientX, event.clientY);
});
page.addEventListener("pointerleave", () => stage?.dots.movePointer());
talk.addEventListener("scroll", markOverflow, { passive: true });
new ResizeObserver(() => {
  markOverflow();
  reachWide();
}).observe(talk);

/** Where a node starts in its container, also while the text between them glides. */
function offsetIn(container, node) {
  let top = 0;
  // Which parents count depends on their effects, such as a blur.
  for (let at = node; at && at !== container; at = at.offsetParent) top += at.offsetTop;
  return top;
}

const inset = (name) => parseFloat(getComputedStyle(pin).getPropertyValue(name)) || 0;

const canvas = find("#portrait");
const tone = new Image();
tone.addEventListener("load", () => {
  stage = new Stage({
    canvas,
    tone,
    labels: find("#layers"),
    events: find("#steps"),
    calm,
    narrow: () => narrow.matches,
    textEdge: () => copy.offsetLeft + copy.offsetWidth,
    textTop: () => offsetIn(pin, find("#name")),
    safeLeft: () => inset("--safe-left"),
    safeRight: () => inset("--safe-right"),
  });
  // Only now there is a timeline to scroll to.
  find(".track").style.setProperty("--screens", stage.timeline.screens);
  document.body.classList.add("staged");
  // The arrow keys and Page Down scroll what has the focus.
  if (document.activeElement === document.body) page.focus({ preventScroll: true });
  stage.onProgress = showProgress;
  // A quick visitor may have asked before the portrait was loaded.
  if (busy) stage.ask();
  stage.scrollTo(screensScrolled());
});
tone.src = canvas.dataset.tone;

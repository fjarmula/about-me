// Talks to the server. The stream reports every step; when the server does not
// have it, the plain endpoint gives the same answer in one piece.
const MISSING = [404, 405, 501];
let streamIsMissing = false;

export class AssistantError extends Error {}

const post = (url, body) =>
  fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  }).catch(() => {
    throw new AssistantError("The assistant could not be reached. Check your connection.");
  });

async function errorFrom(response) {
  const data = await response.json().catch(() => null);
  // Validation errors arrive as a list, which means nothing to a visitor.
  return new AssistantError(
    typeof data?.detail === "string" ? data.detail : "Something went wrong.",
  );
}

async function* lines(stream) {
  const reader = stream.getReader();
  const decoder = new TextDecoder();
  let rest = "";
  try {
    while (true) {
      const { done, value } = await reader.read();
      rest += done ? decoder.decode() : decoder.decode(value, { stream: true });
      const complete = rest.split("\n");
      rest = done ? "" : complete.pop();
      for (const line of complete) if (line.trim()) yield line;
      if (done) return;
    }
  } finally {
    reader.cancel().catch(() => {});
  }
}

/**
 * Yields `route` and `source` events and ends with one `answer`.
 * Throws an AssistantError when there is no answer.
 */
export async function* ask(message, history) {
  const body = { message, history };

  if (!streamIsMissing) {
    const response = await post("/chat/stream", body);
    if (response.ok) {
      try {
        for await (const line of lines(response.body)) {
          const event = JSON.parse(line);
          if (event.type === "error") throw new AssistantError(event.detail);
          yield event;
          if (event.type === "answer") return;
        }
      } catch (error) {
        if (error instanceof AssistantError) throw error;
      }
      throw new AssistantError("The answer was cut off.");
    }
    if (!MISSING.includes(response.status)) throw await errorFrom(response);
    streamIsMissing = true;
  }

  const response = await post("/chat", body);
  if (!response.ok) throw await errorFrom(response);
  yield { type: "answer", ...(await response.json()) };
}

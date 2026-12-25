/**
 * A second model that reads answers like a strict colleague. It comes from another family than the writer, because a model
 * likes its own mistakes. It has no part in the app: its opinion only counts here, and claims.ts shows how good it is.
 */

const OLLAMA = process.env.OLLAMA_URL ?? "http://127.0.0.1:11434";
export const JUDGE = process.env.JUDGE ?? "qwen2.5vl:7b";

async function decide(rules: string, text: string): Promise<boolean> {
  const answer = await fetch(`${OLLAMA}/api/chat`, {
    method: "POST",
    body: JSON.stringify({
      model: JUDGE,
      stream: false,
      options: { temperature: 0, num_predict: 200, num_ctx: 8192 },
      // The reason comes first: a model that has to explain before it decides, decides better.
      format: {
        type: "object",
        properties: { reason: { type: "string" }, verdict: { type: "string", enum: ["yes", "no"] } },
        required: ["reason", "verdict"],
      },
      messages: [
        { role: "system", content: rules },
        { role: "user", content: text },
      ],
    }),
  });
  if (!answer.ok) throw new Error(`The judge failed: ${answer.status} ${await answer.text()}`);
  const { message } = await answer.json<{ message: { content: string } }>();
  return /"verdict"\s*:\s*"yes"/.test(message.content);
}

const PROVEN = `You check whether a text proves a statement.
Say "yes" only if everything in the statement follows from the text: every number with its unit, who has to do it, every condition and every "not". Other words for the same thing are fine.
Say "no" if one part is different, is missing its condition, or is not in the text. What you know from elsewhere does not count.
Give the reason in one short sentence, and then the verdict.`;

export const isProven = (statement: string, text: string) =>
  decide(PROVEN, `Text:\n${text}\n\nStatement:\n${statement}`);

const RIGHT = `You compare an answer with the right answer that an expert wrote.
Say "yes" if the answer gives the person the same information that matters for the question. It may be longer or use other words.
Say "no" if it contradicts the expert, misses the main point, or answers although the expert says that the documents do not say it.
Give the reason in one short sentence, and then the verdict.`;

export const isRight = (question: string, reference: string, answer: string) =>
  decide(
    RIGHT,
    `Question:\n${question}\n\nRight answer of the expert:\n${reference}\n\nAnswer to check:\n${answer}`,
  );

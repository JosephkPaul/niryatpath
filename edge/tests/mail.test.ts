import { expect, test } from "vitest";
import { talk } from "../src/mail.ts";

/** A mail server that answers each command with the next line of a script. */
function server(answers: string[]) {
  const heard: string[] = [];
  const { readable, writable } = new TransformStream<Uint8Array, Uint8Array>();
  const writer = writable.getWriter();
  const say = () => writer.write(new TextEncoder().encode(answers.shift() ?? "221 Bye\r\n"));
  void say();
  const line = {
    readable,
    writable: new WritableStream<Uint8Array>({
      write(bytes) {
        heard.push(new TextDecoder().decode(bytes));
        void say();
      },
    }),
  };
  return { line, heard };
}

const MAIL = { to: "asha@example.com", subject: "123456 is your code", text: "Your code is 123456.\n₹" };

test("speaks SMTP and sends the text", async () => {
  const { line, heard } = server([
    "220 smtp ready\r\n",
    "250-smtp.gmail.com\r\n250-SIZE 100\r\n250 AUTH PLAIN\r\n",
    "235 ok\r\n",
    "250 ok\r\n",
    "250 ok\r\n",
    "354 go ahead\r\n",
    "250 ok\r\n",
  ]);
  await talk(line, "me@gmail.com", "secret", MAIL);
  expect(heard.map((words) => words.split("\r\n")[0])).toEqual([
    "EHLO niryatpath",
    `AUTH PLAIN ${btoa("\0me@gmail.com\0secret")}`,
    "MAIL FROM:<me@gmail.com>",
    "RCPT TO:<asha@example.com>",
    "DATA",
    "From: NiryatPath <me@gmail.com>",
    "QUIT",
  ]);
  const [, body = ""] = heard[5]?.split("\r\n\r\n") ?? [];
  expect(Buffer.from(body.replace("\r\n.\r\n", ""), "base64").toString()).toBe(MAIL.text);
});

test("says why the server refused, and stops", async () => {
  const { line, heard } = server([
    "220 ready\r\n",
    "250 ok\r\n",
    "535 5.7.8 Username and Password not accepted\r\n",
  ]);
  await expect(talk(line, "me@gmail.com", "wrong", MAIL)).rejects.toThrow("535 5.7.8");
  expect(heard).toHaveLength(2);
});

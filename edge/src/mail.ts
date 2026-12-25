/** Sends one plain email through Gmail (SMTP with TLS, port 465). A free Gmail address may send 500 a day. */

import type { Env } from "./env.ts";
import { within } from "./http.ts";

const HOST = { hostname: "smtp.gmail.com", port: 465 };

export interface Mail {
  to: string;
  subject: string;
  text: string;
}

/** The part of a socket that we need, so that a test can play the server. */
export interface Line {
  readable: ReadableStream<Uint8Array>;
  writable: WritableStream<Uint8Array>;
}

const base64 = (text: string) => btoa(String.fromCharCode(...new TextEncoder().encode(text)));

/** A line that starts with a dot would end the message, so it gets a second one. */
function content(from: string, { to, subject, text }: Mail): string {
  const lines = [
    `From: NiryatPath <${from}>`,
    `To: <${to}>`,
    `Subject: =?utf-8?B?${base64(subject)}?=`,
    `Date: ${new Date().toUTCString().replace("GMT", "+0000")}`,
    `Message-ID: <${crypto.randomUUID()}@niryatpath>`,
    "MIME-Version: 1.0",
    "Content-Type: text/plain; charset=utf-8",
    "Content-Transfer-Encoding: base64",
    "",
    ...(base64(text).match(/.{1,76}/g) ?? []),
  ];
  return lines.join("\r\n").replace(/^\./gm, "..");
}

export async function talk(line: Line, user: string, password: string, mail: Mail): Promise<void> {
  const reader = line.readable.getReader();
  const writer = line.writable.getWriter();
  const decoder = new TextDecoder();
  let received = "";

  /** An answer can have several lines. The last one has a space behind its number: "250 OK". */
  async function expect(code: string): Promise<void> {
    for (;;) {
      const last = /^(\d{3}) .*\r\n/m.exec(received);
      if (last) {
        received = "";
        if (last[1] !== code) throw new Error(`The mail server refused: ${last[0].trim()}`);
        return;
      }
      const { value, done } = await reader.read();
      if (done) throw new Error("The mail server closed the connection.");
      received += decoder.decode(value, { stream: true });
    }
  }
  const say = (text: string) => writer.write(new TextEncoder().encode(`${text}\r\n`));

  await expect("220");
  await say("EHLO niryatpath");
  await expect("250");
  await say(`AUTH PLAIN ${base64(`\0${user}\0${password}`)}`);
  await expect("235");
  await say(`MAIL FROM:<${user}>`);
  await expect("250");
  await say(`RCPT TO:<${mail.to}>`);
  await expect("250");
  await say("DATA");
  await expect("354");
  await say(`${content(user, mail)}\r\n.`);
  await expect("250");
  await say("QUIT");
}

export async function sendMail(env: Env, mail: Mail): Promise<void> {
  if (env.LOCAL_URL) {
    await fetch(`${env.LOCAL_URL}/mail`, { method: "POST", body: JSON.stringify(mail) });
    return;
  }
  if (!env.MAIL_USER || !env.MAIL_PASSWORD) throw new Error("MAIL_USER and MAIL_PASSWORD are missing.");
  const { connect } = await import("cloudflare:sockets"); // exists only at Cloudflare, and the tests run elsewhere
  const socket = connect(HOST, { secureTransport: "on", allowHalfOpen: false });
  try {
    await within(20, talk(socket, env.MAIL_USER, env.MAIL_PASSWORD, mail), "The mail server");
  } finally {
    await socket.close().catch(() => {});
  }
}

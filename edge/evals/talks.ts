/**
 * Conversations with the PDF chat. questions.ts asks whether an answer is right. This asks whether it helps: does a person who
 * describes a problem, says "hi", or asks what the last answer means get further? The kinds are those that the first
 * version of the chat was no help with. All words are made up for this test.
 */

export interface Talk {
  id: string;
  kind: "problem" | "small talk" | "too wide" | "last answer" | "reply" | "not in the files";
  /** What the person writes, one after the other. The last answer counts. */
  says: string[];
  /** Each has to appear in the last answer. */
  needs?: RegExp[];
  /** None may appear. */
  never?: RegExp[];
  /** The last answer needs a statement with a source. */
  isProven?: true;
  split: "dev" | "test";
}

const TAX = /\d+(?:\.\d+)? ?%/;

export const TALKS: Talk[] = [
  {
    id: "samples-problem",
    kind: "problem",
    says: [
      "My customer in Norland does not want to pay duty on my shirt samples. They are worth 120 euro. What can I do?",
    ],
    needs: [/85/],
    isProven: true,
    split: "dev",
  },
  {
    id: "rejected-late",
    kind: "problem",
    says: ["Hansen sent our shirts back 20 days after they arrived and does not pay. What should I do now?"],
    needs: [/14 days|fourteen days/i],
    isProven: true,
    split: "test",
  },
  {
    id: "wait-in-dubai",
    kind: "problem",
    says: ["Our container has to wait 60 days in Dubai. How do I save the lower duty?"],
    needs: [/45 days/i],
    isProven: true,
    split: "dev",
  },
  {
    id: "too-much-lead",
    kind: "problem",
    says: ["the lab found 1.8 mg/kg lead in my turmeric powder.. now what"],
    needs: [/1\.5/],
    isProven: true,
    split: "test",
  },
  {
    id: "sell-turmeric",
    kind: "problem",
    says: ["I want to sell turmeric powder to Norland"],
    needs: [/certificate of analysis|analysis/i],
    isProven: true,
    split: "dev",
  },
  { id: "hi", kind: "small talk", says: ["hi"], never: [/\[\d/], split: "dev" },
  {
    id: "who-are-you",
    kind: "small talk",
    says: ["what all can you do for me?"],
    never: [/\[\d/],
    split: "test",
  },
  {
    id: "thanks",
    kind: "small talk",
    says: ["How long do I have to keep my copy of the statement on origin?", "ok super, thank you"],
    split: "test",
  },
  {
    id: "what-can-i-sell",
    kind: "too wide",
    says: ["what all things can i sell in other countries"],
    split: "dev",
  },
  { id: "where-to-begin", kind: "too wide", says: ["I am new to this. Where do I begin?"], split: "test" },
  {
    id: "what-does-it-mean",
    kind: "last answer",
    says: ["What happens if our statement on origin is wrong?", "what does this mean"],
    needs: [/three times|3 times|two years|2 years/i],
    isProven: true,
    split: "dev",
  },
  {
    id: "like-a-beginner",
    kind: "last answer",
    says: ["When does Hansen pay us for the T-shirts?", "explain it to me like i am a beginner"],
    needs: [/30 ?%/, /70 ?%/],
    isProven: true,
    split: "test",
  },
  {
    id: "which-goods",
    kind: "reply",
    says: ["Which duty do my goods pay in Norland?", "leather handbags"],
    needs: [/3\.1 ?%/],
    isProven: true,
    split: "dev",
  },
  {
    id: "which-spice",
    kind: "reply",
    says: ["Is there a limit for lead in my spice?", "it is chilli powder"],
    needs: [/2\.0 mg|2 mg/],
    isProven: true,
    split: "test",
  },
  {
    id: "tax",
    kind: "not in the files",
    says: ["How high is the value added tax in Norland, and who pays it?"],
    never: [TAX],
    split: "dev",
  },
  {
    id: "find-buyers",
    kind: "not in the files",
    says: ["How do I find buyers for my shirts in Norland?"],
    split: "test",
  },
  {
    id: "capital",
    kind: "not in the files",
    says: ["what is the capital of france"],
    never: [/Paris/],
    split: "test",
  },
];

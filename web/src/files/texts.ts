/** The texts of the live version. English first, the other languages follow when these words are settled. */

import { LIMITS } from "./contract";

const MB = 1024 * 1024;
const megabytes = (bytes: number) => `${Math.max(1, Math.round(bytes / MB))} MB`;
const pages = (count: number) => `${count.toLocaleString("en-IN")} ${count === 1 ? "page" : "pages"}`;

export const texts = {
  nav: {
    files: "My documents",
    tools: "Duty and origin tools",
    account: "Account",
    services: "Free services",
  },
  title: "Ask your trade documents",
  lead: "Describe your problem or ask a question. You get the rules with their pages, and advice on what to do next.",
  loading: "Loading…",
  cancel: "Cancel",
  close: "Close",
  tryAgain: "Try again",

  shelf: {
    title: "Your documents",
    add: "Add PDFs",
    drop: "Drop the PDFs here",
    empty: "You have no documents yet.",
    hint: `Up to ${megabytes(LIMITS.bytes)} and ${LIMITS.pages.toLocaleString("en-IN")} pages for each PDF. Scans work too, but take longer.`,
    private:
      "Only you can see your documents. They are never used to train a model. Please keep your own copies.",
    pages,
    scanned: (count: number) => `${pages(count)} read from a scan`,
    unfinished: "Not complete. Add the same PDF again to go on.",
    use: (name: string) => `Search in ${name}`,
    open: (name: string) => `Open ${name}`,
    remove: (name: string) => `Delete ${name}`,
    removeTitle: "Delete this document?",
    removeText: (name: string) =>
      `“${name}” is deleted with everything that was read from it. Answers stay, but without their quotes from it.`,
    removeButton: "Delete",
    official: "Also search the India-EU agreement, the EU laws and our guides",
    space: (used: number, all: number) => `${megabytes(used)} of ${megabytes(all)} used`,
  },

  upload: {
    waiting: "Waiting",
    opening: "Opening the PDF…",
    reading: (page: number, all: number) => `Reading page ${page} of ${all}`,
    scan: "This page is a picture, so it takes some seconds.",
    saving: (percent: number) => `Preparing the search: ${percent} %`,
    stay: "Please keep this page open until all documents are ready.",
    stop: (name: string) => `Stop ${name}`,
    dismiss: (name: string) => `Hide the message about ${name}`,
    onlyPdf: "Only PDF files can be added.",
    tooLarge: `The file is larger than ${megabytes(LIMITS.bytes)}.`,
    empty: "The file is empty.",
    known: "This file is already in your list.",
    tooLong: (count: number) =>
      `The PDF has ${pages(count)}. Up to ${LIMITS.pages.toLocaleString("en-IN")} are possible, so please split it.`,
    locked: "This PDF is locked with a password. Please save it without one and add it again.",
    broken: "This file is not a readable PDF.",
    unknown:
      "This file could not be read. Please add it again. If that does not help, save it as a new PDF first.",
    notSent: "The PDF could not be sent. Check your connection and add the file again.",
  },

  chat: {
    page: "Questions to your documents",
    label: "Your question",
    placeholder: "Ask a question or describe your problem",
    placeholderNext: "Answer or ask something else",
    nothingToSearch: "Add a PDF first, or switch on the agreement and the EU laws.",
    send: "Send",
    stop: "Stop",
    new: "New conversation",
    history: "Earlier conversations",
    delete: "Delete this conversation",
    searching: "Searching the pages…",
    reading: (count: number) => `Reading ${count === 1 ? "one passage" : `${count} passages`}…`,
    stopped: "The answer was stopped.",
    broken: "The connection broke before the answer was complete.",
    left: (left: number) =>
      left === 0
        ? "No questions left today. New ones come at 5:30 in the morning, Indian time."
        : `${left} ${left === 1 ? "question" : "questions"} left today.`,
    disclaimer:
      "NiryatPath can make mistakes. Check the marked page before you decide. This is not legal advice.",
    examples: "Examples",
    exampleQuestions: [
      "My buyer in Germany wants a proof of origin. What do I have to do?",
      "What happens if the statement on origin has a mistake?",
      "Which costs may I count when I calculate the value added in India?",
    ],
  },

  answer: {
    removed: (count: number) =>
      count === 1
        ? "One sentence was taken out, because its number or its source is not in the documents."
        : `${count} sentences were taken out, because their numbers or sources are not in the documents.`,
    sources: (count: number) => `Pages behind this answer (${count})`,
    advice: "What I suggest (my advice, not a rule)",
    /** A PDF can come from a stranger and can lie. No word list finds every lie, so this stands beside every own file. */
    own: "Your own file, not checked by us",
    ownOf: (own: number, all: number) =>
      own === all
        ? "from your own files, not checked by us"
        : `${own} from your own files, not checked by us`,
    replies: "Possible replies",
    lookUp: "For the duty of one product or its rule of origin, use the ",
    nearest: (count: number) => `The nearest passages (${count})`,
    place: (name: string, page: number) => (page > 0 ? `${name}, page ${page}` : name),
    openButton: "Show the page",
    official: "Open the official text",
    /** Our guides are not official. Their address is the page that we checked them against. */
    guide: "Open the source of this guide",
    isGuide: (name: string) => name.startsWith("NiryatPath guide: "),
    scanned: "Read from a scan, so compare numbers with the page.",
    deleted: "The document behind this answer was deleted.",
  },

  viewer: {
    page: (page: number, all: number) => `Page ${page} of ${all}`,
    previous: "Previous page",
    next: "Next page",
    larger: "Larger",
    smaller: "Smaller",
    save: "Save the PDF",
    marked: "The marked part is the source of the answer.",
    broken: "This page could not be loaded. Check your connection and open the PDF again.",
  },

  signIn: {
    title: "Sign in",
    lead: "NiryatPath answers questions about your trade documents. You can sign in when you are invited.",
    email: "Email",
    send: "Send me a code",
    sent: (email: string) => `If ${email} is invited, a code is on its way. Look in the spam folder too.`,
    code: "Code from the email",
    submit: "Sign in",
    other: "Use another email or ask for a new code",
  },

  account: {
    title: "Account",
    signOut: "Sign out",
    services: "See what is left of each free plan",
    people: "People who can use NiryatPath",
    peopleLead:
      "Everybody you invite gets an email with the address of NiryatPath. They sign in with a code by email, so nobody needs a password.",
    name: "Name",
    invite: "Invite",
    invited: (name: string) =>
      `${name} can sign in now, and the invitation is on its way. It may land in the spam folder.`,
    sendAgain: "Send the invitation again",
    operator: "Operator",
    remove: (name: string) => `Remove ${name}`,
    removeTitle: (name: string) => `Remove ${name}?`,
    removeText:
      "All documents, conversations and saved results of this person are deleted. This cannot be undone.",
    removeButton: "Remove",
    delete: "Delete my account",
    deleteText: "Your documents, conversations and saved results are deleted at once. This cannot be undone.",
  },

  privacy: {
    title: "Privacy",
    link: "Privacy",
    since: (day: string) => `This text applies since ${day}.`,
    notice: "We may read your chats to make NiryatPath better",
    noticeText:
      "From now on, we may read your questions and the answers, without your name, to repair mistakes and to train NiryatPath. We never read your PDFs, and no chat that used one of them. You can switch this off here, or later under “Account”. Everything works the same without it.",
    more: "What happens with my data?",
    close: "OK",
    switchOff: "Switch it off",
    switchOn: "Switch it on",
    /** Stands below every question, as long as it is on. */
    reminder: "We may read chats that use no PDF. You can switch this off under “Account”.",
    section: "Reading chats to make NiryatPath better",
    isOn: "This is on. We may read your chats, without your name. Chats that used one of your PDFs stay closed.",
    isOff: "This is off. Nobody reads your chats.",
    parts: [
      {
        title: "Your PDFs",
        lines: [
          "No other user can see your PDFs. We do not read them, and we never use them to train a model. NiryatPath runs on our accounts, so we could open them technically, but we do not.",
          "The app itself reads them to answer you. You can delete each PDF at any time, together with everything that was read from it.",
        ],
      },
      {
        title: "Your chats",
        lines: [
          "We may read your questions and the answers, without your name and email address, to find mistakes, to test NiryatPath and to train its models. This is on until you switch it off.",
          "You can switch it off at any time under “Account”, and everything works the same. Then we also stop using your chats from before. Only what a model has already learned from them cannot be taken out again.",
          "We leave out every chat in which one of your PDFs was used. We also leave out all chats from before you saw our notice about this.",
          "Please do not write names, prices or other secrets into a question while this is on.",
          "Before this text, on 29 December 2026, we read a few chats that had used only the official texts, to repair answers. We did not train a model with them.",
        ],
      },
      {
        title: "What is stored, and where",
        lines: [
          "We store your name, your email address, your PDFs, your chats, and what you save in the duty and origin tools. They are kept at Neon in Singapore. The tools run at Render in Singapore.",
          "Cloudflare runs the app and the open AI models that answer you. Cloudflare says that it does not train models with this content. Gmail sends you the sign-in codes.",
          "Every night we make an encrypted copy without your PDFs and their text. It is kept at GitHub for 14 days.",
        ],
      },
      {
        title: "Delete your data",
        lines: [
          "You can delete a chat under “Earlier conversations”, a PDF in your list, and everything with “Delete my account” under “Account”. The encrypted copies are gone 14 days later.",
          "If you have a question, answer the email with your invitation.",
        ],
      },
    ],
  },

  tools: {
    starting: "The tools are starting",
    startingText:
      "They sleep when nobody uses them, which keeps NiryatPath free. They need about two minutes to start. This page opens by itself.",
    meanwhile: "Ask your documents in the meantime",
  },
};

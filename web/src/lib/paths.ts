/** Where the trade assistant lives. In the live version the start page belongs to the documents of the user. */
export const ASSISTANT = import.meta.env.MODE === "live" ? "/assistant" : "/";

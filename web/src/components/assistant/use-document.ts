import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { api, type Schema } from "~/api/client";
import { useLanguage } from "~/i18n";
import { useAssistantTexts } from "~/i18n/assistant";
import { ensureAccount } from "./use-chat";

const PHOTOS = ["image/jpeg", "image/png", "image/webp"];

export function acceptedTypes(abilities: Schema["Abilities"] | undefined): string[] {
  return [...(abilities?.photos ? PHOTOS : []), ...(abilities?.documents ? ["application/pdf"] : [])];
}

export interface ShownDocument {
  name: string;
  /** null while it is being read. */
  reading: Schema["DocumentReading"] | null;
}

/** A document that the user shows. Its facts only count after "Use this". */
export function useDocument(abilities: Schema["Abilities"] | undefined) {
  const { language } = useLanguage();
  const texts = useAssistantTexts().file;
  const client = useQueryClient();
  const [shown, setShown] = useState<ShownDocument | null>(null);
  const [problem, setProblem] = useState("");
  const running = useRef<AbortController | null>(null);

  useEffect(() => () => running.current?.abort(), []);

  function clear() {
    running.current?.abort();
    setShown(null);
    setProblem("");
  }

  async function read(file: File) {
    clear();
    if (!acceptedTypes(abilities).includes(file.type)) {
      const kinds = (["photos", "documents"] as const).filter((kind) => abilities?.[kind]);
      setProblem(texts.wrongType(kinds.map((kind) => texts.kinds[kind]).join(", ")));
      return;
    }
    running.current = new AbortController();
    const { signal } = running.current;
    setShown({ name: file.name, reading: null });
    try {
      await ensureAccount(client, language);
      const body = new FormData();
      body.set("file", file);
      const reading = await api.post("/api/v1/assistant/read", { body, signal });
      if (!signal.aborted) setShown({ name: file.name, reading });
    } catch (error) {
      if (signal.aborted) return;
      setShown(null);
      setProblem((error as Error).message);
    }
  }

  return { shown, problem, read, clear };
}

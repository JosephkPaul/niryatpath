import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { api, type Schema } from "~/api/client";
import { useLanguage } from "~/i18n";
import { useAssistantTexts } from "~/i18n/assistant";
import { recordVoice, VoiceError } from "~/lib/voice";
import { ensureAccount } from "./use-chat";

/** From the tap on the microphone to the written words. */
export function useVoice(onHeard: (heard: Schema["Heard"]) => void) {
  const { language } = useLanguage();
  const texts = useAssistantTexts().voice;
  const client = useQueryClient();
  const [phase, setPhase] = useState<"idle" | "starting" | "listening" | "writing">("idle");
  const [problem, setProblem] = useState("");
  const controls = useRef<Record<"finish" | "cancel", AbortController> | null>(null);
  /** The level changes 20 times per second, so it goes straight to the element and not through React. */
  const meter = useRef<HTMLSpanElement>(null);

  useEffect(() => () => controls.current?.cancel.abort(), []);

  async function start() {
    const own = { finish: new AbortController(), cancel: new AbortController() };
    controls.current = own;
    setProblem("");
    setPhase("starting");
    try {
      const recording = await recordVoice({
        finish: own.finish.signal,
        cancel: own.cancel.signal,
        onLevel: (level) => {
          setPhase("listening");
          meter.current?.style.setProperty("--level", String(Math.min(1, level * 6)));
        },
      });
      if (!recording) return;
      setPhase("writing");
      await ensureAccount(client, language);
      const heard = await api.post("/api/v1/assistant/listen", {
        query: { language },
        body: recording,
        signal: own.cancel.signal,
      });
      if (own.cancel.signal.aborted) return;
      if (heard.text.trim().length < 2) throw new VoiceError("silent");
      onHeard(heard);
    } catch (error) {
      if (own.cancel.signal.aborted) return;
      setProblem(error instanceof VoiceError ? texts[error.problem] : (error as Error).message);
    } finally {
      if (controls.current === own) setPhase("idle");
    }
  }

  return {
    phase,
    problem,
    meter,
    start,
    finish: () => controls.current?.finish.abort(),
    cancel: () => {
      controls.current?.cancel.abort();
      controls.current = null;
      setPhase("idle");
    },
  };
}

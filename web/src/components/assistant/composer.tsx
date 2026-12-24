import type { ChangeEvent, FormEvent, KeyboardEvent, RefObject } from "react";
import type { Schema } from "~/api/client";
import { Icon } from "~/components/icons";
import { useAssistantTexts } from "~/i18n/assistant";
import { canRecord } from "~/lib/voice";
import { acceptedTypes } from "./use-document";
import { useVoice } from "./use-voice";

interface ComposerProps {
  words: string;
  onWords: (words: string) => void;
  onSend: () => void;
  onStop: () => void;
  onHeard: (heard: Schema["Heard"]) => void;
  onFile: (file: File) => void;
  placeholder: string;
  isBusy: boolean;
  /** Without them the page shows only what always works: the text field. */
  abilities: Schema["Abilities"] | undefined;
  input: RefObject<HTMLTextAreaElement | null>;
}

export function Composer(props: ComposerProps) {
  const { words, onWords, onSend, onStop, onHeard, onFile, placeholder, isBusy, abilities, input } = props;
  const texts = useAssistantTexts();
  const voice = useVoice(onHeard);

  function onKeyDown(event: KeyboardEvent) {
    // While a Hindi word is being composed, Enter belongs to the keyboard and not to us.
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      onSend();
    }
  }

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    onSend();
  }

  return (
    <>
      {voice.problem && (
        <p className="note" role="alert">
          {voice.problem}
        </p>
      )}
      {/* The form stays in the page while somebody speaks, so that typed words and the file picker survive. */}
      <form className="composer" onSubmit={onSubmit} hidden={voice.phase !== "idle"}>
        <textarea
          ref={input}
          aria-label={placeholder}
          placeholder={placeholder}
          rows={1}
          maxLength={2000}
          value={words}
          onChange={(event) => onWords(event.target.value)}
          onKeyDown={onKeyDown}
        />
        <div className="composer-tools">
          <FileButtons abilities={abilities} isDisabled={isBusy} onFile={onFile} />
          {abilities?.voice && canRecord() && (
            <button
              type="button"
              disabled={isBusy}
              title={texts.voice.start}
              onClick={() => void voice.start()}
            >
              <Icon name="mic" />
              <span className="visually-hidden">{texts.voice.start}</span>
            </button>
          )}
          {isBusy ? (
            <button type="button" className="primary" title={texts.stop} onClick={onStop}>
              <Icon name="stop" />
              <span className="visually-hidden">{texts.stop}</span>
            </button>
          ) : (
            <button type="submit" className="primary" title={texts.send} disabled={words.trim().length < 2}>
              <Icon name="send" />
              <span className="visually-hidden">{texts.send}</span>
            </button>
          )}
        </div>
      </form>
      {voice.phase !== "idle" && <Recorder voice={voice} />}
    </>
  );
}

function Recorder({ voice }: { voice: ReturnType<typeof useVoice> }) {
  const texts = useAssistantTexts().voice;
  const { phase, meter, finish, cancel } = voice;
  return (
    <div className="composer recorder">
      <span className={`meter ${phase}`} ref={meter} aria-hidden="true">
        <Icon name="mic" />
      </span>
      <p role="status">{phase === "idle" ? "" : texts[phase]}</p>
      <div className="buttons">
        <button type="button" onClick={cancel}>
          {texts.cancel}
        </button>
        {phase === "listening" && (
          // The microphone button that was just pressed is gone, so the keyboard goes on here.
          // biome-ignore lint/a11y/noAutofocus: see above
          <button type="button" className="primary" onClick={finish} autoFocus>
            {texts.done}
          </button>
        )}
      </div>
    </div>
  );
}

function FileButtons({
  abilities,
  isDisabled,
  onFile,
}: {
  abilities: Schema["Abilities"] | undefined;
  isDisabled: boolean;
  onFile: (file: File) => void;
}) {
  const texts = useAssistantTexts().file;
  const accept = acceptedTypes(abilities).join(",");
  if (!accept) return null;

  function onChange(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    event.target.value = ""; // the same file can be chosen again
    if (file) onFile(file);
  }

  return (
    <>
      <label className="tool" title={texts.add}>
        <Icon name="clip" />
        <span className="visually-hidden">{texts.add}</span>
        <input type="file" accept={accept} disabled={isDisabled} onChange={onChange} />
      </label>
      {/* The file picker of some phones does not offer the camera, so there it has its own button. */}
      {abilities?.photos && (
        <label className="tool camera" title={texts.camera}>
          <Icon name="camera" />
          <span className="visually-hidden">{texts.camera}</span>
          <input
            type="file"
            accept="image/*"
            capture="environment"
            disabled={isDisabled}
            onChange={onChange}
          />
        </label>
      )}
    </>
  );
}

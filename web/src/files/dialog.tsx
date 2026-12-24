import { type ReactNode, useEffect, useId, useRef } from "react";
import { texts } from "./texts";

/** A question before something is deleted. The browser keeps the keyboard inside and closes it with Escape. */
export function Confirm({
  title,
  text,
  button,
  onConfirm,
  onClose,
}: {
  title: string;
  text: ReactNode;
  button: string;
  onConfirm: () => void;
  onClose: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const id = useId();
  useEffect(() => dialog.current?.showModal(), []);
  return (
    <dialog ref={dialog} className="confirm" aria-labelledby={id} onClose={onClose}>
      <h2 id={id}>{title}</h2>
      <p>{text}</p>
      <div className="buttons">
        <button
          type="button"
          className="danger"
          onClick={() => {
            onConfirm();
            dialog.current?.close();
          }}
        >
          {button}
        </button>
        <button type="button" onClick={() => dialog.current?.close()}>
          {texts.cancel}
        </button>
      </div>
    </dialog>
  );
}

/** The documents of the person: add, choose, open and delete. */

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { type ChangeEvent, useState } from "react";
import { ErrorNote } from "~/components/common";
import { Icon } from "~/components/icons";
import { fileQueries, files } from "./api";
import type { FileList as Files, OwnFile } from "./contract";
import { Confirm } from "./dialog";
import { texts } from "./texts";
import { dismiss, forgetLocal, type Upload, useUploads } from "./uploads";
import type { Shown } from "./viewer";

export function AddButton({ onFiles }: { onFiles: (list: File[]) => void }) {
  function onChange(event: ChangeEvent<HTMLInputElement>) {
    const list = [...(event.target.files ?? [])];
    event.target.value = ""; // the same file can be chosen again
    if (list.length > 0) onFiles(list);
  }
  return (
    <label className="add-files">
      <Icon name="plus" /> {texts.shelf.add}
      <input type="file" accept="application/pdf,.pdf" multiple onChange={onChange} />
    </label>
  );
}

interface ShelfProps {
  data: Files;
  /** Files that the next question leaves out. */
  skipped: ReadonlySet<string>;
  onSkip: (id: string, isSkipped: boolean) => void;
  official: boolean;
  onOfficial: (official: boolean) => void;
  onFiles: (list: File[]) => void;
  onShow: (shown: Shown) => void;
}

export function Shelf({ data, skipped, onSkip, official, onOfficial, onFiles, onShow }: ShelfProps) {
  const uploads = useUploads();
  const client = useQueryClient();
  const [leaving, setLeaving] = useState<OwnFile | null>(null);
  const remove = useMutation({
    mutationFn: (file: OwnFile) => files.remove(file.id),
    onSettled: () => client.invalidateQueries({ queryKey: fileQueries.files().queryKey }),
    onSuccess: (_, { id }) => forgetLocal(id),
  });
  const isBusy = uploads.some(({ phase }) => phase !== "failed");
  // A file in work has its own line with its progress.
  const inWork = new Set(uploads.filter(({ phase }) => phase !== "failed").map(({ name }) => name));
  const list = data.files.filter((file) => file.status === "ready" || !inWork.has(file.name));
  return (
    <section className="shelf" aria-labelledby="shelf-title">
      <header>
        <h2 id="shelf-title">{texts.shelf.title}</h2>
        <AddButton onFiles={onFiles} />
      </header>
      {remove.error && <ErrorNote error={remove.error} />}
      <ul>
        {uploads.map((upload) => (
          <UploadItem key={upload.key} upload={upload} />
        ))}
        {list.map((file) => (
          <FileItem
            key={file.id}
            file={file}
            isUsed={!skipped.has(file.id)}
            canOpen={data.allowance.can_open}
            onUse={(isUsed) => onSkip(file.id, !isUsed)}
            onShow={onShow}
            onRemove={() => setLeaving(file)}
          />
        ))}
      </ul>
      {isBusy && <p className="note">{texts.upload.stay}</p>}
      {list.length === 0 && uploads.length === 0 && <p className="muted">{texts.shelf.empty}</p>}
      <label className="checkbox official">
        <input type="checkbox" checked={official} onChange={(event) => onOfficial(event.target.checked)} />
        <span>{texts.shelf.official}</span>
      </label>
      <small>
        {data.files.length > 0 && (
          <>
            {texts.shelf.space(data.allowance.bytes_used, data.allowance.bytes)}
            <br />
          </>
        )}
        {texts.shelf.hint} {texts.shelf.private}
      </small>
      {leaving && (
        <Confirm
          title={texts.shelf.removeTitle}
          text={texts.shelf.removeText(leaving.name)}
          button={texts.shelf.removeButton}
          onConfirm={() => remove.mutate(leaving)}
          onClose={() => setLeaving(null)}
        />
      )}
    </section>
  );
}

function FileItem({
  file,
  isUsed,
  canOpen,
  onUse,
  onShow,
  onRemove,
}: {
  file: OwnFile;
  isUsed: boolean;
  canOpen: boolean;
  onUse: (isUsed: boolean) => void;
  onShow: (shown: Shown) => void;
  onRemove: () => void;
}) {
  const isReady = file.status === "ready";
  return (
    <li>
      <input
        type="checkbox"
        aria-label={texts.shelf.use(file.name)}
        checked={isReady && isUsed}
        disabled={!isReady}
        onChange={(event) => onUse(event.target.checked)}
      />
      <div>
        {isReady && canOpen ? (
          <button
            type="button"
            className="link"
            aria-label={texts.shelf.open(file.name)}
            onClick={() => onShow({ fileId: file.id, name: file.name, page: 1, boxes: [] })}
          >
            {file.name}
          </button>
        ) : (
          <span className="file-name">{file.name}</span>
        )}
        <small>
          {isReady ? texts.shelf.pages(file.pages) : texts.shelf.unfinished}
          {file.scanned_pages > 0 && ` · ${texts.shelf.scanned(file.scanned_pages)}`}
        </small>
      </div>
      <button type="button" className="quiet" title={texts.shelf.removeButton} onClick={onRemove}>
        <Icon name="close" />
        <span className="visually-hidden">{texts.shelf.remove(file.name)}</span>
      </button>
    </li>
  );
}

function UploadItem({ upload }: { upload: Upload }) {
  const { key, name, phase, progress, page, pages, isScan, problem } = upload;
  const isFailed = phase === "failed";
  const state = {
    waiting: texts.upload.waiting,
    reading: page === 0 ? texts.upload.opening : texts.upload.reading(page, pages),
    saving: texts.upload.saving(Math.floor(progress * 100)),
    failed: problem,
  }[phase];
  return (
    <li className={isFailed ? "failed" : "in-work"}>
      <span aria-hidden="true">{isFailed ? "!" : ""}</span>
      <div>
        <span className="file-name">{name}</span>
        <small role={isFailed ? "alert" : undefined}>
          {state}
          {isScan && phase === "reading" && ` · ${texts.upload.scan}`}
        </small>
        {(phase === "reading" || phase === "saving") && (
          <progress value={progress} aria-label={`${name}: ${state}`} />
        )}
      </div>
      <button type="button" className="quiet" onClick={() => dismiss(key)}>
        <Icon name="close" />
        <span className="visually-hidden">
          {isFailed ? texts.upload.dismiss(name) : texts.upload.stop(name)}
        </span>
      </button>
    </li>
  );
}

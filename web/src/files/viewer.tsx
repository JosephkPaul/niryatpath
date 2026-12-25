/** Shows a page of a stored PDF and marks the passage that an answer comes from. */

import { useQuery } from "@tanstack/react-query";
import type { PDFDocumentProxy } from "pdfjs-dist";
import { useEffect, useRef, useState } from "react";
import { ErrorNote } from "~/components/common";
import { Icon } from "~/components/icons";
import { files } from "./api";
import type { Box } from "./contract";
import { closePdf, draw, openPdf } from "./read";
import { texts } from "./texts";
import { localFiles } from "./uploads";

export interface Shown {
  fileId: string;
  name: string;
  page: number;
  boxes: Box[];
}

const ZOOMS = [1, 1.4, 1.9, 2.6] as const;
/** The largest picture that every phone can draw. */
const PIXELS = 4096;

/** The PDF of this visit if there is one, else the stored one. */
async function load(id: string, onLost: (problem: Error) => void): Promise<PDFDocumentProxy> {
  const local = localFiles.get(id);
  const own = local && (await openPdf(local).catch(() => null)); // the file may have been moved since
  if (own) return own;
  const { file, url } = await files.open(id);
  let first = url;
  const address = async () => {
    const next = first || (await files.open(id)).url;
    first = "";
    return next;
  };
  let lose = onLost;
  const lost = new Promise<never>((_, reject) => {
    lose = (problem) => {
      reject(problem);
      onLost(problem);
    };
  });
  return Promise.race([openPdf({ bytes: file.bytes, address, onLost: (problem) => lose(problem) }), lost]);
}

interface Opened {
  id: string;
  pdf: Promise<PDFDocumentProxy>;
  onLost: (problem: Error) => void;
}
/** The last PDF stays open: most answers have several sources in it, and every opening uses up traffic. */
let opened: Opened | null = null;

export function closeOpened(): void {
  void opened?.pdf.then(closePdf, () => null);
  opened = null;
}

function openOnce(id: string, onLost: (problem: Error) => void): Promise<PDFDocumentProxy> {
  if (opened?.id === id) {
    opened.onLost = onLost;
    return opened.pdf;
  }
  closeOpened();
  const forget = () => {
    if (opened === next) opened = null;
  };
  const pdf = load(id, (problem) => {
    forget();
    next.onLost(problem);
  });
  const next: Opened = { id, pdf, onLost };
  pdf.catch(forget);
  opened = next;
  return pdf;
}

export function Viewer({ shown, onClose }: { shown: Shown; onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const area = useRef<HTMLDivElement>(null);
  const [page, setPage] = useState(shown.page);
  const [zoom, setZoom] = useState(0);
  const [lost, setLost] = useState<Error | null>(null);
  const pdf = useQuery({
    queryKey: ["pdf", shown.fileId],
    queryFn: () => openOnce(shown.fileId, setLost),
    retry: false,
    staleTime: Number.POSITIVE_INFINITY,
    gcTime: 0,
    structuralSharing: false,
  });
  useEffect(() => dialog.current?.showModal(), []);
  // biome-ignore lint/correctness/useExhaustiveDependencies: a new page starts at its top, and the mark moves it later
  useEffect(() => {
    area.current?.scrollTo(0, 0);
  }, [page]);
  const again = () => {
    closeOpened();
    setLost(null);
    void pdf.refetch();
  };

  const problem = lost ?? pdf.error;
  const last = pdf.data?.numPages ?? 0;
  const isSourcePage = page === shown.page && shown.boxes.length > 0;
  return (
    <dialog
      ref={dialog}
      className="viewer"
      aria-label={shown.name}
      onClose={onClose}
      onKeyDown={(event) => {
        if (event.key === "PageDown") setPage(Math.min(last, page + 1));
        if (event.key === "PageUp") setPage(Math.max(1, page - 1));
      }}
    >
      <header>
        <h2>{shown.name}</h2>
        <button type="button" className="quiet" onClick={() => dialog.current?.close()}>
          <Icon name="close" /> {texts.close}
        </button>
      </header>
      <div className="viewer-tools">
        <button type="button" disabled={page <= 1} onClick={() => setPage(page - 1)}>
          <span aria-hidden="true">‹</span>
          <span className="visually-hidden">{texts.viewer.previous}</span>
        </button>
        <span role="status">{last > 0 ? texts.viewer.page(page, last) : texts.loading}</span>
        <button type="button" disabled={page >= last} onClick={() => setPage(page + 1)}>
          <span aria-hidden="true">›</span>
          <span className="visually-hidden">{texts.viewer.next}</span>
        </button>
        <button type="button" disabled={zoom === 0} onClick={() => setZoom(zoom - 1)}>
          <span aria-hidden="true">−</span>
          <span className="visually-hidden">{texts.viewer.smaller}</span>
        </button>
        <button type="button" disabled={zoom === ZOOMS.length - 1} onClick={() => setZoom(zoom + 1)}>
          <span aria-hidden="true">+</span>
          <span className="visually-hidden">{texts.viewer.larger}</span>
        </button>
      </div>
      {isSourcePage && <p className="viewer-hint">{texts.viewer.marked}</p>}
      {/* The keyboard scrolls here. */}
      {/* biome-ignore lint/a11y/noNoninteractiveTabindex: an area that scrolls must be reachable */}
      <div className="viewer-page" tabIndex={0} ref={area}>
        {problem && <ErrorNote error={problem} onRetry={again} />}
        {pdf.data && (
          <Sheet
            pdf={pdf.data}
            number={page}
            zoom={ZOOMS[zoom] ?? 1}
            boxes={isSourcePage ? shown.boxes : []}
          />
        )}
      </div>
    </dialog>
  );
}

function Sheet({
  pdf,
  number,
  zoom,
  boxes,
}: {
  pdf: PDFDocumentProxy;
  number: number;
  zoom: number;
  boxes: Box[];
}) {
  const sheet = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const mark = useRef<HTMLDivElement>(null);
  const [error, setError] = useState<Error | null>(null);
  const [space, setSpace] = useState(0);
  useEffect(() => {
    if (!sheet.current) return;
    const watcher = new ResizeObserver(([entry]) => setSpace(Math.round(entry?.contentRect.width ?? 0)));
    watcher.observe(sheet.current);
    return () => watcher.disconnect();
  }, []);

  // biome-ignore lint/correctness/useExhaustiveDependencies: another zoom changes the width of the sheet
  useEffect(() => {
    let task: ReturnType<typeof draw> | null = null;
    let isGone = false;
    async function show() {
      const page = await pdf.getPage(number);
      if (isGone || !canvas.current || !sheet.current) return;
      const { width } = page.getViewport({ scale: 1 });
      const wanted = sheet.current.clientWidth * Math.min(devicePixelRatio, 2);
      task = draw(page, canvas.current, wanted / width, PIXELS);
      await task.promise;
      mark.current?.scrollIntoView({ block: "center" });
    }
    setError(null);
    show().catch((problem) => {
      if (!isGone) setError(problem);
    });
    return () => {
      isGone = true;
      task?.cancel();
    };
  }, [pdf, number, zoom, space]);

  return (
    <div className="sheet" ref={sheet} style={{ inlineSize: `${zoom * 100}%` }}>
      <canvas ref={canvas} aria-label={texts.viewer.page(number, pdf.numPages)} role="img" />
      {error && <ErrorNote error={error} />}
      {boxes.map(([left, top, width, height], index) => (
        <div
          key={`${left} ${top}`}
          ref={index === 0 ? mark : undefined}
          className="marking"
          style={{
            insetInlineStart: `${left * 100}%`,
            insetBlockStart: `${top * 100}%`,
            inlineSize: `${width * 100}%`,
            blockSize: `${height * 100}%`,
          }}
        />
      ))}
    </div>
  );
}

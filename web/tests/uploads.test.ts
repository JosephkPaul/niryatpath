import { renderHook, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { UnreadablePdf } from "~/files/read";
import { addFiles, forgetUploads, useUploads } from "~/files/uploads";

const read = vi.hoisted(() => ({ openPdf: vi.fn() }));
vi.mock("~/files/read", async (original) => ({
  ...(await original<typeof import("~/files/read")>()),
  openPdf: read.openPdf,
}));

const law = () => new File(["%PDF-"], "Law.pdf");
const add = (...files: File[]) =>
  addFiles(
    files,
    () => [],
    () => {},
  );

beforeEach(forgetUploads);

it("tries a file again that failed before", async () => {
  const { result } = renderHook(useUploads);
  read.openPdf.mockRejectedValue(new UnreadablePdf("Not readable."));
  add(law());
  await waitFor(() => expect(result.current).toMatchObject([{ phase: "failed", problem: "Not readable." }]));
  add(law());
  await waitFor(() => expect(result.current.map(({ phase }) => phase)).toEqual(["failed", "failed"]));
});

// This one stays in work, so it is the last test.
it("takes a file only once while it is in work", async () => {
  const { result } = renderHook(useUploads);
  read.openPdf.mockReturnValue(new Promise(() => {}));
  add(law(), law());
  add(law());
  await waitFor(() => expect(result.current).toMatchObject([{ phase: "reading" }]));
});

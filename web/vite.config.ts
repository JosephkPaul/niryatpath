import { createReadStream } from "node:fs";
import { readdir, readFile } from "node:fs/promises";
import { basename, join } from "node:path";
import { fileURLToPath } from "node:url";
import react from "@vitejs/plugin-react";
import type { Plugin } from "vite";
import { defineConfig } from "vitest/config";

const at = (path: string) => fileURLToPath(new URL(path, import.meta.url));

/** The parts that read PDFs and scans, from their packages to /pdf/. A PDF is read in the browser of its owner. */
const PDF_PARTS: Record<string, string> = {
  "pdfjs-dist/legacy/build/pdf.worker.min.mjs": "",
  "pdfjs-dist/cmaps": "cmaps/",
  "pdfjs-dist/standard_fonts": "standard_fonts/",
  "pdfjs-dist/iccs": "iccs/",
  "pdfjs-dist/wasm/openjpeg.wasm": "wasm/",
  "pdfjs-dist/wasm/openjpeg_nowasm_fallback.js": "wasm/",
  "pdfjs-dist/wasm/jbig2.wasm": "wasm/",
  "pdfjs-dist/wasm/jbig2_nowasm_fallback.js": "wasm/",
  "pdfjs-dist/wasm/qcms_bg.wasm": "wasm/",
  "tesseract.js/dist/worker.min.js": "ocr/",
  "tesseract.js-core/tesseract-core-lstm.wasm.js": "ocr/",
  "tesseract.js-core/tesseract-core-simd-lstm.wasm.js": "ocr/",
  "tesseract.js-core/tesseract-core-relaxedsimd-lstm.wasm.js": "ocr/",
  "@tesseract.js-data/eng/4.0.0_best_int/eng.traineddata.gz": "ocr/",
};

async function pdfParts(): Promise<Map<string, string>> {
  const parts = new Map<string, string>();
  for (const [source, target] of Object.entries(PDF_PARTS)) {
    const path = at(`node_modules/${source}`);
    const isFile = /\.\w+$/.test(source);
    const names = isFile ? [""] : (await readdir(path)).filter((name) => !name.startsWith("LICENSE"));
    for (const name of names)
      parts.set(`pdf/${target}${name || basename(path)}`, isFile ? path : join(path, name));
  }
  return parts;
}

/**
 * Cloudflare reads this file. The page may talk to nobody but us and the storage of the PDFs, so even a mistake in it
 * could not send a document to somebody else.
 */
function headers(storage: string): string {
  const policy = [
    "default-src 'none'",
    "script-src 'self' 'wasm-unsafe-eval'",
    "worker-src 'self'",
    `connect-src 'self' ${storage}`,
    "img-src 'self' data: blob:",
    "style-src 'self'",
    "font-src 'self' data:",
    "frame-ancestors 'none'",
    "base-uri 'none'",
    "form-action 'self'",
  ].join("; ");
  return `/*
  Content-Security-Policy: ${policy}
  X-Content-Type-Options: nosniff
  Referrer-Policy: no-referrer
  Permissions-Policy: camera=(), microphone=(), geolocation=()
  Strict-Transport-Security: max-age=31536000
/assets/*
  Cache-Control: public, max-age=31536000, immutable
/pdf/*
  Cache-Control: public, max-age=604800
`;
}

function live(): Plugin {
  return {
    name: "niryatpath-live",
    async configureServer(server) {
      const parts = await pdfParts();
      server.middlewares.use((request, response, next) => {
        const path = parts.get((request.url ?? "").slice(1).split("?")[0] ?? "");
        if (!path) return next();
        if (/\.m?js$/.test(path)) response.setHeader("content-type", "text/javascript");
        createReadStream(path).pipe(response);
      });
    },
    async generateBundle() {
      for (const [fileName, path] of await pdfParts()) {
        this.emitFile({ type: "asset", fileName, source: await readFile(path) });
      }
      // The address of the storage is known after its account exists, see docs/live.md.
      const storage = process.env.STORAGE_ORIGIN ?? "http://127.0.0.1:8799";
      this.emitFile({ type: "asset", fileName: "_headers", source: headers(storage) });
    },
  };
}

/** "--mode live" builds the version for Cloudflare: the same pages, but it starts with the documents of the user. */
export default defineConfig(({ mode }) => ({
  plugins: [react(), ...(mode === "live" ? [live()] : [])],
  resolve: {
    alias: [
      ...(mode === "live" ? [{ find: /^~\/app$/, replacement: at("src/live/app.tsx") }] : []),
      { find: "~", replacement: at("src") },
    ],
  },
  build: mode === "live" ? { outDir: "dist-live" } : {},
  server: {
    port: 5173,
    proxy: { "/api": process.env.NIRYAT_API ?? "http://127.0.0.1:8000" },
  },
  test: {
    environment: "jsdom",
    include: ["tests/**/*.test.{ts,tsx}"],
    setupFiles: ["tests/setup.ts"],
  },
}));

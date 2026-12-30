/**
 * Cloudflare reads "at least so many bytes" with a function of its own, and Node with an option of `read`. A script that uses
 * src/models.ts in Node imports this file first.
 */
ReadableStreamBYOBReader.prototype.readAtLeast ??= function (this: ReadableStreamBYOBReader, min, view) {
  // @ts-expect-error: the types of Cloudflare do not know the option
  return this.read(view, { min });
};

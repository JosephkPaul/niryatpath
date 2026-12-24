/** Records one message with the microphone and turns it into the only format that the API reads: 16 kHz mono WAV. */

const RATE = 16_000;
const MAX_SECONDS = 60;
const SILENCE_MS = 2_000;
const TICK_MS = 50;

export type VoiceProblem = "blocked" | "missing" | "silent" | "failed";

export class VoiceError extends Error {
  readonly problem: VoiceProblem;

  constructor(problem: VoiceProblem) {
    super(problem);
    this.name = "VoiceError";
    this.problem = problem;
  }
}

/** Browsers offer the microphone only on https and on localhost. */
export function canRecord(): boolean {
  return Boolean(globalThis.navigator?.mediaDevices?.getUserMedia) && "MediaRecorder" in globalThis;
}

/** 16-bit mono WAV: a header of 44 bytes and then the samples, all with the low byte first. */
export function encodeWav(samples: Float32Array, rate = RATE): ArrayBuffer {
  const buffer = new ArrayBuffer(44 + samples.length * 2);
  const view = new DataView(buffer);
  const word = (offset: number, text: string) => {
    for (let i = 0; i < text.length; i++) view.setUint8(offset + i, text.charCodeAt(i));
  };
  word(0, "RIFF");
  view.setUint32(4, 36 + samples.length * 2, true);
  word(8, "WAVEfmt ");
  view.setUint32(16, 16, true); // length of this part of the header
  view.setUint16(20, 1, true); // not compressed
  view.setUint16(22, 1, true); // one channel
  view.setUint32(24, rate, true);
  view.setUint32(28, rate * 2, true); // bytes per second
  view.setUint16(32, 2, true); // bytes per sample
  view.setUint16(34, 16, true); // bits per sample
  word(36, "data");
  view.setUint32(40, samples.length * 2, true);
  samples.forEach((sample, index) => {
    const limited = Math.max(-1, Math.min(1, sample));
    view.setInt16(44 + index * 2, Math.round(limited * (limited < 0 ? 0x8000 : 0x7fff)), true);
  });
  return buffer;
}

/** Loudness between 0 and 1. */
export function loudness(samples: Float32Array): number {
  let sum = 0;
  for (const sample of samples) sum += sample * sample;
  return Math.sqrt(sum / Math.max(samples.length, 1));
}

/**
 * Decides when somebody has finished. A voice is what is clearly louder than the quietest moment so far, so this
 * works in a quiet office and next to a running machine.
 */
export class SilenceWatch {
  private quietest = 1;
  private lastVoice: number | null = null;

  get hasVoice(): boolean {
    return this.lastVoice !== null;
  }

  /** Takes the loudness at a time in milliseconds. True means: the user said something and is silent now. */
  isOver(level: number, now: number): boolean {
    this.quietest = Math.min(this.quietest, level);
    if (level > Math.max(0.012, this.quietest * 3)) this.lastVoice = now;
    return this.lastVoice !== null && now - this.lastVoice >= SILENCE_MS;
  }
}

/** The browser resamples and mixes the channels, with a proper filter. */
async function toWav(context: AudioContext, recording: Blob): Promise<Blob> {
  const audio = await context.decodeAudioData(await recording.arrayBuffer());
  const length = Math.ceil(Math.min(audio.duration, MAX_SECONDS) * RATE);
  const offline = new OfflineAudioContext(1, length, RATE);
  const source = offline.createBufferSource();
  source.buffer = audio;
  source.connect(offline.destination);
  source.start();
  const rendered = await offline.startRendering();
  return new Blob([encodeWav(rendered.getChannelData(0))], { type: "audio/wav" });
}

async function openMicrophone(): Promise<MediaStream> {
  try {
    return await navigator.mediaDevices.getUserMedia({
      audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true },
    });
  } catch (error) {
    const name = (error as DOMException).name;
    if (name === "NotAllowedError" || name === "SecurityError") throw new VoiceError("blocked");
    throw new VoiceError(name === "NotFoundError" ? "missing" : "failed");
  }
}

/**
 * Records until the user is silent, `finish` is aborted (the user pressed "Done"), or the time is over.
 * `cancel` throws the recording away and gives null. `onLevel` gets the loudness about 20 times per second,
 * the first time when the microphone is open.
 */
export async function recordVoice(options: {
  onLevel: (level: number) => void;
  finish: AbortSignal;
  cancel: AbortSignal;
}): Promise<Blob | null> {
  // Created before the question for permission, because browsers only allow sound right after a tap.
  const context = new AudioContext();
  let stream: MediaStream | null = null;
  try {
    stream = await openMicrophone();
    if (options.cancel.aborted) return null;
    await context.resume();
    const recording = await captureSpeech(context, stream, options);
    return recording && (await toWav(context, recording));
  } catch (error) {
    throw error instanceof VoiceError ? error : new VoiceError("failed");
  } finally {
    for (const track of stream?.getTracks() ?? []) track.stop();
    void context.close();
  }
}

function captureSpeech(
  context: AudioContext,
  stream: MediaStream,
  { onLevel, finish, cancel }: Parameters<typeof recordVoice>[0],
): Promise<Blob | null> {
  const analyser = context.createAnalyser();
  context.createMediaStreamSource(stream).connect(analyser);
  const samples = new Float32Array(analyser.fftSize);
  const recorder = new MediaRecorder(stream);
  const parts: Blob[] = [];
  const watch = new SilenceWatch();
  const started = performance.now();

  return new Promise((resolve, reject) => {
    const stop = () => {
      if (recorder.state !== "inactive") recorder.stop();
    };
    const timer = setInterval(() => {
      analyser.getFloatTimeDomainData(samples);
      const level = loudness(samples);
      const now = performance.now();
      onLevel(level);
      if (watch.isOver(level, now) || now - started >= MAX_SECONDS * 1_000) stop();
    }, TICK_MS);
    recorder.ondataavailable = ({ data }) => parts.push(data);
    recorder.onerror = () => {
      clearInterval(timer);
      reject(new VoiceError("failed"));
    };
    recorder.onstop = () => {
      clearInterval(timer);
      if (cancel.aborted) resolve(null);
      // Somebody who pressed "Done" has said something, even if it was too quiet for us.
      else if (!watch.hasVoice && !finish.aborted) reject(new VoiceError("silent"));
      else resolve(new Blob(parts, { type: recorder.mimeType }));
    };
    finish.addEventListener("abort", stop);
    cancel.addEventListener("abort", stop);
    recorder.start();
    if (cancel.aborted || finish.aborted) stop();
  });
}

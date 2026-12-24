import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { encodeWav, loudness, recordVoice, SilenceWatch, VoiceError } from "~/lib/voice";

describe("WAV", () => {
  it("writes 16 kHz mono with 16 bits and cuts what is too loud", () => {
    const view = new DataView(encodeWav(new Float32Array([0, 1, -1, 2, 0.5])));
    const word = (offset: number) =>
      String.fromCharCode(...[0, 1, 2, 3].map((i) => view.getUint8(offset + i)));
    expect([word(0), word(8), word(12), word(36)]).toEqual(["RIFF", "WAVE", "fmt ", "data"]);
    expect(view.byteLength).toBe(44 + 10);
    expect(view.getUint32(4, true)).toBe(view.byteLength - 8);
    expect([view.getUint16(20, true), view.getUint16(22, true)]).toEqual([1, 1]);
    expect([view.getUint32(24, true), view.getUint32(28, true)]).toEqual([16_000, 32_000]);
    expect([view.getUint16(32, true), view.getUint16(34, true)]).toEqual([2, 16]);
    expect(view.getUint32(40, true)).toBe(10);
    const samples = [0, 1, 2, 3, 4].map((i) => view.getInt16(44 + i * 2, true));
    expect(samples).toEqual([0, 32767, -32768, 32767, 16384]);
  });
});

describe("silence", () => {
  it("measures loudness", () => {
    expect(loudness(new Float32Array([0.5, -0.5]))).toBeCloseTo(0.5);
    expect(loudness(new Float32Array())).toBe(0);
  });

  it("ends two seconds after the last word, but never before the first one", () => {
    const watch = new SilenceWatch();
    expect(watch.isOver(0.001, 0)).toBe(false);
    expect(watch.isOver(0.001, 9_000)).toBe(false);
    expect(watch.hasVoice).toBe(false);
    expect(watch.isOver(0.2, 10_000)).toBe(false);
    expect(watch.isOver(0.001, 11_900)).toBe(false);
    expect(watch.isOver(0.001, 12_000)).toBe(true);
  });

  it("does not take the noise of a machine for a voice", () => {
    const watch = new SilenceWatch();
    watch.isOver(0.05, 0);
    watch.isOver(0.3, 1_000);
    expect(watch.isOver(0.06, 3_000)).toBe(true);
  });
});

/** Stand-ins for the browser: a microphone with a level that the test sets. */
class FakeRecorder {
  state = "inactive";
  mimeType = "audio/webm";
  ondataavailable = (_: { data: Blob }) => {};
  onstop = () => {};
  onerror = () => {};
  start() {
    this.state = "recording";
  }
  stop() {
    this.state = "inactive";
    this.ondataavailable({ data: new Blob(["sound"]) });
    this.onstop();
  }
}

describe("recording", () => {
  let level = 0;
  let stopTrack = vi.fn();
  let decoded = 0;

  beforeEach(() => {
    vi.useFakeTimers();
    level = 0;
    decoded = 0;
    stopTrack = vi.fn();
    vi.stubGlobal("navigator", {
      ...navigator,
      mediaDevices: { getUserMedia: async () => ({ getTracks: () => [{ stop: stopTrack }] }) },
    });
    vi.stubGlobal("MediaRecorder", FakeRecorder);
    vi.stubGlobal(
      "AudioContext",
      class {
        resume = async () => {};
        close = async () => {};
        createAnalyser = () => ({
          fftSize: 8,
          getFloatTimeDomainData: (samples: Float32Array) => samples.fill(level),
        });
        createMediaStreamSource = () => ({ connect: () => {} });
        decodeAudioData = async () => {
          decoded += 1;
          return { duration: 90 };
        };
      },
    );
    vi.stubGlobal(
      "OfflineAudioContext",
      class {
        length: number;
        constructor(_channels: number, length: number) {
          this.length = length;
        }
        createBufferSource = () => ({ connect: () => {}, start: () => {} });
        startRendering = async () => ({ getChannelData: () => new Float32Array(this.length) });
      },
    );
  });
  afterEach(() => vi.useRealTimers());

  function record() {
    const [finish, cancel] = [new AbortController(), new AbortController()];
    const result = recordVoice({ onLevel: () => {}, finish: finish.signal, cancel: cancel.signal }).catch(
      (error) => error,
    );
    return { finish, cancel, result };
  }

  it("stops by itself after the words and sends at most 60 seconds", async () => {
    const { result } = record();
    await vi.advanceTimersByTimeAsync(500);
    level = 0.3;
    await vi.advanceTimersByTimeAsync(1_000);
    level = 0;
    await vi.advanceTimersByTimeAsync(2_200);
    const wav: Blob = await result;
    expect(wav.type).toBe("audio/wav");
    expect(wav.size).toBe(44 + 60 * 16_000 * 2);
    expect(stopTrack).toHaveBeenCalled();
  });

  it("says so when nobody spoke for a minute", async () => {
    const { result } = record();
    await vi.advanceTimersByTimeAsync(60_100);
    expect(await result).toMatchObject({ problem: "silent" });
  });

  it("throws the recording away when it is cancelled", async () => {
    const { result, cancel } = record();
    await vi.advanceTimersByTimeAsync(500);
    cancel.abort();
    expect(await result).toBeNull();
    expect(decoded).toBe(0);
    expect(stopTrack).toHaveBeenCalled();
  });

  it("explains a blocked microphone", async () => {
    vi.stubGlobal("navigator", {
      mediaDevices: {
        getUserMedia: () => Promise.reject(new DOMException("no", "NotAllowedError")),
      },
    });
    const error = await record().result;
    expect(error).toBeInstanceOf(VoiceError);
    expect(error).toMatchObject({ problem: "blocked" });
  });
});

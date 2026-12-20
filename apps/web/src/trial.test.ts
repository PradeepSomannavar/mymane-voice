import { expect, it } from "vitest";
import { cost, clock } from "./trial";
it("normalizes per-minute, per-thousand and per-million units", () => {
  expect(
    cost({ input: 2000, output: 1000, characters: 500, audio: 30 }, 60, {
      ROOM_MIN: 1,
      STT_MIN: 2,
      TTS_1K: 3,
      INPUT_1M: 100,
      OUTPUT_1M: 200,
    }),
  ).toBeCloseTo(3.9);
});
it("formats elapsed seconds", () => expect(clock(73)).toBe("01:13"));

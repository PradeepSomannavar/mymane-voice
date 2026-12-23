import {
  Room,
  RoomEvent,
  Track,
  ParticipantKind,
  type RemoteTrack,
} from "livekit-client";
import type { EventData } from "./trial";

export type ProbeStage =
  | "token"
  | "audio_context"
  | "signaling"
  | "ice"
  | "publish"
  | "subscribe"
  | "rtp"
  | "analysis";

export class LocalAudioError extends Error {
  constructor(
    readonly stage: ProbeStage,
    message: string,
  ) {
    super(message);
    this.name = "LocalAudioError";
  }
}

type InboundStats = {
  packets: number;
  samples: number;
  energy: number;
};

const PROBE_URL = "ws://127.0.0.1:7880";
const MIN_PEAK = 0.01;
const MIN_RMS = 0.01;
const MIN_SAMPLES = 1;

function probeLabel(index: number) {
  return index === 0 ? "peer A" : "peer B";
}

function summarizeRtp(stats: InboundStats[]) {
  return stats
    .map(
      (s, i) =>
        `${probeLabel(i)} ${s.packets} pkts/${s.samples} samples/energy ${s.energy.toFixed(4)}`,
    )
    .join(", ");
}

function summarizePeaks(
  peaks: number[],
  rmsValues: number[],
  ctxState: AudioContextState,
) {
  const details = peaks
    .map(
      (p, i) =>
        `${probeLabel(i)} peak ${p.toFixed(3)}/rms ${rmsValues[i].toFixed(3)}`,
    )
    .join(", ");
  return `${details} (audio ${ctxState})`;
}

async function readInboundAudio(track: RemoteTrack): Promise<InboundStats> {
  const result: InboundStats = { packets: 0, samples: 0, energy: 0 };
  const report = await track.getRTCStatsReport();
  report?.forEach((stat) => {
    if (stat.type === "inbound-rtp" && stat.kind === "audio") {
      result.packets = Math.max(
        result.packets,
        Number(stat.packetsReceived ?? 0),
      );
      result.samples = Math.max(
        result.samples,
        Number(stat.totalSamplesReceived ?? 0),
      );
      result.energy = Math.max(
        result.energy,
        Number(stat.totalAudioEnergy ?? 0),
      );
    }
  });
  return result;
}
export function createCall(
  receive: (e: EventData) => void,
  fail: (message: string) => void,
  state: (s: string) => void,
  level: (n: number) => void,
) {
  // Avoid raising room noise during pauses. Use the same processing on unmute.
  const mic = {
    echoCancellation: true,
    noiseSuppression: true,
    autoGainControl: false,
    channelCount: 1,
  };
  const room = new Room({ audioCaptureDefaults: mic });
  const audio = new Set<HTMLMediaElement>();
  let closed = false;
  const abort = new AbortController();
  const timer = window.setTimeout(
    () => fail("No agent response. Check the LiveKit worker and credentials."),
    35000,
  );
  room.on(RoomEvent.TrackSubscribed, (track, _, participant) => {
    if (
      track.kind === Track.Kind.Audio &&
      participant.kind === ParticipantKind.AGENT
    ) {
      const el = track.attach();
      audio.add(el);
      document.body.appendChild(el);
      void el.play().catch(() => {
        if (!closed) fail("Audio playback was blocked. Allow audio and retry.");
      });
    }
  });
  room.on(RoomEvent.DataReceived, (bytes, p, _, topic) => {
    if (closed || p?.kind !== ParticipantKind.AGENT || topic !== "trial")
      return;
    let e: EventData;
    try {
      e = JSON.parse(new TextDecoder().decode(bytes));
    } catch {
      return;
    }
    if (e.error) {
      fail("Voice provider error. Check agent configuration.");
      return;
    }
    // The greeting can arrive even if the early ready packet preceded subscription.
    if (e.ready || (e.role === "assistant" && e.text)) {
      clearTimeout(timer);
      state("Connected");
    }
    receive(e);
  });
  room.on(RoomEvent.Reconnecting, () => state("Reconnecting"));
  room.on(RoomEvent.Reconnected, () => state("Connected"));
  room.on(RoomEvent.ActiveSpeakersChanged, (s) =>
    level(Math.max(0, ...s.map((p) => p.audioLevel))),
  );
  room.on(RoomEvent.ParticipantDisconnected, (p) => {
    if (!closed && p.kind === ParticipantKind.AGENT)
      fail("The voice agent left the room.");
  });
  room.on(RoomEvent.Disconnected, () => {
    if (!closed) fail("Room disconnected. Check your connection.");
  });
  return {
    async start() {
      try {
        const stream = await navigator.mediaDevices.getUserMedia({
          audio: mic,
        });
        stream.getTracks().forEach((t) => t.stop());
        if (closed) return;
        const res = await fetch("/api/join", {
          method: "POST",
          headers: { "x-trial": "browser" },
          signal: abort.signal,
        });
        if (!res.ok) throw Error("join");
        const { url, token } = await res.json();
        if (closed) return;
        await room.connect(
          url,
          token,
          url.startsWith("ws://127.0.0.1:")
            ? { rtcConfig: { iceServers: [] } }
            : {},
        );
        if (closed) {
          await room.disconnect();
          return;
        }
        await room.localParticipant.setMicrophoneEnabled(true, mic);
        if (closed) await room.disconnect();
      } catch (e) {
        if (!closed)
          fail(
            e instanceof Error && e.name === "NotAllowedError"
              ? "Microphone blocked. Allow microphone access in your browser and retry."
              : "Could not start the call. Check your microphone, connection and provider settings.",
          );
      }
    },
    async mute(value: boolean) {
      await room.localParticipant.setMicrophoneEnabled(!value, mic);
    },
    close() {
      closed = true;
      abort.abort();
      clearTimeout(timer);
      audio.forEach((el) => {
        el.pause();
        el.srcObject = null;
        el.remove();
      });
      void room.disconnect();
    },
  };
}

// Two isolated peers use synthetic tones. No microphone capture or speaker output.
export async function testLocalAudio() {
  let payload: { url?: unknown; tokens?: unknown };
  try {
    const res = await fetch("/api/local-test", {
      method: "POST",
      headers: { "x-trial": "browser" },
    });
    if (!res.ok) {
      throw new LocalAudioError(
        "token",
        res.status === 404
          ? "Token issuance failed: local LiveKit mode is disabled on the API."
          : res.status === 403
            ? "Token issuance failed: browser origin or trial header was rejected."
            : `Token issuance failed (HTTP ${res.status}).`,
      );
    }
    payload = await res.json();
  } catch (err) {
    if (err instanceof LocalAudioError) throw err;
    throw new LocalAudioError(
      "token",
      "Token issuance failed: could not reach /api/local-test.",
    );
  }
  const { url, tokens } = payload;
  if (
    url !== PROBE_URL ||
    !Array.isArray(tokens) ||
    tokens.length !== 2 ||
    tokens.some((t) => typeof t !== "string" || !t)
  ) {
    throw new LocalAudioError(
      "token",
      "Token issuance failed: expected local server URL and two probe tokens.",
    );
  }

  const ctx = new AudioContext();
  const peers = [new Room(), new Room()];
  const tracks: MediaStreamTrack[] = [];
  const sources: OscillatorNode[] = [];
  const sinks = new Set<HTMLMediaElement>();
  const monitors: Array<AnalyserNode | undefined> = [undefined, undefined];
  const subscribed: Array<RemoteTrack | undefined> = [undefined, undefined];
  const signalConnected = [false, false];
  const rtpStats: InboundStats[] = [
    { packets: 0, samples: 0, energy: 0 },
    { packets: 0, samples: 0, energy: 0 },
  ];
  const peaks = [0, 0];
  const rmsValues = [0, 0];
  const rtpOk = new Set<number>();
  const waveOk = new Set<number>();

  try {
    try {
      await ctx.resume();
    } catch {
      throw new LocalAudioError(
        "audio_context",
        "Web Audio failed to start. Check browser audio permissions and retry.",
      );
    }
    if (ctx.state !== "running") {
      throw new LocalAudioError(
        "audio_context",
        `Web Audio stayed ${ctx.state}. Retry after interacting with the page.`,
      );
    }

    await Promise.all(
      peers.map(async (peer, i) => {
        peer.on(RoomEvent.SignalConnected, () => {
          signalConnected[i] = true;
        });
        peer.on(RoomEvent.TrackSubscribed, (track) => {
          if (track.kind !== Track.Kind.Audio) return;
          subscribed[i] = track;
          // Chromium does not decode remote WebRTC audio tracks for Web Audio
          // unless they are also attached to a media element. Keep it muted so
          // no sound plays through speakers.
          const sink = document.createElement("audio");
          sink.muted = true;
          sink.autoplay = true;
          sink.setAttribute("playsinline", "");
          sink.srcObject = new MediaStream([track.mediaStreamTrack]);
          sinks.add(sink);
          document.body.appendChild(sink);
          void sink.play().catch(() => {
            // Muted autoplay should succeed; if blocked, RTP/analysis checks report it.
          });
          const input = ctx.createMediaStreamSource(
            new MediaStream([track.mediaStreamTrack]),
          );
          const meter = ctx.createAnalyser();
          meter.fftSize = 2048;
          input.connect(meter);
          monitors[i] = meter;
        });
        try {
          await peer.connect(PROBE_URL, tokens[i], {
            rtcConfig: { iceServers: [] },
            maxRetries: 0,
            websocketTimeout: 8000,
            peerConnectionTimeout: 8000,
          });
        } catch {
          if (!signalConnected[i]) {
            throw new LocalAudioError(
              "signaling",
              `Signaling failed for ${probeLabel(i)}. Check local LiveKit on port 7880.`,
            );
          }
          throw new LocalAudioError(
            "ice",
            `ICE connectivity failed for ${probeLabel(i)}. Check loopback UDP port 7882.`,
          );
        }
      }),
    );

    await Promise.all(
      peers.map(async (peer, i) => {
        try {
          const tone = ctx.createOscillator();
          sources.push(tone);
          tone.frequency.value = 440 + i * 220;
          const dest = ctx.createMediaStreamDestination();
          tone.connect(dest);
          tone.start();
          const track = dest.stream.getAudioTracks()[0];
          tracks.push(track);
          await peer.localParticipant.publishTrack(track, {
            source: Track.Source.Microphone,
            dtx: false,
          });
        } catch {
          throw new LocalAudioError(
            "publish",
            `Publishing synthetic tone failed for ${probeLabel(i)}.`,
          );
        }
      }),
    );

    const samples = new Float32Array(2048);
    for (let step = 0; step < 80; step++) {
      await new Promise((resolve) => setTimeout(resolve, 100));
      monitors.forEach((meter, i) => {
        if (!meter) return;
        meter.getFloatTimeDomainData(samples);
        let peak = 0;
        let min = 0;
        let max = 0;
        let sumSq = 0;
        for (const x of samples) {
          const mag = Math.abs(x);
          if (mag > peak) peak = mag;
          if (x < min) min = x;
          if (x > max) max = x;
          sumSq += x * x;
        }
        const rms = Math.sqrt(sumSq / samples.length);
        if (peak > peaks[i]) peaks[i] = peak;
        if (rms > rmsValues[i]) rmsValues[i] = rms;
        if (
          peak > MIN_PEAK &&
          rms > MIN_RMS &&
          min < -MIN_PEAK &&
          max > MIN_PEAK
        )
          waveOk.add(i);
      });
      if (step % 2 === 0 || waveOk.size === 2) {
        await Promise.all(
          subscribed.map(async (track, i) => {
            if (!track) return;
            try {
              const next = await readInboundAudio(track);
              rtpStats[i] = next;
              if (next.packets > 0 && next.samples >= MIN_SAMPLES) {
                rtpOk.add(i);
              }
            } catch {
              // Keep polling until the deadline; final stage error reports missing RTP stats.
            }
          }),
        );
      }
      if (rtpOk.size === 2 && waveOk.size === 2) return;
    }

    const subscribedCount = subscribed.filter(Boolean).length;
    if (subscribedCount < 2) {
      throw new LocalAudioError(
        "subscribe",
        `Remote track subscription timed out (${subscribedCount}/2 peers subscribed).`,
      );
    }
    if (rtpOk.size < 2) {
      throw new LocalAudioError(
        "rtp",
        `Incoming RTP decoded samples missing (${summarizeRtp(rtpStats)}).`,
      );
    }
    throw new LocalAudioError(
      "analysis",
      `Web Audio analysis saw silence despite decoded RTP (${summarizePeaks(peaks, rmsValues, ctx.state)}).`,
    );
  } finally {
    sources.forEach((t) => {
      try {
        t.stop();
      } catch {
        // Ignore already-stopped oscillators.
      }
    });
    tracks.forEach((t) => t.stop());
    sinks.forEach((el) => {
      el.pause();
      el.srcObject = null;
      el.remove();
    });
    await Promise.allSettled(peers.map((peer) => peer.disconnect()));
    await ctx.close().catch(() => {});
  }
}

import { Room, RoomEvent, Track, ParticipantKind } from "livekit-client";
import type { EventData } from "./trial";
export function createCall(
  receive: (e: EventData) => void,
  fail: (message: string) => void,
  state: (s: string) => void,
  level: (n: number) => void,
) {
  const room = new Room();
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
    if (e.ready) {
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
          audio: true,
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
        await room.connect(url, token);
        if (closed) {
          await room.disconnect();
          return;
        }
        await room.localParticipant.setMicrophoneEnabled(true);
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
      await room.localParticipant.setMicrophoneEnabled(!value);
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

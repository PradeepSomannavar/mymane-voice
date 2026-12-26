import { useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  AudioLines,
  Building2,
  Check,
  ChevronDown,
  Clock3,
  Copy,
  Headphones,
  History,
  IndianRupee,
  LayoutGrid,
  MessageSquareText,
  Mic,
  MicOff,
  Monitor,
  Moon,
  Pause,
  Phone,
  PhoneOff,
  Play,
  Settings2,
  SlidersHorizontal,
  Sun,
  Users,
  Volume2,
  VolumeX,
  X,
  Zap,
} from "lucide-react";
import {
  clock,
  cost,
  scenarios,
  type IsolationStatus,
  type Line,
  type Status,
  type Usage,
} from "./trial";
import {
  fetchMe,
  loadSavedSession,
  persistSession,
  resolveEmployeeTheme,
  saveEmployeeTheme,
  type AuthSession,
  type ThemePreference,
} from "./auth";
import { AgentConfigPanel } from "./AgentConfigPanel";
import { CallHistoryPanel } from "./CallHistoryPanel";
import { DashboardPanel } from "./DashboardPanel";
import { OwnerDashboard } from "./OwnerDashboard";
import { PropertiesPanel } from "./PropertiesPanel";
import type { createCall } from "./room";
import "@fontsource-variable/geist";
import "./style.css";

const themes: ThemePreference[] = ["Light", "Dark", "System"];
type ActiveView =
  "dashboard" | "playground" | "calls" | "properties" | "config" | "account";

type ExtendedStatus = Status & {
  ttsProvider?: string;
  sttProvider?: string;
};

type HistoryEntry = {
  title: string;
  when: string;
  lines: Line[];
  duration: number;
};

const WAVE_WEIGHTS = [
  0.22, 0.36, 0.55, 0.42, 0.72, 0.9, 0.64, 0.48, 0.86, 1.0, 0.78, 0.58, 0.94,
  0.82, 0.62, 0.88, 0.96, 0.7, 0.5, 0.84, 0.66, 0.44, 0.58, 0.34, 0.24,
];

function Waveform({ active, level }: { active: boolean; level: number }) {
  const energy = active ? Math.min(1, 0.32 + level * 1.6) : 0.16;
  return (
    <div className="waveform" aria-hidden>
      {WAVE_WEIGHTS.map((w, i) => (
        <span
          key={i}
          className="wave-bar"
          style={{
            height: `${Math.max(8, Math.round(w * energy * 54))}px`,
            opacity: active ? 0.45 + w * 0.55 : 0.22,
          }}
        />
      ))}
    </div>
  );
}

function App() {
  const [probe, setProbe] = useState("");
  async function checkLocalAudio() {
    setProbe("Testing…");
    try {
      const { testLocalAudio } = await import("./room");
      await testLocalAudio();
      setProbe("Passed · Audio received in both directions.");
    } catch (err) {
      setProbe(
        err instanceof Error && err.name === "LocalAudioError"
          ? `Could not verify audio · ${err.message}`
          : "Could not verify audio. Check the local LiveKit server and retry.",
      );
    }
  }

  const [authSession, setAuthSession] = useState<AuthSession | null>(() =>
    loadSavedSession(),
  );
  const [theme, setTheme] = useState<ThemePreference>(() =>
    resolveEmployeeTheme(
      loadSavedSession()?.employee,
      localStorage.getItem("trial-theme"),
    ),
  );
  const [activeView, setActiveView] = useState<ActiveView>("dashboard");
  const [live, setLive] = useState(false);
  const [status, setStatus] = useState<ExtendedStatus>();
  const [panel, setPanel] = useState("");
  const [idx, select] = useState(0);
  const [running, run] = useState(false);
  const [paused, pause] = useState(false);
  const [mute, setMute] = useState(false);
  const [speechStart, setSpeechStart] = useState<number>();
  const [isolation, setIsolation] = useState<IsolationStatus>();
  const [phase, setPhase] = useState("Ready");
  const [elapsed, tick] = useState(0);
  const [level, signal] = useState(0);
  const [lines, update] = useState<Line[]>([]);
  const [history, save] = useState<HistoryEntry[]>([]);
  const [usage, meter] = useState<Usage>();
  const [latency, speed] = useState<number>();
  const [notice, warn] = useState("");
  const [copied, copy] = useState(false);

  const call = useRef<ReturnType<typeof createCall> | null>(null);
  const gen = useRef(0);
  const secs = useRef(0);
  const log = useRef<Line[]>([]);
  const list = useRef<HTMLDivElement>(null);
  const dialog = useRef<HTMLDialogElement>(null);

  const scenario = scenarios[idx];
  const title = live ? "Live microphone" : scenario.name;
  const canLive = status && !status.missing.length;
  const ready = live && !canLive ? "Setup needed" : phase;

  function refresh() {
    fetch("/api/status")
      .then((r) => r.json())
      .then(setStatus)
      .catch(() => setStatus(undefined));
  }

  useEffect(() => {
    refresh();
    const saved = loadSavedSession();
    if (saved) {
      fetchMe(saved.sessionToken)
        .then((res) => {
          const updated = { ...saved, employee: res.employee };
          setAuthSession(updated);
          persistSession(updated);
          setTheme(resolveEmployeeTheme(res.employee, "Light"));
        })
        .catch(() => {
          setAuthSession(null);
          persistSession(null);
        });
    }
    return () => {
      call.current?.close();
      window.speechSynthesis?.cancel();
    };
  }, []);

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    if (!authSession) {
      localStorage.setItem("trial-theme", theme);
    }
  }, [theme, authSession]);

  async function chooseTheme(next: ThemePreference) {
    setTheme(next);
    if (authSession) {
      try {
        const res = await saveEmployeeTheme(authSession.sessionToken, next);
        setAuthSession({ ...authSession, employee: res.employee });
      } catch {
        // Keep local UI theme updated even if server sync fails transiently.
      }
    }
  }

  useEffect(() => {
    if (panel) dialog.current?.showModal();
    else dialog.current?.close();
  }, [panel]);

  useEffect(() => {
    if (list.current) list.current.scrollTop = list.current.scrollHeight;
  }, [lines]);

  function append(role: Line["role"], text: string) {
    log.current = [...log.current, { role, text, time: secs.current }];
    update(log.current);
  }

  function reset() {
    setSpeechStart(undefined);
    setIsolation(undefined);
    secs.current = 0;
    tick(0);
    log.current = [];
    update([]);
    setPhase("Ready");
    warn("");
    meter(undefined);
    speed(undefined);
    signal(0);
    copy(false);
  }

  function stop(reason = "") {
    gen.current++;
    call.current?.close();
    call.current = null;
    window.speechSynthesis?.cancel();
    window.speechSynthesis?.resume();
    run(false);
    pause(false);
    setMute(false);
    setPhase(reason ? "Stopped" : "Ended");
    warn(reason);
    if (log.current.length) {
      save((prev) =>
        [
          {
            title,
            lines: log.current,
            duration: secs.current,
            when: new Date().toLocaleTimeString([], {
              hour: "2-digit",
              minute: "2-digit",
            }),
          },
          ...prev,
        ].slice(0, 10),
      );
    }
  }

  async function start() {
    if (live && !canLive) {
      refresh();
      setPanel("Connections");
      return;
    }
    reset();
    run(true);
    const id = ++gen.current;
    if (!live) {
      setPhase("Playing");
      return;
    }
    setPhase("Connecting");
    try {
      const { createCall } = await import("./room");
      if (gen.current !== id) return;
      call.current = createCall(
        (e) => {
          if (gen.current !== id) return;
          if (e.ended) return stop();
          if (e.callerSpeaking != null) {
            setSpeechStart(e.callerSpeaking ? secs.current : undefined);
          }
          if (e.isolation) {
            setIsolation(e.isolation);
            if (e.isolation.bypassed) {
              warn(
                `Voice isolation (${e.isolation.mode}) bypassed: ${e.isolation.reason || "using unfiltered microphone audio."}`,
              );
            }
          }
          if (e.role && e.text) append(e.role, e.text);
          if (e.usage) meter(e.usage);
          if (e.latency != null) speed(e.latency);
        },
        (msg) => {
          if (gen.current === id) stop(msg);
        },
        (s) => {
          if (gen.current === id) setPhase(s);
        },
        signal,
      );
      await call.current.start();
    } catch {
      if (gen.current === id) {
        stop("The live audio module could not load. Please reload.");
      }
    }
  }

  useEffect(() => {
    if (!running || paused) return;
    const started = performance.now();
    const base = secs.current;
    const t = setInterval(() => {
      secs.current = base + Math.floor((performance.now() - started) / 1000);
      tick(secs.current);
      if (secs.current >= 300) stop();
    }, 250);
    return () => clearInterval(t);
  }, [running, paused]);

  useEffect(() => {
    if (!running || live || paused) return;
    const current = lines.length;
    if (current >= scenario.lines.length) {
      const end = setInterval(() => {
        if (
          !window.speechSynthesis?.speaking &&
          !window.speechSynthesis?.pending
        ) {
          stop();
        }
      }, 1500);
      return () => clearInterval(end);
    }
    const text = scenario.lines[current];
    const id = setTimeout(
      () => {
        append(current % 2 ? "user" : "assistant", text);
        if (!mute && window.speechSynthesis) {
          const u = new SpeechSynthesisUtterance(text);
          u.lang = idx === 3 && current >= 3 ? "en-IN" : scenario.code;
          u.rate = current % 2 ? 1.04 : 0.98;
          u.pitch = current % 2 ? 0.84 : 1.06;
          u.onerror = (e) => {
            if (e.error !== "canceled" && e.error !== "interrupted") {
              warn(
                "Voice unavailable on this device. Follow the transcript instead.",
              );
            }
          };
          window.speechSynthesis.speak(u);
        }
      },
      current ? Math.max(3300, scenario.lines[current - 1].length * 85) : 100,
    );
    return () => clearTimeout(id);
  }, [running, live, lines, paused, mute, idx, scenario]);

  async function silence() {
    try {
      if (live) await call.current?.mute(!mute);
      else window.speechSynthesis?.cancel();
      setMute(!mute);
    } catch {
      stop("Could not change the microphone state.");
    }
  }

  function changeScenario(n: number) {
    select(n);
    setLive(false);
    reset();
    setPanel("");
  }

  function togglePause() {
    if (paused) window.speechSynthesis?.resume();
    else window.speechSynthesis?.pause();
    pause(!paused);
  }

  const ms = (n?: number) => (n == null ? "—" : `${Math.round(n * 1000)} ms`);
  const price = live
    ? status?.rates && usage
      ? `₹${cost(usage, elapsed, status.rates).toFixed(2)}`
      : "—"
    : "₹0.00";

  const navItems: Array<[ActiveView, string, typeof LayoutGrid]> = [
    ["dashboard", "Dashboard", LayoutGrid],
    ["playground", "Voice", AudioLines],
    ["calls", "Calls", History],
    ["properties", "Properties", Building2],
    ["config", "AI Settings", SlidersHorizontal],
    ["account", authSession ? "Account" : "Sign in", Users],
  ];

  return (
    <div className="app-shell">
      <aside className="rail">
        <button
          type="button"
          className="rail-brand"
          onClick={() => setActiveView("dashboard")}
        >
          <span className="rail-logo">M</span>
          <strong>MyMane</strong>
          <small>v0.2</small>
        </button>

        <nav className="rail-nav" aria-label="Workspace navigation">
          {navItems.map(([id, label, Icon]) => (
            <button
              key={id}
              type="button"
              className={`rail-btn ${activeView === id ? "active" : ""}`}
              onClick={() => {
                setActiveView(id);
                window.scrollTo({ top: 0, behavior: "smooth" });
              }}
            >
              <Icon />
              <span>{label}</span>
            </button>
          ))}
        </nav>

        <div className="rail-footer">
          <button
            type="button"
            className="rail-btn"
            aria-label="Theme"
            onClick={() => setPanel("Appearance")}
          >
            {theme === "Light" ? (
              <Sun />
            ) : theme === "Dark" ? (
              <Moon />
            ) : (
              <Monitor />
            )}
            <span>{theme}</span>
          </button>
          <button
            type="button"
            className="rail-btn"
            onClick={() => {
              refresh();
              setPanel("Connections");
            }}
          >
            <i className={`dot ${status ? "online" : ""}`} />
            <span>{status ? "Local server" : "Offline"}</span>
          </button>
        </div>
      </aside>

      <main className="canvas">
        {activeView === "dashboard" && (
          <OwnerDashboard
            session={authSession}
            status={status}
            onRefreshStatus={refresh}
            onOpenVoice={(isLive) => {
              setLive(isLive);
              setActiveView("playground");
            }}
            onOpenCalls={() => setActiveView("calls")}
            onOpenProperties={() => setActiveView("properties")}
            onOpenConfig={() => setActiveView("config")}
            onOpenSignIn={() => setActiveView("account")}
            onOpenConnections={() => setPanel("Connections")}
          />
        )}

        {activeView === "calls" && (
          <div className="canvas-wide">
            <CallHistoryPanel
              session={authSession}
              localSessions={history}
              onOpenSignIn={() => setActiveView("account")}
            />
          </div>
        )}

        {activeView === "properties" && (
          <div className="canvas-wide">
            <PropertiesPanel
              session={authSession}
              onOpenSignIn={() => setActiveView("account")}
            />
          </div>
        )}

        {activeView === "config" && (
          <div className="canvas-wide">
            <AgentConfigPanel
              session={authSession}
              onOpenSignIn={() => setActiveView("account")}
            />
          </div>
        )}

        {activeView === "account" && (
          <div className="canvas-wide">
            <DashboardPanel
              session={authSession}
              onSignedIn={(next) => {
                setAuthSession(next);
                persistSession(next);
                setTheme(resolveEmployeeTheme(next.employee, "Light"));
              }}
              onSignedOut={() => {
                setAuthSession(null);
                persistSession(null);
                setTheme(
                  resolveEmployeeTheme(
                    null,
                    localStorage.getItem("trial-theme"),
                  ),
                );
              }}
            />
          </div>
        )}

        {activeView === "playground" && (
          <div className="canvas-inner page">
            <div className="page-head">
              <div>
                <h1>Voice studio</h1>
                <p>Live microphone testing and scripted demo calls.</p>
              </div>
              <div className="seg">
                {["Sample call", "Live mic"].map((text, i) => (
                  <button
                    key={text}
                    type="button"
                    disabled={running}
                    className={live === !!i ? "chosen" : ""}
                    onClick={() => {
                      if (live !== !!i) {
                        reset();
                        setLive(!!i);
                        refresh();
                      }
                    }}
                  >
                    {i ? <Mic /> : <Headphones />}
                    {text}
                  </button>
                ))}
              </div>
            </div>

            {notice && <div role="alert">{notice}</div>}

            <div className="studio-card">
              <div className="studio-top">
                <span className="ws-badge">
                  <i className={`dot ${running && !paused ? "online" : ""}`} />
                  {paused ? "Paused" : ready}
                </span>

                <div className="studio-telemetry">
                  <span>
                    <Clock3 />
                    <b>{clock(elapsed)}</b>
                  </span>
                  <span>
                    <Zap />
                    <b>{ms(latency)}</b>
                  </span>
                  <span>
                    <IndianRupee />
                    <b>{price}</b>
                  </span>
                  <span className="ws-badge ws-badge-accent">
                    {live
                      ? `${status?.ttsProvider || "sarvam"} · ${status?.model || "—"}`
                      : scenario.lang}
                  </span>
                  {live && isolation && (
                    <span className="ws-badge ws-badge-good">
                      {isolation.active ? isolation.mode : "Isolation off"}
                    </span>
                  )}
                </div>
              </div>

              <div className="studio-stage">
                <Waveform active={running && !paused} level={level} />

                <div className="studio-caption">
                  <strong>Dhvani</strong>
                  <small role="status">
                    {live &&
                    running &&
                    !mute &&
                    speechStart != null &&
                    elapsed - speechStart >= 10
                      ? "Continuous speech detected. Pause or mute briefly."
                      : running
                        ? paused
                          ? "Call paused"
                          : live
                            ? "Listening live…"
                            : "Playing sample conversation…"
                        : "MyMane Voice Receptionist"}
                  </small>
                </div>

                <div className="studio-dock">
                  {!live && (
                    <button
                      type="button"
                      className="btn btn-secondary"
                      disabled={running}
                      onClick={() => setPanel("Scenarios")}
                    >
                      {scenario.name}
                      <ChevronDown />
                    </button>
                  )}

                  {running && (
                    <button
                      type="button"
                      title={mute ? "Unmute" : "Mute"}
                      className="btn btn-secondary"
                      disabled={live && phase !== "Connected"}
                      onClick={silence}
                    >
                      {live ? (
                        mute ? (
                          <MicOff />
                        ) : (
                          <Mic />
                        )
                      ) : mute ? (
                        <VolumeX />
                      ) : (
                        <Volume2 />
                      )}
                      {mute ? "Unmute" : "Mute"}
                    </button>
                  )}

                  {!running ? (
                    <button
                      type="button"
                      className="btn btn-primary"
                      onClick={start}
                    >
                      {live ? (
                        canLive ? (
                          <Phone />
                        ) : (
                          <Settings2 />
                        )
                      ) : (
                        <Play fill="currentColor" />
                      )}
                      {live
                        ? canLive
                          ? "Start live call"
                          : "Set up live mic"
                        : phase === "Ended"
                          ? "Replay sample"
                          : "Play sample call"}
                    </button>
                  ) : (
                    <>
                      {!live && (
                        <button
                          type="button"
                          className="btn btn-primary"
                          onClick={togglePause}
                        >
                          {paused ? <Play /> : <Pause />}
                          {paused ? "Resume" : "Pause"}
                        </button>
                      )}
                      <button
                        type="button"
                        className="btn btn-danger"
                        onClick={() => stop()}
                      >
                        <PhoneOff />
                        End call
                      </button>
                    </>
                  )}
                </div>
              </div>
            </div>

            <div className="card transcript-studio">
              <div className="card-head">
                <h3>
                  <MessageSquareText />
                  Transcript
                  <span className="ws-badge">{lines.length}</span>
                </h3>
                <button
                  type="button"
                  className="btn btn-ghost"
                  disabled={!lines.length}
                  onClick={async () => {
                    try {
                      await navigator.clipboard.writeText(
                        lines
                          .map((x) => `${clock(x.time)} ${x.role}: ${x.text}`)
                          .join("\n"),
                      );
                      copy(true);
                      setTimeout(() => copy(false), 1600);
                    } catch {
                      warn("Clipboard blocked. Select text to copy.");
                    }
                  }}
                >
                  {copied ? <Check /> : <Copy />}
                  {copied ? "Copied" : "Copy"}
                </button>
              </div>

              <div ref={list} className="chat-scroll" aria-live="polite">
                {lines.length ? (
                  lines.map((line, i) => (
                    <div
                      key={i}
                      className={`chat-msg ${line.role === "user" ? "caller" : "agent"}`}
                    >
                      <div className="chat-meta">
                        <b>
                          {line.role === "user"
                            ? live
                              ? "You"
                              : "Caller"
                            : line.role === "trial"
                              ? "Tool"
                              : "Dhvani"}
                        </b>
                        <span>{clock(line.time)}</span>
                      </div>
                      <div className="chat-bubble">{line.text}</div>
                    </div>
                  ))
                ) : (
                  <div className="empty-state">
                    <MessageSquareText />
                    <h3>No messages yet</h3>
                    <p>
                      {live
                        ? "Start a live call and speak to Dhvani."
                        : "Start a sample call to hear a demo conversation."}
                    </p>
                  </div>
                )}
              </div>
            </div>
          </div>
        )}
      </main>

      <dialog
        ref={dialog}
        onCancel={() => setPanel("")}
        onClick={(e) => {
          if (e.target === e.currentTarget) setPanel("");
        }}
      >
        <div className="dialog-head">
          <h3>{panel}</h3>
          <button
            type="button"
            className="icon-btn"
            aria-label="Close"
            onClick={() => setPanel("")}
          >
            <X />
          </button>
        </div>

        <div className="dialog-body">
          {panel === "Appearance" &&
            themes.map((t) => (
              <button
                type="button"
                className="option"
                key={t}
                onClick={() => {
                  void chooseTheme(t);
                  setPanel("");
                }}
              >
                {t}
                {theme === t && <Check />}
              </button>
            ))}

          {panel === "Scenarios" && (
            <>
              {running && <p>End this call before switching scenarios.</p>}
              {scenarios.map((s, i) => (
                <button
                  type="button"
                  className="option"
                  key={s.name}
                  disabled={running}
                  onClick={() => changeScenario(i)}
                >
                  <span>
                    <b>
                      {s.name} · {s.lang}
                    </b>
                    <small>{s.detail}</small>
                  </span>
                  {idx === i && !live && <Check />}
                </button>
              ))}
            </>
          )}

          {panel === "Connections" && (
            <>
              {status?.local && (
                <>
                  <h4>Local LiveKit</h4>
                  <p>Verify two-way local audio without AI credits.</p>
                  <button
                    type="button"
                    className="btn btn-secondary"
                    onClick={checkLocalAudio}
                    disabled={probe === "Testing…" || running}
                  >
                    Test local audio
                  </button>
                  {probe && <b role="status">{probe}</b>}
                </>
              )}
              <h4>AI conversation</h4>
              <p>
                {!status
                  ? "Start the local FastAPI server."
                  : canLive
                    ? "Provider settings are present. Ensure the voice worker is running before joining."
                    : "Add these missing settings to .env and restart:"}
              </p>
              {status?.missing.map((k) => (
                <code key={k}>{k}</code>
              ))}
              <button
                type="button"
                className="btn btn-primary"
                onClick={refresh}
              >
                Check again
              </button>
            </>
          )}
        </div>
      </dialog>
    </div>
  );
}

createRoot(document.getElementById("root")!).render(<App />);

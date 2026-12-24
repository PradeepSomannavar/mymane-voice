import { useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  Activity,
  AudioLines,
  ChevronDown,
  ChevronRight,
  Check,
  CircleHelp,
  Clock3,
  Copy,
  FileText,
  Globe2,
  Headphones,
  History,
  IndianRupee,
  Layers3,
  MessageSquareText,
  Mic,
  MicOff,
  Monitor,
  Moon,
  PanelLeft,
  Pause,
  Phone,
  PhoneOff,
  Play,
  Radio,
  Settings2,
  SlidersHorizontal,
  Sun,
  Timer,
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
  type Usage,
  type Status,
} from "./trial";
import {
  resolveEmployeeTheme,
  saveEmployeeTheme,
  type AuthSession,
  type ThemePreference,
} from "./auth";
import { AgentConfigPanel } from "./AgentConfigPanel";
import { CallHistoryPanel } from "./CallHistoryPanel";
import { DashboardPanel } from "./DashboardPanel";
import { Orb } from "./Orb";
import { PropertiesPanel } from "./PropertiesPanel";
import type { createCall } from "./room";
import "@fontsource-variable/geist";
import "./style.css";

const themes = ["Light", "Dark", "System"];
type ActiveView = "playground" | "calls" | "properties" | "config" | "account";
const VIEW_TITLES: Record<ActiveView, string> = {
  playground: "Voice playground",
  calls: "Call history",
  properties: "Properties & docs",
  config: "AI config & leads",
  account: "Team & account",
};
type HistoryEntry = {
  title: string;
  when: string;
  lines: Line[];
  duration: number;
};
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
  const [theme, setTheme] = useState<ThemePreference>(() =>
    resolveEmployeeTheme(null, localStorage.getItem("trial-theme")),
  );
  const [authSession, setAuthSession] = useState<AuthSession | null>(null);
  const [activeView, setActiveView] = useState<ActiveView>("playground");
  const [compact, toggle] = useState(false);
  const [live, setLive] = useState(false);
  const [status, setStatus] = useState<Status>();
  const [panel, setPanel] = useState("");
  const [idx, select] = useState(0);
  const [running, run] = useState(false),
    [paused, pause] = useState(false),
    [mute, setMute] = useState(false);
  const [speechStart, setSpeechStart] = useState<number>();
  const [isolation, setIsolation] = useState<IsolationStatus>();
  const [phase, setPhase] = useState("Ready");
  const [elapsed, tick] = useState(0),
    [level, signal] = useState(0);
  const [lines, update] = useState<Line[]>([]);
  const [history, save] = useState<HistoryEntry[]>([]);
  const [usage, meter] = useState<Usage>(),
    [ttft, first] = useState<number>(),
    [latency, speed] = useState<number>();
  const [notice, warn] = useState(""),
    [copied, copy] = useState(false);
  const call = useRef<ReturnType<typeof createCall> | null>(null);
  const gen = useRef(0),
    secs = useRef(0),
    log = useRef<Line[]>([]);
  const list = useRef<HTMLDivElement>(null),
    dialog = useRef<HTMLDialogElement>(null);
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
    first(undefined);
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
    if (log.current.length)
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
          if (e.callerSpeaking != null)
            setSpeechStart(e.callerSpeaking ? secs.current : undefined);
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
          if (e.ttft != null) first(e.ttft);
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
      if (gen.current === id)
        stop("The live audio module could not load. Please reload.");
    }
  }
  useEffect(() => {
    if (!running || paused) return;
    const start = performance.now(),
      base = secs.current;
    const t = setInterval(() => {
      secs.current = base + Math.floor((performance.now() - start) / 1000);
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
        )
          stop();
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
            if (e.error !== "canceled" && e.error !== "interrupted")
              warn(
                "Voice unavailable on this device. Follow the transcript instead.",
              );
          };
          window.speechSynthesis.speak(u);
        }
      },
      current ? Math.max(3300, scenario.lines[current - 1].length * 85) : 100,
    );
    return () => clearTimeout(id);
  }, [running, live, lines, paused, mute]);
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
  function transcript(items: Line[]) {
    return (
      <div
        className="chat-pane"
        style={{ maxHeight: "none", padding: "14px 16px" }}
      >
        {items.map((line, i) => (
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
        ))}
      </div>
    );
  }
  const ms = (n?: number) => (n == null ? "—" : Math.round(n * 1000) + " ms");
  const price = live
    ? status?.rates && usage
      ? "₹" + cost(usage, elapsed, status.rates).toFixed(3)
      : "—"
    : "₹0.00";
  const workspaceNav: Array<[ActiveView, string, typeof AudioLines]> = [
    ["playground", "Voice playground", AudioLines],
    ["calls", "Call history", History],
    ["properties", "Properties & docs", FileText],
    ["config", "AI config & leads", SlidersHorizontal],
    ["account", authSession ? "Team & account" : "Employee sign in", Settings2],
  ];
  return (
    <div className={"shell " + (compact ? "compact" : "")}>
      <aside>
        <div className="brand">
          <svg viewBox="0 0 36 36" aria-hidden>
            <rect width="36" height="36" rx="9" fill="#5045e5" />
            <path
              d="M7 25V15l6-5 5 5 5-5 6 5v10M13 25v-8l5 5 5-5v8"
              fill="none"
              stroke="white"
              strokeWidth="2.5"
              strokeLinecap="round"
              strokeLinejoin="round"
            />
          </svg>
          <strong>MyMane</strong>
          <small>Voice</small>
        </div>
        <label className="group">Workspace</label>
        {workspaceNav.map(([id, name, Icon]) => (
          <button
            key={id}
            title={name}
            className={activeView === id ? "active" : ""}
            onClick={() => {
              setActiveView(id);
              window.scrollTo({ top: 0, behavior: "smooth" });
            }}
          >
            <Icon />
            <span>{name}</span>
          </button>
        ))}
        <div className="grow" />
        <label className="group">Tools</label>
        <button title="Scenarios" onClick={() => setPanel("Scenarios")}>
          <Layers3 />
          <span>Sample scenarios</span>
        </button>
        <button
          title="Connections"
          onClick={() => {
            refresh();
            setPanel("Connections");
          }}
        >
          <Settings2 />
          <span>Connections</span>
        </button>
        <button title="Help" onClick={() => setPanel("Quick guide")}>
          <CircleHelp />
          <span>Help & guide</span>
        </button>
        <div className="profile">
          <div>
            {authSession
              ? authSession.employee.fullName.slice(0, 2).toUpperCase()
              : "MM"}
          </div>
          <span>
            <b>{authSession ? authSession.employee.fullName : "MyMane"}</b>
            <small>
              {authSession ? authSession.employee.role : "Local workspace"}
            </small>
          </span>
        </div>
      </aside>
      <main>
        <header>
          <button
            title="Toggle sidebar"
            className="icon sidebar"
            onClick={() => toggle(!compact)}
          >
            <PanelLeft />
          </button>
          <span className="crumb">Workspace</span>
          <ChevronRight className="crumb" />
          <b>{VIEW_TITLES[activeView]}</b>
          <div className="grow" />
          <button
            className="mobile"
            title="Call history"
            onClick={() => setActiveView("calls")}
          >
            <History />
          </button>
          <button
            className="connection"
            onClick={() => {
              refresh();
              setPanel("Connections");
            }}
          >
            <i className={status ? "online" : ""} />
            {status ? "Local server" : "Offline preview"}
          </button>
          <button
            className="icon"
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
          </button>
        </header>
        <section className="wrap">
          {activeView === "calls" && (
            <CallHistoryPanel
              session={authSession}
              localSessions={history}
              onOpenSignIn={() => setActiveView("account")}
            />
          )}
          {activeView === "properties" && (
            <PropertiesPanel
              session={authSession}
              onOpenSignIn={() => setActiveView("account")}
            />
          )}
          {activeView === "config" && (
            <AgentConfigPanel
              session={authSession}
              onOpenSignIn={() => setActiveView("account")}
            />
          )}
          {activeView === "account" && (
            <DashboardPanel
              session={authSession}
              onSignedIn={(next) => {
                setAuthSession(next);
                setTheme(resolveEmployeeTheme(next.employee, "Light"));
              }}
              onSignedOut={() => {
                setAuthSession(null);
                setTheme(
                  resolveEmployeeTheme(
                    null,
                    localStorage.getItem("trial-theme"),
                  ),
                );
              }}
            />
          )}
          {activeView === "playground" && (
            <>
              <div className="heading">
                <div>
                  <h1>Voice playground</h1>
                  <p>
                    Test your receptionist and review each turn of the
                    conversation.
                  </p>
                </div>
                <div className="seg">
                  {["Sample call", "Live mic"].map((text, i) => (
                    <button
                      key={text}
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
              <div className="gridbox">
                <div className="column">
                  <article className="stage">
                    <div className="topline">
                      <span className="pill">
                        <i className={running && !paused ? "online" : ""} />
                        {paused ? "Paused" : ready}
                      </span>
                      <time>
                        <Timer />
                        {clock(elapsed)}
                      </time>
                    </div>
                    <Orb active={running && !paused} level={level} />
                    <h2>Dhvani</h2>
                    <p role="status">
                      {live &&
                      running &&
                      !mute &&
                      speechStart != null &&
                      elapsed - speechStart >= 10
                        ? "Continuous speech detected. Pause or mute your mic briefly."
                        : "MyMane AI receptionist"}
                    </p>
                    <div className="controls">
                      {running && (
                        <button
                          title={mute ? "Unmute" : "Mute"}
                          className="secondary"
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
                        </button>
                      )}
                      {!running ? (
                        <button className="primary" onClick={start}>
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
                            <button className="primary" onClick={togglePause}>
                              {paused ? <Play /> : <Pause />}
                              {paused ? "Resume" : "Pause"}
                            </button>
                          )}
                          <button className="danger" onClick={() => stop()}>
                            <PhoneOff />
                            End call
                          </button>
                        </>
                      )}
                    </div>
                    <small>
                      {live
                        ? "Synthetic enquiries only · 5 minute limit"
                        : "Scripted audio · No microphone required"}
                    </small>
                  </article>
                  {notice && <div role="alert">{notice}</div>}
                  <article className="transcript">
                    <div className="bar">
                      <MessageSquareText />
                      <h3>Transcript</h3>
                      <span className="count">{lines.length}</span>
                      <div className="grow" />
                      <button
                        className="copy"
                        disabled={!lines.length}
                        onClick={async () => {
                          try {
                            await navigator.clipboard.writeText(
                              lines
                                .map(
                                  (x) =>
                                    clock(x.time) +
                                    " " +
                                    x.role +
                                    ": " +
                                    x.text,
                                )
                                .join("\n"),
                            );
                            copy(true);
                            setTimeout(() => copy(false), 1600);
                          } catch {
                            warn(
                              "Clipboard blocked. Select transcript text to copy.",
                            );
                          }
                        }}
                      >
                        {copied ? <Check /> : <Copy />}
                        {copied ? "Copied" : "Copy"}
                      </button>
                    </div>
                    <div ref={list} className="scroll" aria-live="polite">
                      {lines.length ? (
                        transcript(lines)
                      ) : (
                        <div className="empty">
                          <FileText />
                          <p>
                            {live
                              ? "Speak to Dhvani to start the transcript."
                              : "Play a sample call to see the transcript."}
                          </p>
                        </div>
                      )}
                    </div>
                  </article>
                </div>
                <div className="column">
                  <article>
                    <div className="bar">
                      <SlidersHorizontal />
                      <h3>Test setup</h3>
                    </div>
                    <div className="pad">
                      {!live && (
                        <>
                          <label>Scenario</label>
                          <button
                            className="field"
                            disabled={running}
                            onClick={() => setPanel("Scenarios")}
                          >
                            <Phone />
                            {scenario.name}
                            <ChevronDown />
                          </button>
                        </>
                      )}
                      <div className="row">
                        <Globe2 />
                        Language<b>{live ? "Auto-detect" : scenario.lang}</b>
                      </div>
                      <div className="row">
                        <Volume2 />
                        Voice<b>{live ? "Sarvam" : "Browser voice"}</b>
                      </div>
                      <div className="row">
                        <Radio />
                        Model
                        <b>
                          {live ? status?.model || "Unavailable" : "Scripted"}
                        </b>
                      </div>
                      {live && (
                        <div className="row">
                          <Mic />
                          Isolation
                          <b>
                            {isolation
                              ? isolation.bypassed
                                ? `Bypassed (${isolation.mode})`
                                : isolation.active
                                  ? `${isolation.mode} · active`
                                  : "Off"
                              : status?.voiceIsolator
                                ? status.voiceIsolator.mode === "off"
                                  ? "Off"
                                  : status.voiceIsolator.ready
                                    ? `${status.voiceIsolator.mode} · ready`
                                    : `${status.voiceIsolator.mode} · missing model`
                                : "Unavailable"}
                          </b>
                        </div>
                      )}
                    </div>
                  </article>
                  <article>
                    <div className="bar">
                      <Activity />
                      <h3>Session metrics</h3>
                    </div>
                    <div className="pad stats">
                      <div className="row">
                        <Clock3 />
                        Duration<b>{clock(elapsed)}</b>
                      </div>
                      <div className="row">
                        <Zap />
                        Response time<b>{ms(latency)}</b>
                      </div>
                      <div className="row">
                        <Timer />
                        First token<b>{ms(ttft)}</b>
                      </div>
                      <div className="row">
                        <IndianRupee />
                        Estimated cost<b>{price}</b>
                      </div>
                    </div>
                    <div className="note">
                      {live
                        ? status?.rates
                          ? "Based on reported usage and your configured rates."
                          : "Add provider rates in .env to estimate costs."
                        : "Latency is measured in live mic mode."}
                    </div>
                  </article>
                  <button
                    className="guide"
                    onClick={() => setPanel("Quick guide")}
                  >
                    <CircleHelp />
                    Playground guide
                    <ChevronRight />
                  </button>
                </div>
              </div>
            </>
          )}
        </section>
      </main>
      <dialog
        ref={dialog}
        onCancel={() => setPanel("")}
        onClick={(e) => {
          if (e.target === e.currentTarget) setPanel("");
        }}
      >
        <div className="content">
          <div className="bar">
            <h3>{panel}</h3>
            <div className="grow" />
            <button
              className="icon"
              aria-label="Close"
              onClick={() => setPanel("")}
            >
              <X />
            </button>
          </div>
          <div className="body">
            {panel === "Appearance" &&
              (themes as ThemePreference[]).map((t) => (
                <button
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
                    className="option"
                    key={s.name}
                    disabled={running}
                    onClick={() => changeScenario(i)}
                  >
                    <span>
                      {s.name} · {s.lang}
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
                    <p>
                      Send a silent test between two browser participants. No
                      microphone, AI keys or cloud account needed.
                    </p>
                    <button
                      className="secondary"
                      onClick={checkLocalAudio}
                      disabled={probe === "Testing…" || running}
                    >
                      Test local audio
                    </button>
                    <b role="status">{probe}</b>
                  </>
                )}
                <h4>AI conversation</h4>
                <p>
                  {!status
                    ? "Start the local FastAPI server."
                    : canLive
                      ? status.local
                        ? "Provider settings are present. This check does not confirm the worker is running—restart with python scripts/playground.py --serve --agent before joining."
                        : "Provider settings are present. This check does not confirm the worker is running—start uv run --locked python -m apps.agent.main start before joining."
                      : status.local
                        ? "Add these missing settings to the private .env file and restart with python scripts/playground.py --serve --agent."
                        : "Add these missing settings to the private .env file and restart the API and worker."}
                </p>
                {status?.missing.map((k) => (
                  <code key={k}>{k}</code>
                ))}
                <p>
                  Live calls use{" "}
                  {status?.local ? "local LiveKit" : "LiveKit Cloud"}, Sarvam
                  and the selected model. They may incur charges. Use fictional
                  details only.
                </p>
                <button className="primary" onClick={refresh}>
                  Check again
                </button>
              </>
            )}
            {panel === "Quick guide" && (
              <>
                <h4>Sample call</h4>
                <p>
                  Choose a scenario to hear a scripted exchange. Playback
                  depends on your installed voices. No microphone or provider
                  keys are needed.
                </p>
                <h4>Live mic</h4>
                <p>
                  Connect your providers and restart with{" "}
                  <code>python scripts/playground.py --serve --agent</code> so
                  the voice worker joins the room. Try asking for a 2BHK in
                  Tilakwadi under ₹18,000. Speech and replies use external
                  services.
                </p>
                <h4>Measurements</h4>
                <p>
                  Response time is the latest agent-reported end-of-speech to
                  reply interval. First token measures the model only. Estimated
                  costs exclude phone charges.
                </p>
              </>
            )}
          </div>
        </div>
      </dialog>
    </div>
  );
}
createRoot(document.getElementById("root")!).render(<App />);

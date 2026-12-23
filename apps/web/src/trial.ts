export type Line = {
  role: "user" | "assistant" | "trial";
  text: string;
  time: number;
};
export type Usage = {
  input: number;
  output: number;
  characters: number;
  audio: number;
};
type Rates = Record<
  "ROOM_MIN" | "STT_MIN" | "TTS_1K" | "INPUT_1M" | "OUTPUT_1M",
  number
>;
export type IsolationStatus = {
  mode: string;
  active: boolean;
  bypassed: boolean;
  reason?: string;
};
export type Status = {
  local: boolean;
  provider: string;
  model: string;
  missing: string[];
  rates: Rates | null;
  voiceIsolator?: {
    mode: string;
    ready: boolean;
  };
};
export type EventData = Partial<Line> & {
  usage?: Usage;
  latency?: number;
  ttft?: number;
  error?: boolean;
  ready?: boolean;
  callerSpeaking?: boolean;
  ended?: boolean;
  isolation?: IsolationStatus;
};
export function cost(u: Usage, seconds: number, r: Rates) {
  return (
    (seconds * r.ROOM_MIN + u.audio * r.STT_MIN) / 60 +
    (u.characters * r.TTS_1K) / 1000 +
    (u.input * r.INPUT_1M + u.output * r.OUTPUT_1M) / 1e6
  );
}
export function clock(seconds: number) {
  return [Math.floor(seconds / 60), seconds % 60]
    .map((n) => String(n).padStart(2, "0"))
    .join(":");
}
export const scenarios = [
  {
    name: "Rental enquiry",
    lang: "English",
    code: "en-IN",
    detail: "Find a 2BHK in Tilakwadi under ₹18,000.",
    lines: [
      "Hello, I’m Dhvani from the My Ma Neh team. How can I help you?",
      "I'm looking for a two bedroom flat in Tilakwadi.",
      "Sure. What monthly rent would you be comfortable with?",
      "Up to eighteen thousand rupees.",
      "I found one match in Tilakwadi for seventeen thousand five hundred rupees a month. Would you like to visit?",
      "Could I come tomorrow?",
      "There are no open slots tomorrow. I can take a callback request for the team.",
    ],
  },
  {
    name: "Budget mismatch",
    lang: "Marathi",
    code: "mr-IN",
    detail: "Check for rentals below the available price.",
    lines: [
      "नमस्कार, मी माय मने टीममधून ध्वनी बोलतेय. मी तुमची कशी मदत करू?",
      "टिळकवाडीत दोन बेडरूमचा फ्लॅट हवा आहे.",
      "तुमचं महिन्याचं बजेट किती आहे?",
      "सोळा हजार रुपयांपर्यंत.",
      "या बजेटमध्ये सध्या फ्लॅट उपलब्ध नाही. दुसरा परिसर चालेल का?",
    ],
  },
  {
    name: "Property sale",
    lang: "Hindi",
    code: "hi-IN",
    detail: "Capture a seller’s ₹70 lakh asking price.",
    lines: [
      "नमस्ते, मैं माय मने की टीम से ध्वनि बोल रही हूँ। आपकी कैसे मदद करूँ?",
      "मैं अपना घर बेचना चाहता हूँ।",
      "आप किस कीमत पर बेचना चाहते हैं?",
      "सत्तर लाख रुपये।",
      "ठीक है, आपकी अपेक्षित कीमत सत्तर लाख रुपये है। घर किस इलाके में है?",
    ],
  },
  {
    name: "Language switch",
    lang: "Kannada + English",
    code: "kn-IN",
    detail: "Switch languages while keeping the original budget.",
    lines: [
      "ಹಲೋ, ಮೈ ಮನೆ ಟೀಮ್ ಇಂದ ಧ್ವನಿ ಮಾತಾಡ್ತಿದ್ದೀನಿ. ನಿಮಗೆ ಹೇಗೆ ಸಹಾಯ ಮಾಡಲಿ?",
      "ಟಿಳಕವಾಡಿ ಸೈಡ್ 2 BHK ಬೇಕಿತ್ತು. ಬಜೆಟ್ ಹದಿನೆಂಟು ಸಾವಿರ.",
      "ಅಲ್ಲಿ ಒಂದು 2 BHK ಇದೆ. ರೆಂಟ್ ಹದಿನೇಳು ಸಾವಿರದ ಐನೂರು.",
      "Can we continue in English?",
      "Of course. The two bedroom rental in Tilakwadi is within your budget.",
    ],
  },
];

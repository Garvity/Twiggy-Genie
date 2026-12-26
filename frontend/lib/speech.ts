/**
 * Pure speech text normalization and Indian English / Hinglish voice selection helpers.
 */

import type { VoiceLanguageHint } from "./types";

const HINGLISH_HINT_RE =
  /\b(mujhe|mera|meri|mere|kuch|kya|kaise|kahan|kitna|kitne|karo|kardo|kar\s+do|batao|dikhao|chahiye|pasand|nahi|haan|accha|achha|badhiya|theek|khana|teekha|mirch|kam|zyada|andar|yahi|mangao|hatao|rupaye|sasta)\b/i;

const AUDIO_MIME_CANDIDATES = [
  { mime: "audio/webm;codecs=opus", ext: "webm" },
  { mime: "audio/webm", ext: "webm" },
  { mime: "audio/mp4", ext: "mp4" },
  { mime: "audio/ogg;codecs=opus", ext: "ogg" },
  { mime: "audio/ogg", ext: "ogg" },
] as const;

export function pickRecorderMimeType(): { mimeType: string; extension: string } {
  if (typeof window === "undefined" || typeof MediaRecorder === "undefined") {
    return { mimeType: "", extension: "webm" };
  }
  for (const candidate of AUDIO_MIME_CANDIDATES) {
    if (
      typeof MediaRecorder.isTypeSupported === "function" &&
      MediaRecorder.isTypeSupported(candidate.mime)
    ) {
      return { mimeType: candidate.mime, extension: candidate.ext };
    }
  }
  return { mimeType: "", extension: "webm" };
}

export function extensionFromMimeType(mimeType: string, fallback = "webm"): string {
  const base = mimeType.split(";", 1)[0].trim().toLowerCase();
  if (base.includes("mp4") || base.includes("m4a") || base.includes("aac")) return "mp4";
  if (base.includes("ogg")) return "ogg";
  if (base.includes("wav")) return "wav";
  if (base.includes("mpeg") || base.includes("mp3")) return "mp3";
  if (base.includes("flac")) return "flac";
  if (base.includes("webm")) return "webm";
  return fallback;
}

export function detectTextLanguageHint(text: string): VoiceLanguageHint {
  if (!HINGLISH_HINT_RE.test(text)) return "en";
  if (/\b(order|cart|preview|restaurant|delivery|add|remove|spicy|mild|minutes|available|options)\b/i.test(text)) {
    return "mixed";
  }
  return "hinglish";
}

/**
 * Clean markdown replies into intelligible text for TTS so food names,
 * quantities, and INR prices are read naturally.
 */
export function normalizeTextForSpeech(raw: string): string {
  let text = raw.trim();
  if (!text) return "";

  // Drop code blocks & unwrap inline code.
  text = text.replace(/```[\s\S]*?```/g, " ");
  text = text.replace(/`([^`]+)`/g, "$1");

  // Unwrap markdown links: [label](url) -> label.
  text = text.replace(/\[([^\]]+)\]\([^)]+\)/g, "$1");

  // Expand INR currency: ₹1,250 -> 1250 rupees, ₹300 -> 300 rupees.
  text = text.replace(/₹\s*(\d+(?:,\d+)*(?:\.\d+)?)/g, (_m, amount: string) => {
    return `${amount.replace(/,/g, "")} rupees`;
  });

  // Expand quantity markers: "2 × Masala Dosa" / "2x Idli" -> "2 Masala Dosa".
  text = text.replace(/\b(\d+)\s*[×xX]\s+(?=[A-Za-z])/g, "$1 ");

  // Expand compact time units: "30m" / "25 min" -> "30 minutes".
  text = text.replace(/\b(\d+)\s*m\b/g, "$1 minutes");
  text = text.replace(/\b(\d+)\s*min\b/gi, "$1 minutes");

  // Strip table separators, markdown markers, and bullets into natural pauses.
  text = text.replace(/^\s*\|?[\s:-]+\|[\s|:-]*$/gm, " ");
  text = text.replace(/^\s*#{1,6}\s+/gm, "");
  text = text.replace(/^\s*[-*•]\s+/gm, "");
  text = text.replace(/[*_~>|]/g, " ");
  text = text.replace(/\n+/g, ". ");
  text = text.replace(/\s{2,}/g, " ");
  text = text.replace(/\.\s*\./g, ".");
  text = text.replace(/^\s*[.,;:]\s*/, "");

  return text.trim();
}

/**
 * Pick the best Indian English / Hinglish-compatible browser voice.
 * Roman-script Hinglish is generally pronounced clearest by en-IN neural/Google voices.
 */
export function pickPreferredVoice(
  voices: SpeechSynthesisVoice[],
  hint: VoiceLanguageHint = "en",
): SpeechSynthesisVoice | null {
  if (!voices.length) return null;

  const isNatural = (v: SpeechSynthesisVoice) =>
    /google|microsoft|natural|neural|rishi|veena|neerja|heera|ravi|prabhat|aditi/i.test(v.name);

  const byRank = (predicate: (v: SpeechSynthesisVoice) => boolean): SpeechSynthesisVoice | null => {
    const matches = voices.filter(predicate);
    if (!matches.length) return null;
    return matches.find(isNatural) ?? matches[0];
  };

  // Prefer Indian English first for English, mixed, and Roman-script Hinglish.
  const enIn = byRank((v) => v.lang.toLowerCase() === "en-in");
  if (enIn) return enIn;

  // For Hinglish/mixed, try Hindi voice if no en-IN voice is installed.
  if (hint === "hinglish" || hint === "mixed") {
    const hiIn = byRank((v) => v.lang.toLowerCase().startsWith("hi"));
    if (hiIn) return hiIn;
  }

  return (
    byRank((v) => v.lang.toLowerCase() === "en-gb") ??
    byRank((v) => v.lang.toLowerCase() === "en-us") ??
    byRank((v) => v.lang.toLowerCase().startsWith("en")) ??
    voices[0]
  );
}

export function formatRecordingTime(seconds: number): string {
  const mins = Math.floor(seconds / 60);
  const secs = seconds % 60;
  return `${mins}:${secs.toString().padStart(2, "0")}`;
}

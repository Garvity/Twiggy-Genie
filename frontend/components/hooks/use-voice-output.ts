"use client";

import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";
import { api } from "@/lib/api";
import {
  detectTextLanguageHint,
  normalizeTextForSpeech,
  pickPreferredVoice,
} from "@/lib/speech";

export type VoiceOutputStatus = "idle" | "loading" | "playing" | "paused";

const AUTO_PLAY_STORAGE_KEY = "twiggy_genie_autoplay_tts";
const PREFER_SERVER_TTS = process.env.NEXT_PUBLIC_VOICE_TTS_MODE === "server";

const autoPlayListeners = new Set<() => void>();

function subscribeAutoPlay(callback: () => void): () => void {
  autoPlayListeners.add(callback);
  return () => {
    autoPlayListeners.delete(callback);
  };
}

function getAutoPlaySnapshot(): boolean {
  if (typeof window === "undefined") return false;
  try {
    return window.localStorage.getItem(AUTO_PLAY_STORAGE_KEY) === "1";
  } catch {
    return false;
  }
}

function getAutoPlayServerSnapshot(): boolean {
  return false;
}

export function useVoiceOutput() {
  const [activeMessageId, setActiveMessageId] = useState<string | null>(null);
  const [status, setStatus] = useState<VoiceOutputStatus>("idle");
  const [errorMessageId, setErrorMessageId] = useState<string | null>(null);
  const [errorText, setErrorText] = useState<string | null>(null);
  const autoPlay = useSyncExternalStore(
    subscribeAutoPlay,
    getAutoPlaySnapshot,
    getAutoPlayServerSnapshot,
  );

  const audioRef = useRef<HTMLAudioElement | null>(null);
  const objectUrlRef = useRef<string | null>(null);
  const activeModeRef = useRef<"none" | "browser" | "server">("none");
  const activeIdRef = useRef<string | null>(null);
  const playSeqRef = useRef(0);

  const cleanupServerAudio = useCallback(() => {
    if (audioRef.current) {
      audioRef.current.onended = null;
      audioRef.current.onerror = null;
      audioRef.current.pause();
      audioRef.current.src = "";
      audioRef.current = null;
    }
    if (objectUrlRef.current) {
      URL.revokeObjectURL(objectUrlRef.current);
      objectUrlRef.current = null;
    }
  }, []);

  const stop = useCallback(() => {
    playSeqRef.current += 1;
    cleanupServerAudio();
    if (typeof window !== "undefined" && "speechSynthesis" in window) {
      try {
        window.speechSynthesis.cancel();
      } catch {
        // Ignore browser synthesis cancel errors.
      }
    }
    activeModeRef.current = "none";
    activeIdRef.current = null;
    setActiveMessageId(null);
    setStatus("idle");
  }, [cleanupServerAudio]);

  useEffect(() => {
    return () => {
      playSeqRef.current += 1;
      cleanupServerAudio();
      if (typeof window !== "undefined" && "speechSynthesis" in window) {
        try {
          window.speechSynthesis.cancel();
        } catch {
          // ignore
        }
      }
    };
  }, [cleanupServerAudio]);

  const setAutoPlay = useCallback((next: boolean) => {
    if (typeof window === "undefined") return;
    try {
      window.localStorage.setItem(AUTO_PLAY_STORAGE_KEY, next ? "1" : "0");
    } catch {
      // ignore storage errors
    }
    autoPlayListeners.forEach((listener) => listener());
  }, []);

  const playWithBrowser = useCallback(
    (messageId: string, spokenText: string, seq: number) => {
      if (typeof window === "undefined" || !("speechSynthesis" in window)) {
        if (seq !== playSeqRef.current) return;
        setActiveMessageId(null);
        activeIdRef.current = null;
        setStatus("idle");
        setErrorMessageId(messageId);
        setErrorText("Voice playback is not supported in this browser.");
        return;
      }

      const synth = window.speechSynthesis;
      try {
        synth.cancel();
      } catch {
        // ignore
      }

      const hint = detectTextLanguageHint(spokenText);
      const utterance = new SpeechSynthesisUtterance(spokenText);
      utterance.rate = 0.98;
      utterance.pitch = 1.0;

      const assignVoice = () => {
        const voices = synth.getVoices();
        const chosen = pickPreferredVoice(voices, hint);
        if (chosen) {
          utterance.voice = chosen;
          utterance.lang = chosen.lang;
        } else {
          utterance.lang = "en-IN";
        }
      };

      assignVoice();
      if (!utterance.voice && typeof synth.addEventListener === "function") {
        // Some browsers populate voices lazily after first call.
        const handleVoices = () => {
          assignVoice();
        };
        synth.addEventListener("voiceschanged", handleVoices, { once: true });
      }

      utterance.onstart = () => {
        if (seq !== playSeqRef.current) return;
        activeModeRef.current = "browser";
        activeIdRef.current = messageId;
        setActiveMessageId(messageId);
        setStatus("playing");
        setErrorMessageId(null);
        setErrorText(null);
      };

      utterance.onpause = () => {
        if (seq !== playSeqRef.current) return;
        setStatus("paused");
      };

      utterance.onresume = () => {
        if (seq !== playSeqRef.current) return;
        setStatus("playing");
      };

      utterance.onend = () => {
        if (seq !== playSeqRef.current) return;
        activeModeRef.current = "none";
        activeIdRef.current = null;
        setActiveMessageId(null);
        setStatus("idle");
      };

      utterance.onerror = (event) => {
        if (seq !== playSeqRef.current) return;
        // 'canceled'/'interrupted' happen normally when user stops or switches messages.
        if (event.error === "canceled" || event.error === "interrupted") return;
        activeModeRef.current = "none";
        activeIdRef.current = null;
        setActiveMessageId(null);
        setStatus("idle");
        setErrorMessageId(messageId);
        setErrorText("Could not play audio for this message.");
      };

      activeModeRef.current = "browser";
      activeIdRef.current = messageId;
      setActiveMessageId(messageId);
      setStatus("playing");
      try {
        synth.speak(utterance);
      } catch {
        activeModeRef.current = "none";
        activeIdRef.current = null;
        setActiveMessageId(null);
        setStatus("idle");
        setErrorMessageId(messageId);
        setErrorText("Could not play audio for this message.");
      }
    },
    [],
  );

  const play = useCallback(
    async (messageId: string, rawText: string) => {
      const spokenText = normalizeTextForSpeech(rawText);
      if (!spokenText) {
        setErrorMessageId(messageId);
        setErrorText("Nothing speakable in this message.");
        return;
      }

      // Always stop previous playback before starting a new message.
      stop();
      setErrorMessageId(null);
      setErrorText(null);

      const seq = playSeqRef.current;

      if (PREFER_SERVER_TTS) {
        setActiveMessageId(messageId);
        activeIdRef.current = messageId;
        setStatus("loading");
        try {
          const hint = detectTextLanguageHint(spokenText);
          const blob = await api.synthesizeSpeech(spokenText, hint);
          if (seq !== playSeqRef.current) return;
          const url = URL.createObjectURL(blob);
          objectUrlRef.current = url;
          const audio = new Audio(url);
          audioRef.current = audio;

          audio.onended = () => {
            if (seq !== playSeqRef.current) return;
            cleanupServerAudio();
            activeModeRef.current = "none";
            activeIdRef.current = null;
            setActiveMessageId(null);
            setStatus("idle");
          };
          audio.onerror = () => {
            if (seq !== playSeqRef.current) return;
            cleanupServerAudio();
            playWithBrowser(messageId, spokenText, seq);
          };

          await audio.play();
          if (seq !== playSeqRef.current) {
            cleanupServerAudio();
            return;
          }
          activeModeRef.current = "server";
          setStatus("playing");
          return;
        } catch {
          if (seq !== playSeqRef.current) return;
          cleanupServerAudio();
          // Seamlessly fall back to browser speech synthesis.
          playWithBrowser(messageId, spokenText, seq);
          return;
        }
      }

      playWithBrowser(messageId, spokenText, seq);
    },
    [cleanupServerAudio, playWithBrowser, stop],
  );

  const pause = useCallback(() => {
    if (!activeIdRef.current) return;
    if (activeModeRef.current === "server" && audioRef.current) {
      audioRef.current.pause();
      setStatus("paused");
    } else if (
      activeModeRef.current === "browser" &&
      typeof window !== "undefined" &&
      "speechSynthesis" in window
    ) {
      try {
        window.speechSynthesis.pause();
        setStatus("paused");
      } catch {
        // ignore
      }
    }
  }, []);

  const resume = useCallback(() => {
    if (!activeIdRef.current) return;
    if (activeModeRef.current === "server" && audioRef.current) {
      void audioRef.current
        .play()
        .then(() => setStatus("playing"))
        .catch(() => {
          setErrorMessageId(activeIdRef.current);
          setErrorText("Could not resume audio playback.");
          stop();
        });
    } else if (
      activeModeRef.current === "browser" &&
      typeof window !== "undefined" &&
      "speechSynthesis" in window
    ) {
      try {
        window.speechSynthesis.resume();
        setStatus("playing");
      } catch {
        // ignore
      }
    }
  }, [stop]);

  const toggleMessage = useCallback(
    (messageId: string, rawText: string) => {
      if (activeIdRef.current === messageId) {
        if (status === "playing") {
          pause();
          return;
        }
        if (status === "paused") {
          resume();
          return;
        }
        if (status === "loading") {
          stop();
          return;
        }
      }
      void play(messageId, rawText);
    },
    [pause, play, resume, status, stop],
  );

  return {
    activeMessageId,
    status,
    errorMessageId,
    errorText,
    autoPlay,
    setAutoPlay,
    play,
    pause,
    resume,
    stop,
    toggleMessage,
  };
}

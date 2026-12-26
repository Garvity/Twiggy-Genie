"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";
import { isApiError } from "@/lib/errors";
import { extensionFromMimeType, pickRecorderMimeType } from "@/lib/speech";
import type { TranscribeResponse } from "@/lib/types";

export type VoiceInputState = "idle" | "recording" | "processing" | "error";

const MAX_RECORDING_SECONDS = 60;

interface UseVoiceInputOptions {
  onTranscript: (result: TranscribeResponse) => void;
  onBeforeRecord?: () => void;
}

function getMicrophoneErrorMessage(err: unknown): string {
  if (err instanceof DOMException) {
    if (err.name === "NotAllowedError" || err.name === "PermissionDeniedError") {
      return "Microphone access was denied. Please allow mic permissions in your browser settings and try again.";
    }
    if (err.name === "NotFoundError" || err.name === "DevicesNotFoundError") {
      return "No microphone was found on this device. Please connect a mic or type your message.";
    }
    if (err.name === "NotReadableError" || err.name === "TrackStartError") {
      return "Your microphone is busy in another app. Close it and try again.";
    }
    if (err.name === "SecurityError") {
      return "Voice input requires a secure HTTPS or localhost connection.";
    }
  }
  return "Could not access your microphone. Please check permissions or type your message.";
}

export function useVoiceInput({ onTranscript, onBeforeRecord }: UseVoiceInputOptions) {
  const [state, setState] = useState<VoiceInputState>("idle");
  const [error, setError] = useState<string | null>(null);
  const [elapsedSeconds, setElapsedSeconds] = useState(0);

  const recorderRef = useRef<MediaRecorder | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const timerRef = useRef<number | null>(null);
  const cancelledRef = useRef(false);
  const mimeRef = useRef<{ mimeType: string; extension: string }>({
    mimeType: "audio/webm",
    extension: "webm",
  });
  const onTranscriptRef = useRef(onTranscript);
  const onBeforeRecordRef = useRef(onBeforeRecord);

  useEffect(() => {
    onTranscriptRef.current = onTranscript;
    onBeforeRecordRef.current = onBeforeRecord;
  }, [onTranscript, onBeforeRecord]);

  const stopTimer = useCallback(() => {
    if (timerRef.current !== null) {
      window.clearInterval(timerRef.current);
      timerRef.current = null;
    }
  }, []);

  const releaseStream = useCallback(() => {
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((track) => track.stop());
      streamRef.current = null;
    }
  }, []);

  const cleanupMedia = useCallback(() => {
    stopTimer();
    releaseStream();
    recorderRef.current = null;
    chunksRef.current = [];
  }, [releaseStream, stopTimer]);

  useEffect(() => {
    return () => {
      cancelledRef.current = true;
      if (recorderRef.current && recorderRef.current.state !== "inactive") {
        try {
          recorderRef.current.stop();
        } catch {
          // Ignore teardown errors
        }
      }
      cleanupMedia();
    };
  }, [cleanupMedia]);

  const stopRecording = useCallback(() => {
    stopTimer();
    const recorder = recorderRef.current;
    if (recorder && recorder.state !== "inactive") {
      try {
        if (recorder.state === "recording" && typeof recorder.requestData === "function") {
          recorder.requestData();
        }
        recorder.stop();
      } catch {
        cleanupMedia();
        setState("idle");
      }
    }
  }, [cleanupMedia, stopTimer]);

  const cancelRecording = useCallback(() => {
    cancelledRef.current = true;
    stopTimer();
    const recorder = recorderRef.current;
    if (recorder && recorder.state !== "inactive") {
      try {
        recorder.stop();
      } catch {
        // ignore
      }
    }
    cleanupMedia();
    setElapsedSeconds(0);
    setError(null);
    setState("idle");
  }, [cleanupMedia, stopTimer]);

  const clearError = useCallback(() => {
    setError(null);
    setState((prev) => (prev === "error" ? "idle" : prev));
  }, []);

  const startRecording = useCallback(async () => {
    if (state === "recording" || state === "processing") return;
    setError(null);
    cancelledRef.current = false;

    if (
      typeof window === "undefined" ||
      typeof navigator === "undefined" ||
      !navigator.mediaDevices?.getUserMedia ||
      typeof MediaRecorder === "undefined"
    ) {
      setError(
        "Voice recording is not supported in this browser. Please use Chrome, Edge, Safari, or type your message.",
      );
      setState("error");
      return;
    }

    onBeforeRecordRef.current?.();

    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
      });
    } catch (err) {
      setError(getMicrophoneErrorMessage(err));
      setState("error");
      return;
    }

    if (cancelledRef.current) {
      stream.getTracks().forEach((track) => track.stop());
      return;
    }

    const chosen = pickRecorderMimeType();
    mimeRef.current = chosen;
    streamRef.current = stream;
    chunksRef.current = [];

    let recorder: MediaRecorder;
    try {
      recorder = chosen.mimeType
        ? new MediaRecorder(stream, { mimeType: chosen.mimeType })
        : new MediaRecorder(stream);
    } catch {
      releaseStream();
      setError("Could not start audio recording on this device. Please type your message.");
      setState("error");
      return;
    }

    recorderRef.current = recorder;

    recorder.ondataavailable = (event: BlobEvent) => {
      if (event.data && event.data.size > 0) {
        chunksRef.current.push(event.data);
      }
    };

    recorder.onerror = () => {
      if (cancelledRef.current) return;
      cleanupMedia();
      setError("Audio recording interrupted. Please try again.");
      setState("error");
    };

    recorder.onstop = () => {
      const wasCancelled = cancelledRef.current;
      const recordedChunks = chunksRef.current;
      const effectiveMime = recorder.mimeType || chosen.mimeType || "audio/webm";
      const extension = extensionFromMimeType(effectiveMime, chosen.extension || "webm");
      cleanupMedia();

      if (wasCancelled) {
        setState("idle");
        return;
      }

      const blob = new Blob(recordedChunks, { type: effectiveMime });
      if (blob.size < 256) {
        setError("Recording was too short or empty. Please speak clearly and try again.");
        setState("error");
        return;
      }

      setState("processing");
      void api
        .transcribeAudio(blob, `voice.${extension}`)
        .then((result) => {
          if (cancelledRef.current) return;
          const text = result.text.trim();
          if (!text) {
            setError("Could not hear anything clearly. Please try speaking again.");
            setState("error");
            return;
          }
          setError(null);
          setState("idle");
          onTranscriptRef.current({ ...result, text });
        })
        .catch((err: unknown) => {
          if (cancelledRef.current) return;
          setError(
            isApiError(err)
              ? err.message
              : "Could not transcribe audio right now. Please try again or type your message.",
          );
          setState("error");
        });
    };

    setElapsedSeconds(0);
    setState("recording");
    recorder.start(250);

    const startedAt = Date.now();
    timerRef.current = window.setInterval(() => {
      const secs = Math.floor((Date.now() - startedAt) / 1000);
      setElapsedSeconds(secs);
      if (secs >= MAX_RECORDING_SECONDS) {
        stopRecording();
      }
    }, 500);
  }, [cleanupMedia, releaseStream, state, stopRecording]);

  return {
    state,
    isRecording: state === "recording",
    isProcessing: state === "processing",
    elapsedSeconds,
    maxSeconds: MAX_RECORDING_SECONDS,
    error,
    startRecording,
    stopRecording,
    cancelRecording,
    clearError,
  };
}

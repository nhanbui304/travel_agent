import { useSyncExternalStore } from "react";

// Short sounds made in the browser, so there are no files to load. Off until someone asks for them.
const KEY = "sound";
const listeners = new Set<() => void>();
let on: boolean | null = null;
let audio: AudioContext | null = null;

function isOn(): boolean {
  if (on === null) {
    try {
      on = localStorage.getItem(KEY) === "1";
    } catch {
      on = false;
    }
  }
  return on;
}

/** Every sound here follows a click, a key or a drag, so the browser allows it to start. */
function context(): AudioContext | null {
  if (!isOn()) return null;
  audio ??= new AudioContext();
  if (audio.state === "suspended") audio.resume();
  return audio;
}

export function toggleSound(): void {
  on = !isOn();
  try {
    localStorage.setItem(KEY, on ? "1" : "0");
  } catch {
    // It still works until the page is closed.
  }
  listeners.forEach((listener) => listener());
  if (on) pops(3);
  else audio?.suspend();
}

const subscribe = (listener: () => void) => {
  listeners.add(listener);
  return () => void listeners.delete(listener);
};
export const useSound = () => useSyncExternalStore(subscribe, isOn, () => false);

function tone(from: number, to: number, seconds: number, volume: number, wait = 0) {
  const ctx = context();
  if (!ctx) return;
  const start = ctx.currentTime + wait;
  const oscillator = ctx.createOscillator();
  const gain = ctx.createGain();
  oscillator.type = "triangle";
  oscillator.frequency.setValueAtTime(from, start);
  oscillator.frequency.exponentialRampToValueAtTime(to, start + seconds);
  gain.gain.value = 0;
  gain.gain.setValueAtTime(0.0001, start);
  gain.gain.exponentialRampToValueAtTime(volume, start + 0.006);
  gain.gain.exponentialRampToValueAtTime(0.0001, start + seconds);
  oscillator.connect(gain).connect(ctx.destination);
  oscillator.start(start);
  oscillator.stop(start + seconds + 0.02);
}

let wind: AudioBufferSourceNode | null = null;

/** Soft wind while the camera flies. Returns what stops it early. */
export function whoosh(seconds: number): () => void {
  const ctx = context();
  if (!ctx) return () => {};
  wind?.stop();
  const start = ctx.currentTime;
  const buffer = ctx.createBuffer(1, Math.ceil(ctx.sampleRate * seconds), ctx.sampleRate);
  const samples = buffer.getChannelData(0);
  for (let index = 0; index < samples.length; index++) samples[index] = Math.random() * 2 - 1;
  const source = ctx.createBufferSource();
  const filter = ctx.createBiquadFilter();
  const gain = ctx.createGain();
  source.buffer = buffer;
  filter.type = "bandpass";
  filter.Q.value = 0.8;
  filter.frequency.setValueAtTime(220, start);
  filter.frequency.exponentialRampToValueAtTime(1100, start + seconds * 0.55);
  filter.frequency.exponentialRampToValueAtTime(260, start + seconds);
  gain.gain.setValueAtTime(0.0001, start);
  gain.gain.exponentialRampToValueAtTime(0.16, start + seconds * 0.5);
  gain.gain.exponentialRampToValueAtTime(0.0001, start + seconds);
  source.connect(filter).connect(gain).connect(ctx.destination);
  source.start(start);
  wind = source;
  return () => source.stop();
}

/** One click for each pin that comes up. */
export function pops(count: number): void {
  for (let index = 0; index < Math.min(count, 8); index++) {
    tone(420 + index * 45, 300 + index * 45, 0.09, 0.09, index * 0.055);
  }
}

export const liftSound = () => tone(300, 520, 0.08, 0.12);
export function dropSound(): void {
  tone(190, 70, 0.16, 0.32);
  tone(900, 500, 0.03, 0.06);
}

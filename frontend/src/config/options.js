/** Shared user-facing choices, mode labels and consent text. */
export const ADMIN_MODES = [
  { key: 'focus', name: 'Focus', icon: 'desk', detail: 'Deep work', legacy: 'Arbeitsraum' },
  { key: 'work', name: 'Work', icon: 'desk', detail: 'Working' },
  { key: 'privacy', name: 'Privacy', icon: 'shield', detail: 'Sound masking' },
  { key: 'sleep', name: 'Sleep', icon: 'moon', detail: 'Relax', legacy: 'Schlafmodus' },
  { key: 'custom', name: 'Custom', icon: 'user', detail: 'Personal', legacy: 'Individuell' },
];
export const PRESETS = [
  { key: 'street', title: 'Highway', icon: 'car' },
  { key: 'construction', title: 'Construction', icon: 'hammer' },
  { key: 'train', title: 'Train', icon: 'train' },
  { key: 'aircraft', title: 'Aircraft', icon: 'volume' },
  { key: 'ventilation', title: 'Ventilation', icon: 'volume' },
  { key: 'rain', title: 'Rain', icon: 'cloud' },
  { key: 'wind', title: 'Wind', icon: 'wind' },
  { key: 'bass_test', title: 'Multi-tone 50–400 Hz', icon: 'volume' },
  { key: 'tone_100', title: '100 Hz sine', icon: 'volume' },
];

export const DEFAULT_AUDIO = { running: false, volume: 25, preset: 'street', anc_enabled: false, error: null };
export const DEFAULT_CONFIG = {
  anc_enabled: false, offset_ms: 0, filter_hz: 1600,
  anc_level_db: -6, swap_channels: false, strength: 70,
};

export const SOUND_OPTIONS = [
  ['off', 'Off'], ['brown', 'Brown noise'], ['pink', 'Pink noise'],
  ['white', 'White noise'], ['green', 'Green noise'], ['tone', 'Tone'], ['mp3', 'Uploaded MP3'],
];
export const modeByKey = key => ADMIN_MODES.find(m => m.key === key) || ADMIN_MODES[0];

export const USER_MODES = [
  ['custom', 'Custom', 'Administrator-configured sound and anti-noise', 'sparkles'],
  ['work', 'Work', 'Brown or pink noise · Pomodoro', 'desk'],
  ['focus', 'Focus', 'Brown or green noise · Pomodoro', 'status'],
  ['privacy', 'Privacy', 'White or pink noise · sound masking', 'shield'],
  ['sleep', 'Sleep', 'Pink or brown noise · fade-out', 'moon'],
  ['smart', 'Smart', 'Internal microphone ANC · adaptive', 'circle'],
];
export const CONSENT = {
  automatic: {
    title: 'Automatic ANC — Prototype', version: 'automatic-anc-prototype-v1',
    body: 'Smart uses the internal AuraBubble microphone to estimate a bounded reference anti-signal for stable low-frequency sound. Reliable acoustic cancellation at the listening position has not been verified.',
  },
  privacy: {
    title: 'Privacy Mode — Important Notice', version: 'privacy-sound-masking-v1',
    body: 'Privacy Mode uses sound masking to make conversations less noticeable to others. It does not guarantee speech confidentiality or prevent conversations from being overheard or recorded.',
  },
};

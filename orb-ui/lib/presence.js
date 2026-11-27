// Proactive presence — Batch G, v3 #14.
// Pure logic (no DOM, no camera): the orb page feeds it face-presence
// events (from useFacePresence) and it decides when to wake the orb and
// show the day's brief automatically.
//   * Morning window (default 06:00–10:00, Cairo time): a face present
//     continuously for `sustainMs` (default 3 s) wakes the orb and fires
//     onMorningBrief() once per day.
//   * Night (default 22:00–06:00): fires onNightDim() once per evening
//     so the orb page can dim itself.
//   * Outside the morning window, presence only wakes the orb
//     (onWake) — it never auto-shows the brief.
// State is kept in-memory per page load; the "already shown today" flag
// uses localStorage so a page reload at 08:00 does not re-fire the brief.
// Nothing here touches the network or the camera.
export const DEFAULT_MORNING_START = 6; // 06:00
export const DEFAULT_MORNING_END = 10; // 10:00
export const DEFAULT_NIGHT_HOUR = 22; // 22:00
export const DEFAULT_SUSTAIN_MS = 3000;

function todayKey(now) {
  return `zaky-brief-shown-${now.getFullYear()}-${now.getMonth() + 1}-${now.getDate()}`;
}

export function createPresenceWatcher({
  onMorningBrief = () => {},
  onWake = () => {},
  onNightDim = () => {},
  morningStart = DEFAULT_MORNING_START,
  morningEnd = DEFAULT_MORNING_END,
  nightHour = DEFAULT_NIGHT_HOUR,
  sustainMs = DEFAULT_SUSTAIN_MS,
  nowFn = () => new Date(),
  storage = typeof localStorage !== 'undefined' ? localStorage : null,
} = {}) {
  let presentSince = null;
  let briefShownToday = false;
  let nightDimmed = false;
  try {
    briefShownToday = storage ? storage.getItem(todayKey(nowFn())) === '1' : false;
  } catch {}

  function inMorning(now) {
    const h = now.getHours();
    return h >= morningStart && h < morningEnd;
  }
  function isNight(now) {
    const h = now.getHours();
    return h >= nightHour || h < morningStart;
  }

  return {
    // Call on every presence sample: present=true while a face is seen.
    // Returns 'brief' | 'wake' | 'dim' | 'idle' so the caller can log it.
    sample(present) {
      const now = nowFn();
      if (!present) {
        presentSince = null;
        return 'idle';
      }
      if (presentSince === null) presentSince = now.getTime();
      if (isNight(now) && !nightDimmed) {
        nightDimmed = true;
        try { onNightDim(); } catch {}
        return 'dim';
      }
      const sustained = now.getTime() - presentSince >= sustainMs;
      if (!sustained) return 'idle';
      if (inMorning(now) && !briefShownToday) {
        briefShownToday = true;
        try { storage && storage.setItem(todayKey(now), '1'); } catch {}
        try { onMorningBrief(); } catch {}
        return 'brief';
      }
      try { onWake(); } catch {}
      return 'wake';
    },
    resetDay() {
      briefShownToday = false;
      nightDimmed = false;
      presentSince = null;
    },
  };
}

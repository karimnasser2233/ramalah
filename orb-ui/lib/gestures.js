// Gesture vocabulary — Batch G, v3 #13 (browser side).
// The Python side (gestures/gesture_control.py, MediaPipe Hands) emits
// gesture names; this module maps each gesture to an orb action and is
// the single source of truth the dashboard configures (GET/POST
// /api/gestures). The orb page listens for the `zaky-gesture` CustomEvent
// this dispatcher fires — see the dashboard patch spec in the Batch G
// report for the wiring.
//
// Vocabulary (v3 had 6; this adds 6 more):
//   open_palm  -> WAKE            (wake the orb / start listening)
//   wave       -> WAKE
//   pinch      -> CONFIRM         (confirm / click the focused item)
//   fist       -> STOP            (cancel current action)
//   point      -> NEXT            (advance / point at UI item)
//   peace      -> NEXT            (bonus alias)
//   thumbs_up  -> VOLUME_UP       (NEW — raise speaker volume one step)
//   thumbs_down-> VOLUME_DOWN     (NEW — lower speaker volume one step)
//   swipe_left -> SCROLL_NEXT     (NEW — next card / scroll down)
//   swipe_right-> SCROLL_PREV     (NEW — previous card / scroll up)
//   flat_hand  -> MUTE            (NEW — mute/unmute the voice loop)
//   ok_sign    -> SCREENSHOT      (NEW — take a screenshot via /api/control)
//   rock_on    -> SHOW_DASHBOARD  (NEW — open the dashboard in a new tab)
// The last four are NEW gestures: the Python classifier has patch specs
// (Batch G report) for thumbs_up/thumbs_down/swipe/flat_hand/ok/rock_on.
// Until that patch lands, those gestures report "not-implemented" here
// instead of firing — the map below is the contract, not a promise.
// Per-app maps (v3 #13): the same gesture can mean something else in
// the browser — e.g. swipe_left changes tab. `maps.browser` overrides
// the default map when `app === 'browser'`.
export const DEFAULT_GESTURE_MAP = {
  open_palm: 'WAKE',
  wave: 'WAKE',
  pinch: 'CONFIRM',
  fist: 'STOP',
  point: 'NEXT',
  peace: 'NEXT',
  thumbs_up: 'VOLUME_UP',
  thumbs_down: 'VOLUME_DOWN',
  swipe_left: 'SCROLL_NEXT',
  swipe_right: 'SCROLL_PREV',
  flat_hand: 'MUTE',
  ok_sign: 'SCREENSHOT',
  rock_on: 'SHOW_DASHBOARD',
};

// Gestures the Python classifier does NOT emit yet (see header).
export const NOT_IMPLEMENTED_YET = ['thumbs_up', 'thumbs_down', 'swipe_left', 'swipe_right', 'flat_hand', 'ok_sign', 'rock_on'];

export const APP_MAPS = {
  browser: { swipe_left: 'NEXT_TAB', swipe_right: 'PREV_TAB', point: 'NEXT_TAB' },
};

export function resolveAction(gesture, app = 'orb', customMap = null) {
  const map = { ...DEFAULT_GESTURE_MAP, ...(customMap || {}) };
  const appOverride = (APP_MAPS[app] || {})[gesture];
  if (appOverride) return { action: appOverride, app };
  const action = map[gesture];
  if (!action) return { action: null, unknown: true };
  if (NOT_IMPLEMENTED_YET.includes(gesture) && !customMap) {
    return { action, notImplemented: true };
  }
  return { action };
}

// Dispatch a recognised gesture: resolves the action and fires a
// `zaky-gesture` CustomEvent {gesture, action, app} on window so the
// orb page (or any listener) can act. Returns the resolution.
export function dispatchGesture(gesture, app = 'orb', customMap = null) {
  const res = resolveAction(gesture, app, customMap);
  if (typeof window !== 'undefined' && res.action) {
    window.dispatchEvent(new CustomEvent('zaky-gesture', {
      detail: { gesture, action: res.action, app, notImplemented: !!res.notImplemented },
    }));
  }
  return res;
}

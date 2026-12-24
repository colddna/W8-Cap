import loglevel from "loglevel";

const LEVELS = ["debug", "info", "warn", "error", "silent"];
const DEFAULT_LEVEL = "info";

const configured = (import.meta.env.VITE_LOG_LEVEL ?? DEFAULT_LEVEL).toLowerCase();
const activeLevel = LEVELS.includes(configured) ? configured : DEFAULT_LEVEL;
loglevel.setLevel(activeLevel, false); // false: don't persist the level to localStorage

// One structured line per entry: {"ts", "level", "event", "details"} as JSON.
function emit(level, event, details = {}) {
  loglevel[level](JSON.stringify({ ts: new Date().toISOString(), level, event, details }));
}

export const log = {
  debug: (event, details) => emit("debug", event, details),
  info: (event, details) => emit("info", event, details),
  warn: (event, details) => emit("warn", event, details),
  error: (event, details) => emit("error", event, details),
};

if (activeLevel !== configured) {
  log.warn("log.invalid_level", { configured, using: activeLevel });
}

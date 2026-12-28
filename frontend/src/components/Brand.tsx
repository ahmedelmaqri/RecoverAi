import { useSyncExternalStore } from "react";

const paths = {
  forest: "M10 2h4v4h-4z M12 6v4H5v4 M12 10h7v4 M3 14h4v4H3z M17 14h4v4h-4z M12 10v8 M10 18h4v4h-4z",
  download: "M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5",
  settings: "M3 6h3m4 0h11M3 18h11m4 0h3M8 4a2 2 0 1 0 0 4 2 2 0 1 0 0-4M16 16a2 2 0 1 0 0 4 2 2 0 1 0 0-4M3 12h7m4 0h7M12 10a2 2 0 1 0 0 4 2 2 0 1 0 0-4",
  users: "M15 21v-2a5 5 0 0 0-5-5H7a5 5 0 0 0-5 5v2 M12 7a3.5 3.5 0 1 1-7 0 3.5 3.5 0 1 1 7 0 M16 4a3.5 3.5 0 0 1 0 6.5 M17 14a5 5 0 0 1 5 5v2",
  more: "M12 5h.01M12 12h.01M12 19h.01 M12.8 5a.8.8 0 1 1-1.6 0 .8.8 0 1 1 1.6 0 M12.8 12a.8.8 0 1 1-1.6 0 .8.8 0 1 1 1.6 0 M12.8 19a.8.8 0 1 1-1.6 0 .8.8 0 1 1 1.6 0",
  edit: "M14 6l4 4M4 16 17 3l4 4L8 20l-5 1z",
  trash: "M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15M10 10v7m4-7v7",
  terminal: "M3 4h18v16H3z M7 9l3 3-3 3 M13 15h4",
  search: "M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0z M15 15l6 6",
  pause: "M8 5v14M16 5v14",
  play: "M6 4l13 8-13 8z",
  bell: "M18 9a6 6 0 1 0-12 0c0 5-2 6-2 8h16c0-2-2-3-2-8M10 20a2.5 2.5 0 0 0 4 0",
  check: "M4 12l5 5L20 6",
  message: "M4 4h16v12H9l-5 4V4z M8 8h8M8 12h5",
  map: "M9 3h6v5H9z M12 8v4M5 16v-4h14v4M2 16h6v5H2z M16 16h6v5h-6z",
  database: "M3 6a9 3.5 0 1 0 18 0 9 3.5 0 1 0-18 0v12a9 3.5 0 0 0 18 0V6 M3 12a9 3.5 0 0 0 18 0",
  server: "M3 3h18v7H3z M3 14h18v7H3z M7 6.5h1m-1 11h1",
  plus: "M5 12h14M12 5v14",
  minus: "M5 12h14",
  fit: "M4 9V4h5m6 0h5v5m0 6v5h-5m-6 0H4v-5",
  move: "M12 2v20M2 12h20M9 5l3-3 3 3M9 19l3 3 3-3M5 9l-3 3 3 3M19 9l3 3-3 3",
  home: "M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z",
  incident: "M10.3 4a2 2 0 0 1 3.4 0l8 14a2 2 0 0 1-1.7 3H4a2 2 0 0 1-1.7-3z M12 9v4m0 4h.01",
  approval: "M12 2 3.5 5v6c0 5 3.5 9 8.5 11 5-2 8.5-6 8.5-11V5z M8.5 12l2.5 2.5 4.5-5",
  layers: "m12 3 10 5-10 5L2 8z M2 12l10 5 10-5 M2 16l10 5 10-5",
  lab: "M8 3h8m-6 0v7L4 19a1.4 1.4 0 0 0 1.2 2h13.6a1.4 1.4 0 0 0 1.2-2l-6-9V3 M8 14h8",
  chart: "M3 3v18h18 M8 16v-5m5 5V5m5 11V8",
  audit: "M9 4H6a2 2 0 0 0-2 2v14c0 1 .9 2 2 2h12a2 2 0 0 0 2-2V6a2 2 0 0 0-2-2h-3 M9 2h6v5H9z M8 12h8m-8 5h6",
  logout: "M10 3H5a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h5 M9 12h12m-5-5 5 5-5 5",
  moon: "M21 13A9 9 0 1 1 11 3a7 7 0 0 0 10 10Z",
  sun: "M17 12a5 5 0 1 1-10 0 5 5 0 0 1 10 0M12 1v2m0 18v2M1 12h2m18 0h2M4 4l2 2m12 12 2 2M4 20l2-2M18 6l2-2",
  box: "m12 2 9 5v10l-9 5-9-5V7z M3 7l9 5 9-5m-9 5v10M7.5 4.5l9 5",
  refresh: "M20 10a8 8 0 0 0-14-4L3.5 9M3 4v5h5m-4 5a8 8 0 0 0 14 4l2.5-3M21 20v-5h-5",
  pulse: "M2 12h5l3-9 4 18 3-9h5",
  arrow: "M4 12h16m-6-6 6 6-6 6",
  menu: "M3 5h18M3 12h18M3 19h18",
  close: "M5 5l14 14M19 5 5 19",
  mail: "M4 4.5h16a2 2 0 0 1 2 2v11a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2v-11a2 2 0 0 1 2-2 M3 6l9 7 9-7",
  lock: "M5 10h14v11H5z M8 10V7a4 4 0 0 1 8 0v3 M12 15v2",
  eye: "M2 12s3-7 10-7 10 7 10 7-3 7-10 7S2 12 2 12z M15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0",
  hidden: "M3 3l18 18M9 5.5q9-2 13 6.5l-2.5 3.5M6 7q-2 2-4 5 6 10 15 6M9 10q-1 6 5 5",
  wrench: "M21 6.5l-4.5 4.6-3.6-3.6L17.5 3A6 6 0 0 0 10 10.6L3 17.7A2.3 2.3 0 0 0 6.3 21l7.1-7A6 6 0 0 0 21 6.5Z",
};
export type IconName = keyof typeof paths;

export function Icon({ name, size = 19 }: { name: IconName; size?: number }) {
  return <svg aria-hidden="true" width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor"
    strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round"><path d={paths[name]} /></svg>;
}

export function Brand() {
  return <span className="brand"><img src="/pulse.svg" alt="" width="35" height="35" />Recover<span>AI</span></span>;
}

function watchTheme(listener: () => void) {
  window.addEventListener("recoverai:theme", listener);
  return () => window.removeEventListener("recoverai:theme", listener);
}

export function ThemeButton() {
  const dark = useSyncExternalStore(watchTheme, () => document.documentElement.dataset.theme === "dark");
  const label = dark ? "Mode clair" : "Mode sombre";
  return <button type="button" className="theme-button" title={label} aria-label={label} onClick={() => {
    const theme = dark ? "light" : "dark";
    document.documentElement.dataset.theme = theme;
    localStorage.setItem("recoverai.theme", theme);
    window.dispatchEvent(new Event("recoverai:theme"));
  }}><Icon name={dark ? "sun" : "moon"} /><span>{label}</span></button>;
}

export type MapSelection = { offset: number; appId?: number; nodeId?: string };

const key = (userId: number) => `recoverai.infrastructure.${userId}`;

export function readSelection(userId: number): MapSelection {
  try {
    const value = JSON.parse(localStorage.getItem(key(userId)) ?? "null");
    if (Number.isSafeInteger(value?.offset) && value.offset >= 0 &&
        (value.appId === undefined || Number.isSafeInteger(value.appId)) &&
        (value.nodeId === undefined || typeof value.nodeId === "string")) return value;
  } catch { /* Stockage bloqué ou préférence illisible. */ }
  return { offset: 0 };
}

export function saveSelection(userId: number, selection: MapSelection) {
  try {
    localStorage.setItem(key(userId), JSON.stringify(selection));
  } catch { /* La carte reste utilisable en mémoire. */ }
}

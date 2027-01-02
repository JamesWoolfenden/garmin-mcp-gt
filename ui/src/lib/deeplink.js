const TABS = ["food", "ride", "chat"];

// The tab a notification link asks for ("/?tab=ride"), else the log.
export function tabFromUrl(url) {
  const query = String(url || "").split("?")[1] || "";
  const tab = new URLSearchParams(query).get("tab");
  return TABS.includes(tab) ? tab : "food";
}

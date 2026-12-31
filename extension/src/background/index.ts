export interface DetectedJob {
  title: string;
  company: string;
  url: string;
  description: string;
  source: string;
  capturedAt: string;
}

chrome.runtime.onInstalled.addListener(() => {
  chrome.sidePanel.setPanelBehavior({ openPanelOnActionClick: true }).catch(() => {});
  chrome.contextMenus.create({
    id: "applypilot-capture-job",
    title: "ApplyPilot: Capture this job",
    contexts: ["page"],
  });
});

chrome.contextMenus.onClicked.addListener((info, tab) => {
  if (info.menuItemId === "applypilot-capture-job" && tab?.id) {
    chrome.tabs.sendMessage(tab.id, { type: "FORCE_CAPTURE_JOB" }).catch(() => {});
  }
});

chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  if (message?.type === "JOB_DETECTED" && message.job) {
    const job: DetectedJob = message.job;
    chrome.storage.local.set({ currentJob: job }).then(() => {
      if (sender.tab?.id) {
        chrome.action.setBadgeText({ tabId: sender.tab.id, text: "JOB" });
        chrome.action.setBadgeBackgroundColor({ tabId: sender.tab.id, color: "#10b981" });
      }
      sendResponse({ ok: true });
    });
    return true;
  }
  return false;
});

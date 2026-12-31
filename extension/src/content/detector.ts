interface ExtractedJob {
  title: string;
  company: string;
  description: string;
  source: string;
}

function firstText(selectors: string[]): string {
  for (const sel of selectors) {
    const el = document.querySelector(sel);
    const txt = el?.textContent?.trim();
    if (txt) return txt;
  }
  return "";
}

function extractJsonLdJob(): ExtractedJob | null {
  const scripts = document.querySelectorAll('script[type="application/ld+json"]');
  for (const script of Array.from(scripts)) {
    try {
      const data = JSON.parse(script.textContent || "");
      const items = Array.isArray(data) ? data : [data];
      for (const item of items) {
        if (item?.["@type"] === "JobPosting") {
          return {
            title: item.title || document.title,
            company: item.hiringOrganization?.name || "",
            description: (item.description || "").replace(/<[^>]+>/g, " ").replace(/\s+/g, " ").trim(),
            source: "jsonld",
          };
        }
      }
    } catch {
      // Ignore malformed JSON-LD
    }
  }
  return null;
}

function extractByPlatform(): ExtractedJob | null {
  const host = location.hostname.toLowerCase();

  if (host.includes("linkedin.com")) {
    const title = firstText([
      ".job-details-jobs-unified-top-card__job-title",
      ".jobs-unified-top-card__job-title",
      "h1.t-24",
      "h1",
    ]);
    const company = firstText([
      ".job-details-jobs-unified-top-card__company-name",
      ".jobs-unified-top-card__company-name",
    ]);
    const description = firstText([
      ".jobs-description__content",
      ".jobs-box__html-content",
      "#job-details",
    ]);
    if (title && description) return { title, company, description, source: "linkedin" };
  }

  if (host.includes("indeed.com")) {
    const title = firstText(["h1.jobsearch-JobInfoHeader-title", "[data-testid='jobsearch-JobInfoHeader-title']", "h1"]);
    const company = firstText(["[data-testid='inlineHeader-companyName']", "[data-company-name='true']"]);
    const description = firstText(["#jobDescriptionText"]);
    if (title && description) return { title, company, description, source: "indeed" };
  }

  if (host.includes("naukri.com")) {
    const title = firstText(["h1.styles_jd-header-title__rZwM1", "h1.jd-header-title", "h1"]);
    const company = firstText([".styles_jd-header-comp-name__MvqAI a", ".jd-header-comp-name a"]);
    const description = firstText([".styles_JDC__dang-inner-html__h0K4t", ".job-desc"]);
    if (title && description) return { title, company, description, source: "naukri" };
  }

  if (host.includes("greenhouse.io")) {
    const title = firstText(["h1.app-title", "h1"]);
    const company = firstText([".company-name"]) || host.split(".")[0];
    const description = firstText(["#content", ".job__description", "main"]);
    if (title) return { title, company, description, source: "greenhouse" };
  }

  if (host.includes("lever.co")) {
    const title = firstText([".posting-headline h2", "h1"]);
    const company = location.pathname.split("/").filter(Boolean)[0] || "lever";
    const description = firstText([".posting-page .content", "main"]);
    if (title) return { title, company, description, source: "lever" };
  }

  if (host.includes("ashbyhq.com")) {
    const title = firstText(["h1"]);
    const company = location.pathname.split("/").filter(Boolean)[0] || "ashby";
    const description = firstText(["[role='main']", "main"]);
    if (title) return { title, company, description, source: "ashby" };
  }

  if (host.includes("myworkdayjobs.com") || host.includes("myworkdaysite.com")) {
    const title = firstText(["[data-automation-id='jobPostingHeader']", "h2", "h1"]);
    const company = host.split(".")[0];
    const description = firstText(["[data-automation-id='jobPostingDescription']", "main"]);
    if (title) return { title, company, description, source: "workday" };
  }

  if (host.includes("internshala.com")) {
    const title = firstText([".profile_on_detail", "h1"]);
    const company = firstText([".company_name a", ".company_name"]);
    const description = firstText([".internship_details", ".detail_view"]);
    if (title) return { title, company, description, source: "internshala" };
  }

  return null;
}

let lastSentSignature = "";

function capturePageJob(force = false): void {
  const platformJob = extractByPlatform();
  const jsonLd = extractJsonLdJob();
  const url = location.href;
  const looksLikeJobUrl = /\/(jobs?|careers?|positions?|openings?|viewjob|job-listings|apply)\b/i.test(url);

  if (!platformJob && !jsonLd && !looksLikeJobUrl && !force) {
    return;
  }

  const best = platformJob || jsonLd;
  const title = best?.title || document.querySelector("h1")?.textContent?.trim() || document.title;
  const company = best?.company || location.hostname.replace(/^www\./, "").split(".")[0] || "";
  const description = (best?.description || document.body?.innerText || "").slice(0, 8000).trim();
  const source = platformJob?.source || jsonLd?.source || (force ? "manual" : "url");

  const signature = `${url}::${title}`;
  if (!force && signature === lastSentSignature) return;
  lastSentSignature = signature;

  chrome.runtime.sendMessage({
    type: "JOB_DETECTED",
    job: {
      title,
      company,
      url,
      description,
      source,
      capturedAt: new Date().toISOString(),
    },
  });
}

chrome.runtime.onMessage.addListener((message) => {
  if (message?.type === "FORCE_CAPTURE_JOB") {
    capturePageJob(true);
  }
});

let lastHref = location.href;
setTimeout(() => capturePageJob(false), 1200);

setInterval(() => {
  if (location.href !== lastHref) {
    lastHref = location.href;
    setTimeout(() => capturePageJob(false), 1000);
  }
}, 1500);

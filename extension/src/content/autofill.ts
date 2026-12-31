interface ScannedField {
  fieldId: string;
  tag: string;
  type: string;
  name: string;
  label: string;
  placeholder: string;
  options: string[];
  currentValue: string;
}

const SENSITIVE_PATTERN = /\b(password|passcode|otp|pin|ssn|social security|passport|credit card|cvv|bank account|aadhaar|pan number)\b/i;

function isVisible(el: HTMLElement): boolean {
  const rect = el.getBoundingClientRect();
  if (rect.width === 0 && rect.height === 0) return false;
  const style = getComputedStyle(el);
  return style.display !== "none" && style.visibility !== "hidden" && style.opacity !== "0";
}

function queryAllDeep(root: Document | ShadowRoot | Element, selector: string): HTMLElement[] {
  const results: HTMLElement[] = [];
  const walk = (node: Document | ShadowRoot | Element) => {
    results.push(...Array.from(node.querySelectorAll<HTMLElement>(selector)));
    for (const el of Array.from(node.querySelectorAll("*"))) {
      if (el.shadowRoot) walk(el.shadowRoot);
    }
  };
  walk(root);
  return results;
}

function getOptionLabel(el: HTMLInputElement): string {
  const id = el.getAttribute("id");
  if (id) {
    const lbl = document.querySelector(`label[for="${CSS.escape(id)}"]`);
    if (lbl?.textContent?.trim()) return lbl.textContent.trim();
  }
  const parent = el.closest("label");
  if (parent?.textContent?.trim()) return parent.textContent.trim();
  return el.value || "";
}

function getLabelText(el: HTMLElement): string {
  const aria = el.getAttribute("aria-label");
  if (aria?.trim()) return aria.trim();

  const labelledBy = el.getAttribute("aria-labelledby");
  if (labelledBy) {
    const text = labelledBy
      .split(/\s+/)
      .map((id) => document.getElementById(id)?.textContent?.trim() || "")
      .filter(Boolean)
      .join(" ");
    if (text) return text;
  }

  const id = el.getAttribute("id");
  if (id) {
    const label = document.querySelector(`label[for="${CSS.escape(id)}"]`);
    if (label?.textContent?.trim()) return label.textContent.trim();
  }

  const parentLabel = el.closest("label");
  if (parentLabel?.textContent?.trim()) return parentLabel.textContent.trim();

  const container = el.closest("div, li, fieldset, td, section");
  if (container) {
    const candidate = container.querySelector("legend, label, span, p, h3, h4");
    if (candidate && candidate !== el && candidate.textContent?.trim()) {
      return candidate.textContent.trim().slice(0, 140);
    }
  }

  return el.getAttribute("placeholder") || el.getAttribute("name") || "";
}

function scanFormFields(): ScannedField[] {
  const controls = queryAllDeep(document, "input, textarea, select");
  const fields: ScannedField[] = [];
  const handledRadioGroups = new Set<string>();
  let counter = 1;

  for (const el of controls) {
    const tag = el.tagName.toLowerCase();
    const type = (el.getAttribute("type") || (tag === "select" ? "select" : tag)).toLowerCase();
    if (["hidden", "submit", "button", "reset", "image", "password"].includes(type)) continue;
    if (type !== "file" && !isVisible(el)) continue;

    if (el instanceof HTMLInputElement && type === "radio" && el.name) {
      if (handledRadioGroups.has(el.name)) continue;
      handledRadioGroups.add(el.name);

      const groupInputs = controls.filter(
        (c): c is HTMLInputElement => c instanceof HTMLInputElement && c.type === "radio" && c.name === el.name
      );
      const groupId = `ap-${counter++}`;
      const fieldset = el.closest("fieldset, [role='radiogroup'], div");
      const groupLabel =
        fieldset?.querySelector("legend, label, p, span")?.textContent?.trim().slice(0, 140) || el.name;
      if (SENSITIVE_PATTERN.test(groupLabel)) continue;

      const options: string[] = [];
      groupInputs.forEach((r, idx) => {
        r.setAttribute("data-applypilot-radio-group", groupId);
        r.setAttribute("data-applypilot-radio-idx", String(idx));
        const optText = getOptionLabel(r);
        if (optText) options.push(optText);
      });

      fields.push({
        fieldId: groupId,
        tag: "input",
        type: "radio-group",
        name: el.name,
        label: groupLabel,
        placeholder: "",
        options,
        currentValue: groupInputs.find((r) => r.checked)?.value || "",
      });
      continue;
    }

    const label = getLabelText(el);
    if (SENSITIVE_PATTERN.test(label) || SENSITIVE_PATTERN.test(el.getAttribute("name") || "")) {
      continue;
    }

    const fieldId = `ap-${counter++}`;
    el.setAttribute("data-applypilot-id", fieldId);

    const options =
      tag === "select"
        ? Array.from((el as HTMLSelectElement).options)
            .map((o) => o.text.trim())
            .filter(Boolean)
        : [];

    fields.push({
      fieldId,
      tag,
      type,
      name: el.getAttribute("name") || "",
      label,
      placeholder: el.getAttribute("placeholder") || "",
      options,
      currentValue: (el as HTMLInputElement).value || "",
    });
  }

  return fields;
}

function setNativeValue(el: HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement, value: string): void {
  const proto =
    el instanceof HTMLTextAreaElement
      ? HTMLTextAreaElement.prototype
      : el instanceof HTMLSelectElement
      ? HTMLSelectElement.prototype
      : HTMLInputElement.prototype;
  const descriptor = Object.getOwnPropertyDescriptor(proto, "value");
  if (descriptor?.set) {
    descriptor.set.call(el, value);
  } else {
    el.value = value;
  }
  el.dispatchEvent(new Event("input", { bubbles: true }));
  el.dispatchEvent(new Event("change", { bubbles: true }));
  el.dispatchEvent(new Event("blur", { bubbles: true }));
}

function applyValues(values: Record<string, string>): number {
  let filledCount = 0;
  for (const [fieldId, val] of Object.entries(values)) {
    if (!val) continue;

    const radioCandidates = queryAllDeep(
      document,
      `input[data-applypilot-radio-group="${CSS.escape(fieldId)}"]`
    ) as HTMLInputElement[];
    if (radioCandidates.length > 0) {
      const target = val.trim().toLowerCase();
      const match = radioCandidates.find((r) => {
        const opt = getOptionLabel(r).trim().toLowerCase();
        return opt === target || opt.includes(target) || r.value.trim().toLowerCase() === target;
      });
      if (match) {
        match.click();
        filledCount++;
      }
      continue;
    }

    const el = document.querySelector<HTMLElement>(`[data-applypilot-id="${CSS.escape(fieldId)}"]`);
    if (!el) continue;

    if (el instanceof HTMLSelectElement) {
      const target = val.trim().toLowerCase();
      const match =
        Array.from(el.options).find(
          (o) => o.text.trim().toLowerCase() === target || o.value.trim().toLowerCase() === target
        ) ||
        Array.from(el.options).find((o) => o.text.trim().toLowerCase().includes(target));
      if (match) {
        setNativeValue(el, match.value);
        el.style.outline = "2px solid #10b981";
        filledCount++;
      }
    } else if (el instanceof HTMLInputElement && el.type === "checkbox") {
      const shouldCheck = ["yes", "true", "1", "checked"].includes(val.toLowerCase());
      if (el.checked !== shouldCheck) {
        el.click();
        filledCount++;
      }
    } else if (el instanceof HTMLInputElement || el instanceof HTMLTextAreaElement) {
      setNativeValue(el, val);
      el.style.outline = "2px solid #10b981";
      filledCount++;
    }
  }
  return filledCount;
}

function attachResumeBase64(filename: string, base64Data: string, mimeType: string): number {
  const fileInputs = queryAllDeep(document, 'input[type="file"]') as HTMLInputElement[];
  if (!fileInputs.length) return 0;

  const binary = atob(base64Data);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i++) {
    bytes[i] = binary.charCodeAt(i);
  }
  const file = new File([bytes], filename, { type: mimeType });
  const dt = new DataTransfer();
  dt.items.add(file);

  let attached = 0;
  for (const input of fileInputs) {
    try {
      input.files = dt.files;
      input.dispatchEvent(new Event("change", { bubbles: true }));
      attached++;
    } catch {
      // Ignore restricted inputs
    }
  }
  return attached;
}

chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
  if (message?.type === "SCAN_FORM") {
    const fields = scanFormFields();
    sendResponse({ ok: true, fields });
    return true;
  }
  if (message?.type === "APPLY_AUTOFILL") {
    const filledCount = applyValues(message.values || {});
    sendResponse({ ok: true, filledCount });
    return true;
  }
  if (message?.type === "ATTACH_RESUME") {
    const attached = attachResumeBase64(message.filename, message.base64, message.mimeType);
    sendResponse({ ok: true, attached });
    return true;
  }
  return false;
});

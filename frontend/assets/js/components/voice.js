import { html, mount, $ } from "../core/dom.js";
import { api } from "../core/api.js";
import { icon } from "../core/icons.js";
import { toast } from "./feedback.js";

const RATE = 16000;
const MAX_SECONDS = 20;
const WORKLET = "/assets/js/components/voice-capture.js";

function toWav(parts, rate) {
  const sourceLength = parts.reduce((size, part) => size + part.length, 0);
  const samples = new Float32Array(sourceLength);
  let position = 0;
  for (const part of parts) { samples.set(part, position); position += part.length; }
  const count = Math.min(RATE * MAX_SECONDS, Math.floor(sourceLength * RATE / rate));
  const data = new ArrayBuffer(44 + count * 2);
  const bytes = new DataView(data);
  const ascii = (offset, text) => [...text].forEach((char, i) => bytes.setUint8(offset + i, char.charCodeAt()));
  ascii(0, "RIFF");
  bytes.setUint32(4, data.byteLength - 8, true);
  ascii(8, "WAVE");
  ascii(12, "fmt ");
  bytes.setUint32(16, 16, true);
  bytes.setUint16(20, 1, true);
  bytes.setUint16(22, 1, true);
  bytes.setUint32(24, RATE, true);
  bytes.setUint32(28, RATE * 2, true);
  bytes.setUint16(32, 2, true);
  bytes.setUint16(34, 16, true);
  ascii(36, "data");
  bytes.setUint32(40, count * 2, true);
  for (let i = 0; i < count; i++) {
    const start = Math.floor(i * rate / RATE);
    const end = Math.max(start + 1, Math.floor((i + 1) * rate / RATE));
    let total = 0;
    for (let j = start; j < end; j++) total += samples[j];
    bytes.setInt16(44 + i * 2, Math.round(Math.max(-1, Math.min(1, total / (end - start))) * 32767), true);
  }
  return data;
}

export function bindVoice(form, input, capabilityRequest) {
  const trigger = $("[data-voice]", form);
  if (!trigger) return () => {};
  const Audio = window.AudioContext || window.webkitAudioContext;
  const supported = Boolean(window.isSecureContext && navigator.mediaDevices?.getUserMedia && Audio && window.AudioWorkletNode);
  const panel = document.createElement("div");
  panel.className = "vx-panel vx-panel-pad vx-voice-panel";
  panel.hidden = true;
  panel.id = input.id + "-voice";
  trigger.setAttribute("aria-controls", panel.id);
  trigger.setAttribute("aria-expanded", "false");
  const row = form.closest(".vx-results-tools");
  (row || form).after(panel);
  mount(panel, html`<p>An external transcription service turns your recording into text. You can edit it before searching.</p>
    <p class="meta" data-voice-status role="status">Record up to 20 seconds.</p>
    <div class="vx-ai-actions">
      <button type="button" class="vx-btn primary sm" data-record>Agree and record</button>
      <button type="button" class="vx-btn primary sm" data-record-stop hidden>Stop recording</button>
      <button type="button" class="vx-btn sm" data-record-cancel>Cancel</button>
    </div>`);
  const record = $("[data-record]", panel);
  const stop = $("[data-record-stop]", panel);
  const cancel = $("[data-record-cancel]", panel);
  const status = $("[data-voice-status]", panel);
  let current = null;
  let destroyed = false;

  capabilityRequest.then((caps) => {
    if (destroyed) return;
    const ready = supported && caps.voice;
    trigger.setAttribute("aria-disabled", String(!ready));
    trigger.setAttribute("aria-label", ready ? "Voice search" : "Voice search unavailable");
    trigger.title = ready ? "Voice search" : supported ? "Voice transcription is unavailable" : "Microphone recording requires a supported browser and HTTPS or localhost";
    mount(trigger, icon(ready ? "mic" : "micOff"));
  }).catch(() => {});

  function release(operation) {
    clearTimeout(operation.timer);
    operation.stream?.getTracks().forEach((track) => track.stop());
    if (operation.node) operation.node.port.onmessage = null;
    if (operation.context && operation.context.state !== "closed") operation.context.close().catch(() => {});
  }

  function close(restore) {
    if (current) {
      current.controller.abort();
      release(current);
      current = null;
    }
    panel.hidden = true;
    record.hidden = stop.hidden = true;
    trigger.setAttribute("aria-expanded", "false");
    if (restore) trigger.focus();
  }

  trigger.addEventListener("click", () => {
    if (trigger.getAttribute("aria-disabled") === "true") {
      toast(trigger.title, { tone: "info" });
      return;
    }
    if (!panel.hidden) { close(true); return; }
    panel.hidden = false;
    record.hidden = false;
    status.textContent = "Record up to 20 seconds.";
    trigger.setAttribute("aria-expanded", "true");
    record.focus();
  });
  panel.addEventListener("keydown", (event) => { if (event.key === "Escape") { event.preventDefault(); close(true); } });
  cancel.addEventListener("click", () => close(true));

  async function transcribe() {
    const operation = current;
    if (!operation || !operation.context || !operation.node || operation.transcribing) return;
    operation.transcribing = true;
    const data = toWav(operation.parts, operation.context.sampleRate);
    operation.parts.length = 0;
    release(operation);
    stop.hidden = true;
    if (data.byteLength <= 44) {
      status.textContent = "No audio was captured. Try recording again.";
      record.hidden = false;
      return;
    }
    status.textContent = "Transcribing recording…";
    cancel.focus();
    try {
      const result = await api("/api/ai/transcription", { method: "POST", rawBody: data,
        headers: { "Content-Type": "audio/wav", "X-Virelix-Audio-Consent": "yes" }, signal: operation.controller.signal });
      if (current !== operation || destroyed) return;
      input.value = result.text;
      input.dispatchEvent(new Event("input", { bubbles: true }));
      close(false);
      input.focus();
    } catch (err) {
      if (current !== operation || destroyed) return;
      record.hidden = false;
      status.textContent = err.message;
    }
  }

  stop.addEventListener("click", transcribe);
  record.addEventListener("click", async () => {
    if (current) { current.controller.abort(); release(current); }
    const operation = { controller: new AbortController(), parts: [], frames: 0, progress: -1 };
    current = operation;
    record.hidden = true;
    status.textContent = "Waiting for microphone permission…";
    try {
      const context = new Audio();
      operation.context = context;
      const resume = context.resume();
      resume.catch(() => {});
      // Load the capture worklet while the browser asks for and opens the microphone.
      const worklet = context.audioWorklet.addModule(WORKLET);
      worklet.catch(() => {});
      operation.stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1 } });
      if (current !== operation || destroyed) { release(operation); return; }
      await resume;
      await worklet;
      if (current !== operation || destroyed) { release(operation); return; }
      const source = context.createMediaStreamSource(operation.stream);
      const node = new AudioWorkletNode(context, "virelix-query-capture", { numberOfOutputs: 0 });
      operation.node = node;
      node.port.onmessage = ({ data }) => {
        if (current !== operation || operation.transcribing) return;
        operation.parts.push(data);
        operation.frames += data.length;
        const seconds = Math.floor(operation.frames / context.sampleRate);
        if (operation.progress !== seconds) {
          operation.progress = seconds;
          status.textContent = `Recording · ${seconds} / ${MAX_SECONDS} seconds`;
        }
        if (seconds >= MAX_SECONDS) transcribe();
      };
      source.connect(node);
      stop.hidden = false;
      stop.focus();
      status.textContent = "Recording · 0 / 20 seconds";
      operation.timer = setTimeout(transcribe, MAX_SECONDS * 1000);
    } catch (err) {
      release(operation);
      if (current !== operation || destroyed) return;
      record.hidden = false;
      status.textContent = err.name === "NotAllowedError" ? "Microphone permission was denied."
        : "The microphone could not be started.";
      record.focus();
    }
  });
  const suspend = () => {
    if (document.hidden && current && !current.transcribing) close(false);
  };
  document.addEventListener("visibilitychange", suspend);
  return () => {
    destroyed = true;
    document.removeEventListener("visibilitychange", suspend);
    close(false);
    panel.remove();
  };
}

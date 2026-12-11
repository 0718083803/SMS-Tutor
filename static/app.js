/* SMS Tutor — local web app logic (vanilla JS, no build step) */
"use strict";

const $ = (id) => document.getElementById(id);
const chat = $("chat");
const textInput = $("text");
const sendBtn = $("send");
const micBtn = $("mic");
const micStatus = $("mic-status");
const errorBox = $("error");
const langSelect = $("lang");
const sessionTag = $("session-tag");
const healthBox = $("health");
const savedLang = sessionStorage.getItem("smsTutorLang");
if (["auto", "en", "sn", "nd"].includes(savedLang)) langSelect.value = savedLang;
const inputCount = document.createElement("div");
inputCount.className = "input-count";
inputCount.id = "input-count";
document.querySelector(".composer").after(inputCount);

let sessionId = sessionStorage.getItem("smsTutorSessionId");
let sending = false;

const SOURCE_LABELS = {
  solver: "Verified solver + CAIMEX wording",
  supplied_key: "Supplied answer key + CAIMEX wording",
  caimex_syllabus: "CAIMEX · syllabus-grounded",
  caimex_again: "CAIMEX · re-explanation",
  refusal: "Out-of-syllabus refusal",
  step: "Guided step-by-step",
  template: "Safe fallback (validated)",
};

function escapeHtml(s) {
  return s.replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[c]));
}

function scrollBottom() {
  chat.scrollTop = chat.scrollHeight;
}

function addDivider(text) {
  const div = document.createElement("div");
  div.className = "day-divider";
  div.textContent = text;
  chat.appendChild(div);
}

function addBubble(role, text) {
  const row = document.createElement("div");
  row.className = `row ${role}`;
  const bubble = document.createElement("div");
  bubble.className = "bubble";
  bubble.textContent = text;
  row.appendChild(bubble);
  chat.appendChild(row);
  scrollBottom();
  return { row, bubble };
}

function addTutorReply(reply) {
  const { row } = addBubble("tutor", reply.text);

  const meta = document.createElement("div");
  meta.className = "meta";

  const actualChars = reply.text.length;
  const valid = actualChars <= 160 && actualChars === reply.chars;
  const chars = document.createElement("span");
  chars.className = `badge chars ${valid ? "ok" : "over"}`;
  chars.textContent = valid
    ? `${actualChars}/160 ✓ validated`
    : `${actualChars}/160 ✗ invalid`;
  meta.appendChild(chars);

  const lang = document.createElement("span");
  lang.className = "badge lang";
  lang.textContent = { en: "English", sn: "Shona", nd: "isiNdebele" }[reply.lang] || reply.lang;
  meta.appendChild(lang);

  const src = document.createElement("span");
  src.className = "badge src";
  src.textContent = SOURCE_LABELS[reply.source] || reply.source || "CAIMEX";
  meta.appendChild(src);

  if (reply.latency_ms) {
    const lat = document.createElement("span");
    lat.className = "badge";
    lat.textContent = `${(reply.latency_ms / 1000).toFixed(1)}s`;
    meta.appendChild(lat);
  }

  const speaker = document.createElement("button");
  speaker.className = "speaker";
  speaker.title = "Read aloud (CAIMEX text-to-speech)";
  speaker.textContent = "▶";
  speaker.addEventListener("click", () => speak(reply.text, speaker));
  meta.appendChild(speaker);

  row.querySelector(".bubble").after(meta);
  scrollBottom();
}

function showTyping() {
  const row = document.createElement("div");
  row.className = "row tutor typing";
  row.id = "typing";
  const bubble = document.createElement("div");
  bubble.className = "bubble dots";
  bubble.textContent = "typing";
  row.appendChild(bubble);
  chat.appendChild(row);
  scrollBottom();
}

function hideTyping() {
  const t = $("typing");
  if (t) t.remove();
}

function showError(msg) {
  errorBox.textContent = msg;
  errorBox.hidden = false;
  setTimeout(() => { errorBox.hidden = true; }, 6000);
}

async function send() {
  const text = textInput.value.trim();
  if (!text || sending) return;
  sending = true;
  sendBtn.disabled = true;
  errorBox.hidden = true;

  addBubble("user", text);
  textInput.value = "";
  updateCount();
  showTyping();

  try {
    const res = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        session_id: sessionId,
        text,
        lang: langSelect.value,
      }),
    });
    if (!res.ok) {
      const detail = await res.json().catch(() => ({}));
      throw new Error(detail.detail || `Server error (${res.status})`);
    }
    const data = await res.json();
    sessionId = data.session_id;
    sessionStorage.setItem("smsTutorSessionId", sessionId);
    sessionTag.textContent = `conversation ${sessionId.slice(0, 6)} · live`;
    hideTyping();
    addTutorReply(data.reply);
  } catch (err) {
    hideTyping();
    showError(
      err.name === "TypeError"
        ? "Cannot reach the local server. Is it running? (start.bat)"
        : `Failed: ${err.message}`
    );
  } finally {
    sending = false;
    sendBtn.disabled = false;
    textInput.focus();
  }
}

/* ---------- speech input (CAIMEX whisper) ---------- */
let recorder = null;
let chunks = [];

async function toggleMic() {
  if (recorder && recorder.state === "recording") {
    recorder.stop();
    return;
  }
  if (!navigator.mediaDevices || !window.MediaRecorder) {
    showError("Speech input is not supported in this browser.");
    return;
  }
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    chunks = [];
    recorder = new MediaRecorder(stream);
    recorder.ondataavailable = (e) => { if (e.data.size) chunks.push(e.data); };
    recorder.onstop = async () => {
      stream.getTracks().forEach((t) => t.stop());
      micBtn.classList.remove("recording");
      micStatus.textContent = "Transcribing with CAIMEX…";
      const blob = new Blob(chunks, { type: recorder.mimeType || "audio/webm" });
      try {
        const res = await fetch("/api/transcribe", {
          method: "POST",
          headers: { "Content-Type": recorder.mimeType || "audio/webm" },
          body: blob,
        });
        if (!res.ok) {
          const detail = await res.json().catch(() => ({}));
          throw new Error(detail.detail || `Speech error (${res.status})`);
        }
        const data = await res.json();
        if (data.text) {
          textInput.value = data.text;
          updateCount();
          textInput.focus();
        } else {
          showError("No speech detected — please try again or type.");
        }
      } catch (err) {
        showError(`Speech failed: ${err.message}`);
      } finally {
        micStatus.textContent = "";
      }
    };
    recorder.start();
    micBtn.classList.add("recording");
    micStatus.textContent = "Listening… click again to stop.";
  } catch (err) {
    showError("Microphone permission denied or unavailable.");
  }
}

/* ---------- read aloud (CAIMEX TTS) ---------- */
let currentAudio = null;
async function speak(text, btn) {
  if (currentAudio) {
    currentAudio.pause();
    currentAudio = null;
  }
  btn.disabled = true;
  try {
    const res = await fetch("/api/tts", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text }),
    });
    if (!res.ok) throw new Error(`TTS error (${res.status})`);
    const data = await res.json();
    const audio = new Audio(`data:audio/mp3;base64,${data.audio_base64}`);
    currentAudio = audio;
    audio.onended = () => { btn.disabled = false; };
    audio.onerror = () => { btn.disabled = false; };
    audio.play();
  } catch (err) {
    btn.disabled = false;
    showError(`Read-aloud failed: ${err.message}`);
  }
}

/* ---------- misc ---------- */
function updateCount() {
  const n = textInput.value.length;
  inputCount.textContent = `${n} characters`;
  inputCount.className = "input-count" + (n > 160 ? " over" : n > 140 ? " warn" : "");
}

function resetChat(clearSession = true) {
  if (clearSession) {
    sessionId = null;
    sessionStorage.removeItem("smsTutorSessionId");
  }
  chat.innerHTML = "";
  sessionTag.textContent = sessionId
    ? `conversation ${sessionId.slice(0, 6)} · live`
    : "new conversation";
  addDivider(sessionId
    ? "Continue this conversation — your tutor can use its recent context."
    : "New conversation — ask anything from O-Level Maths, Science or Geography");
  const hello = {
    en: "Welcome! Send me an O-Level Maths, Science or Geography question. Reply 'next' or 'explain again' any time.",
    sn: "Mhoro! Nditumire mubvunzo weO-Level weMaths, Science kana Geography. Nyora 'next' kana 'tsanangura zvakare' pachine nguva.",
    nd: "Siyalemukela! Thumela umbuzo we-O-Level we-Maths, Science kumbe Geography. Bhala 'okulandelayo' noma 'chaza futhi' noma nini.",
  }[langSelect.value] || "Welcome! Send me an O-Level Maths, Science or Geography question. Reply 'next' or 'explain again' any time.";
  if (!sessionId) {
    addTutorReply({
      text: hello,
      chars: hello.length,
      lang: langSelect.value === "auto" ? "en" : langSelect.value,
      source: "template",
      latency_ms: 0,
    });
    document.querySelectorAll(".speaker")[chat.querySelectorAll(".row").length - 1]
      ?.parentElement?.querySelector(".speaker")?.remove();
  }
  textInput.focus();
}

async function checkHealth() {
  try {
    const res = await fetch("/api/health");
    const data = await res.json();
    if (data.ok) {
      healthBox.textContent = `● CAIMEX ready — ${data.detail}`;
      healthBox.className = "health ok";
    } else {
      healthBox.textContent = `● CAIMEX problem — ${data.detail}`;
      healthBox.className = "health bad";
    }
  } catch {
    healthBox.textContent = "● Local server unreachable — run start.bat";
    healthBox.className = "health bad";
  }
}

sendBtn.addEventListener("click", send);
textInput.addEventListener("keydown", (e) => { if (e.key === "Enter") send(); });
textInput.addEventListener("input", updateCount);
micBtn.addEventListener("click", toggleMic);
$("reset").addEventListener("click", resetChat);
// Changing the language keeps the conversation (memory intact); it only
// affects the language of future replies.
langSelect.addEventListener("change", () => {
  sessionStorage.setItem("smsTutorLang", langSelect.value);
  sessionTag.textContent = sessionId
    ? `conversation ${sessionId.slice(0, 6)} · ${langSelect.value.toUpperCase()}`
    : sessionTag.textContent;
});
document.querySelectorAll(".chip").forEach((chip) =>
  chip.addEventListener("click", () => {
    textInput.value = chip.dataset.fill;
    updateCount();
    textInput.focus();
  })
);

addDivider("SMS Tutor — type or speak a prompt and press Send");
resetChat(false);
checkHealth();

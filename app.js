const API_BASE = "http://127.0.0.1:5001";

fetch(`${API_BASE}/api/health`)
  .then(res => res.json())
  .then(data => console.log(data));
fetch(`${API_BASE}/api/prompts`)
  .then(res => res.json())
  .then(data => console.log("Prompts:", data));

const pname = document.getElementById("pname");
const page  = document.getElementById("page");
const pgender = document.getElementById("pgender");
const plang = document.getElementById("plang");
const regBtn = document.getElementById("regBtn");
const levelSelect = document.getElementById("levelSelect");
const taskSelect  = document.getElementById("taskSelect");
const promptText  = document.getElementById("promptText");
const startBtn    = document.getElementById("startBtn");
const stopBtn     = document.getElementById("stopBtn");
const statusEl    = document.getElementById("status");
const player      = document.getElementById("player");
const downloadReport = document.getElementById("downloadReport");

const sOverall = document.getElementById("scoreOverall");
const sPron    = document.getElementById("scorePron");
const sFlu     = document.getElementById("scoreFlu");
const sPro     = document.getElementById("scorePro");
const bar      = document.getElementById("bar");
const adviceBox= document.getElementById("adviceBox");

let mediaRecorder, chunks=[], mimeType=null, prompts=null, patientId=0;

// ---- Load prompts ----
async function loadPrompts(){
  const res = await fetch(API_BASE + "/api/prompts");
  prompts = await res.json();
  levelSelect.innerHTML = "";
  for (const lvl of prompts.levels){
    const opt = document.createElement("option");
    opt.value = lvl.id; opt.textContent = lvl.title;
    levelSelect.appendChild(opt);
  }
  populateTasks(levelSelect.value);
}
function populateTasks(levelId){
  taskSelect.innerHTML = "";
  const lvl = prompts.levels.find(l=>l.id===levelId);
  if (!lvl) return;
  for (const it of lvl.items){
    const opt = document.createElement("option");
    opt.value = it.id; opt.textContent = it.text;
    taskSelect.appendChild(opt);
  }
  promptText.textContent = taskSelect.options[0]?.text || "—";
}
levelSelect.onchange = ()=> populateTasks(levelSelect.value);
taskSelect.onchange  = ()=> promptText.textContent = taskSelect.options[taskSelect.selectedIndex]?.text || "—";

// ---- Patient Register ----
regBtn.onclick = async ()=>{
  const data = {name: pname.value||"Test", age: parseInt(page.value||"0"), gender: "", language: plang.value||"English"};
  const res = await fetch(API_BASE + "/api/register_patient", {method:"POST", headers: {'Content-Type':'application/json'}, body: JSON.stringify(data)});
  const j = await res.json();
  patientId = j.patient_id;
  alert("Registered patient id: " + patientId);
  downloadReport.disabled = false;
}

// ---- Audio Record ----
function getSupportedMimeType(cands){ for (const m of cands){ if (MediaRecorder.isTypeSupported(m)) return m; } return ""; }

startBtn.onclick = async ()=>{
  chunks = [];
  mimeType = getSupportedMimeType([
    "audio/webm;codecs=opus",
    "audio/webm",
    "audio/ogg;codecs=opus",
    "audio/ogg"
  ]);
  try{
    const stream = await navigator.mediaDevices.getUserMedia({audio:true});
    mediaRecorder = new MediaRecorder(stream, mimeType?{mimeType}:undefined);
    mediaRecorder.ondataavailable = e=>{ if(e.data.size>0) chunks.push(e.data); };
    mediaRecorder.start();
    startBtn.disabled=true; stopBtn.disabled=false; statusEl.textContent="Recording...";
  } catch(e){ alert("Mic error: "+e.message); }
};

stopBtn.onclick = async ()=>{
  if(!mediaRecorder) return;
  await new Promise(res=>{ mediaRecorder.onstop = res; mediaRecorder.stop(); });
  startBtn.disabled=false; stopBtn.disabled=true; statusEl.textContent="Processing...";
  const blob = new Blob(chunks, {type: mimeType || "application/octet-stream"});
  player.src = URL.createObjectURL(blob);
  const taskId = taskSelect.value;
  const text = taskSelect.options[taskSelect.selectedIndex]?.text || "sun";
  let ext = "webm";
  const form = new FormData();
  form.append("audio", blob, `rec.${ext}`);
  form.append("prompt_id", taskId);
  form.append("target_text", text);
  form.append("patient_id", patientId);
  try{
    const r = await fetch(API_BASE + "/api/score", {method:"POST", body: form});
    const data = await r.json();
    if (data.error){ statusEl.textContent = "Error: "+data.error; return; }
    const sc = data.result.scores;
    sOverall.textContent = sc.overall; sPron.textContent = sc.pronunciation; sFlu.textContent = sc.fluency; sPro.textContent = sc.prosody;
    bar.style.width = Math.max(5, Math.min(100, sc.overall)) + "%";
    adviceBox.innerHTML = (data.result.advice.length? "• " + data.result.advice.join("<br>• ") : "Great job! 🎉");
    // save to history local
    const key = "speaksmart_hist_"+patientId;
    const history = JSON.parse(localStorage.getItem(key) || "[]");
    history.push({t:new Date().toISOString(), overall: sc.overall});
    localStorage.setItem(key, JSON.stringify(history));
    updateChart(history);
    statusEl.textContent = "Done.";
  }catch(e){ statusEl.textContent = "Upload failed: "+e.message; }
};

// ---- Download Report ----
downloadReport.onclick = async ()=>{
  if (!patientId) { alert("Register a patient first"); return; }
  const res = await fetch(API_BASE + `/api/patient/${patientId}/report`);
  if (!res.ok){ alert("Report generation failed"); return; }
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a"); a.href = url; a.download = "report.pdf"; document.body.appendChild(a); a.click(); a.remove();
};

const exportExcelBtn = document.getElementById("exportExcel");

exportExcelBtn.onclick = async () => {
  try {
    const res = await fetch(`${API_BASE}/api/export_excel`);
    if (!res.ok) throw new Error("Export failed");

    const blob = await res.blob();
    const url = URL.createObjectURL(blob);

    // Create a hidden link to download the file
    const a = document.createElement("a");
    a.href = url;
    a.download = "speaksmart_export.xlsx"; // file name
    document.body.appendChild(a);
    a.click();
    a.remove();

  } catch (err) {
    alert("⚠️ Error: " + err.message);
  }
};

// ---- Chart ----
let chart;
function updateChart(history){
  const ctx = document.getElementById("trend").getContext("2d");
  const labels = history.length ? history.map(h=> new Date(h.t).toLocaleString()) : ["No Data"];
  const values = history.length ? history.map(h=> h.overall) : [0];
  if (chart) chart.destroy();
  chart = new Chart(ctx, {
    type:"line",
    data:{ labels, datasets:[{label:"Overall Score", data:values, fill:false, borderColor:"#007bff"}] },
    options:{responsive:true, scales:{y:{min:0,max:100}}}
  });
}

window.addEventListener("load", async ()=>{ await loadPrompts(); const key = "speaksmart_hist_0"; const history = JSON.parse(localStorage.getItem(key) || "[]"); updateChart(history); });

// ---- Chatbot UI ----
const chatbotToggle = document.getElementById("chatbot-toggle");
const chatbotWindow = document.getElementById("chatbot-window");
const chatbotInput  = document.getElementById("chatbot-input");
const chatbotSend   = document.getElementById("chatbot-send");

// Toggle chatbot visibility
chatbotToggle.onclick = () => {
  chatbotWindow.style.display =
    chatbotWindow.style.display === "flex" ? "none" : "flex";
};

// Append message
function addMessage(sender, text){
  const msgBox = document.getElementById("chatbot-messages");
  const div = document.createElement("div");
  div.innerHTML = `<b>${sender}:</b> ${text}`;
  msgBox.appendChild(div);
  msgBox.scrollTop = msgBox.scrollHeight;
}

chatbotSend.onclick = async () => {
  const text = chatbotInput.value.trim();
  if (!text) return;

  addMessage("You", text);
  chatbotInput.value = "";

  try {
    const res = await fetch("http://127.0.0.1:5001/api/chatbot", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ query: text })
    });

    const data = await res.json();
    addMessage("Bot", data.reply || "⚠️ No reply from bot");
  } catch (err) {
    addMessage("Bot", "⚠️ Connection error: " + err.message);
  }
};

// Allow Enter key to send
chatbotInput.addEventListener("keydown", e => {
  if (e.key === "Enter") chatbotSend.click();
});

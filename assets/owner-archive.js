const SUPABASE_URL = "https://hunkbbgpdmtdxtrrjhnk.supabase.co";
const PUBLISHABLE_KEY = "sb_publishable_XubbmnmkW1YG9MAZWiN81g_Bpkv23mJ";

function currentAccessToken() {
  const key = Object.keys(localStorage).find((item) => item.startsWith("sb-") && item.endsWith("-auth-token"));
  if (!key) return null;
  try {
    const stored = JSON.parse(localStorage.getItem(key));
    return stored?.access_token || stored?.currentSession?.access_token || null;
  } catch {
    return null;
  }
}

function formatDate(value) {
  return new Intl.DateTimeFormat(document.documentElement.lang || "ko", {
    dateStyle: "medium",
    timeStyle: "short"
  }).format(new Date(value));
}

function showOwnerStatus() {
  const status = document.querySelector("#memberStatus");
  if (!status) return;
  status.replaceChildren();
  const badge = document.createElement("span");
  badge.className = "owner-badge";
  badge.textContent = "NEXION 소유자";
  const title = document.createElement("h3");
  title.textContent = "소유자 계정 — 참여 신청 불필요";
  const text = document.createElement("p");
  text.textContent = "등록 UUID, GitHub 3DPDKR 신원과 활성 세션이 확인되었습니다. 전체 연구 기록을 열람할 수 있습니다.";
  status.append(badge, title, text);
}

function showEmptyDownloadNotice() {
  const select = document.querySelector("#resourceSelect");
  if (!select || select.options.length) return;
  const option = document.createElement("option");
  option.textContent = "연결된 다운로드 파일 없음 — 아래 전체 연구 기록은 열람 가능";
  option.disabled = true;
  option.selected = true;
  select.append(option);
}

async function renderOwnerArchive() {
  if (location.hash !== "#workspace") return;
  const token = currentAccessToken();
  const card = document.querySelector("#ownerResearchCard");
  const archive = document.querySelector("#ownerResearchArchive");
  const count = document.querySelector("#ownerResearchCount");
  if (!token || !card || !archive || !count) return;

  const response = await fetch(`${SUPABASE_URL}/rest/v1/nexion_research?select=id,title,body,created_at&order=created_at.desc`, {
    headers: {
      apikey: PUBLISHABLE_KEY,
      Authorization: `Bearer ${token}`,
      Accept: "application/json"
    }
  });
  if (!response.ok) {
    console.error("Owner research archive request failed", response.status);
    return;
  }
  const records = await response.json();
  if (!Array.isArray(records) || records.length === 0) return;

  card.classList.remove("hidden");
  count.textContent = `총 ${records.length}건`;
  archive.replaceChildren();
  showOwnerStatus();
  showEmptyDownloadNotice();

  records.forEach((record, index) => {
    const details = document.createElement("details");
    details.className = "research-record";
    details.open = index === 0;
    const summary = document.createElement("summary");
    const title = document.createElement("span");
    const time = document.createElement("time");
    const body = document.createElement("div");
    title.textContent = record.title;
    time.dateTime = record.created_at;
    time.textContent = formatDate(record.created_at);
    body.className = "research-record-body";
    body.textContent = record.body || "본문 없음";
    summary.append(title, time);
    details.append(summary, body);
    archive.append(details);
  });
}

window.addEventListener("load", () => setTimeout(renderOwnerArchive, 400));
window.addEventListener("hashchange", () => setTimeout(renderOwnerArchive, 400));
document.addEventListener("click", (event) => {
  if (event.target.closest('[data-go="workspace"]')) {
    setTimeout(renderOwnerArchive, 400);
  }
});


const $ = s => document.querySelector(s);
async function api(url, method = "GET") {
  try {
    const r = await fetch(url, {method, signal: AbortSignal.timeout(8000)});
    if (!r.ok) throw new Error(r.status);
    return await r.json();
  } catch (e) {
    $("#msg").textContent = "라파와 통신하지 못했어요. app.py가 켜져 있는지 확인하세요.";
    throw e;
  }
}
let lastPhoto, previousBoxes;
function paint(s) {
  $("#shot").disabled = !s.camera_ok;
  $("#alarmState").textContent = s.alarm_state + (s.buzzer ? " · 소리 켜짐" : " · 무음");
  $("#beep").disabled = !s.buzzer;
  drawBoxes(s);
  if (s.last_photo && lastPhoto !== s.last_photo) {
    $("#msg").textContent = "사람 감지 사진 저장 완료 · " + s.last_photo;
    storage();
    if (!$("#gallery").hidden) loadGallery();
  }
  lastPhoto = s.last_photo;
  document.querySelectorAll(".device").forEach(el => {
    const on = s[el.dataset.d];
    el.classList.toggle("lit", on);
    el.querySelector('[data-a="off"]').classList.toggle("active", !on);
    el.querySelector('[data-a="on"]').classList.toggle("active", on);
  });
}

function drawBoxes(s) {
  const key = JSON.stringify([s.confirmed, s.boxes]);
  if (key === previousBoxes) return;
  previousBoxes = key;
  const layer = $("#boxes");
  layer.style.setProperty("--mark", s.confirmed ? "#45ffab" : "#ffd65c");
  layer.replaceChildren(...s.boxes.map(([x,y,w,h,score]) => {
    const box = document.createElement("div");
    box.className = "person";
    Object.assign(box.style, {left:x*100+"%",top:y*100+"%",width:w*100+"%",height:h*100+"%"});
    const tag = document.createElement("span");
    tag.textContent = "사람 " + score + "%";
    if (x > .75) Object.assign(tag.style,{left:"auto",right:"0"});
    box.append(tag);
    return box;
  }));
}
document.querySelectorAll(".device [data-a]").forEach(b => b.onclick = async () =>
  paint(await api(`/control/${b.closest(".device").dataset.d}/${b.dataset.a}`, "POST")));
$("#beep").onclick = () => api("/beep", "POST");

const dialog = $("#deleteDialog");
let snapshot = [], selected = [], version = 0;
async function storage(full = false) {
  const id = ++version;
  let info;
  try {
    info = await api(full ? "/photo-storage" : "/photo-storage?summary=1");
  } catch {
    return;
  }
  if (id !== version) return;
  $("#path").textContent = info.path;
  $("#usage").textContent = info.count + "장 · " + (info.size/1000000).toFixed(2) + " MB";
  $("#cleanup").disabled = !info.count;
  return info.names;
}
function previewDelete(reset=false) {
  const files = snapshot.filter(n => $("#scope").value === "all" || n.startsWith("auto_"));
  const input = $("#amount");
  input.max = files.length;
  if (reset) input.value = files.length || "";
  $("#available").textContent = "/ " + files.length + "장";
  selected = input.value && input.validity.valid ? files.slice(0, Number(input.value)) : [];
  $("#confirmDelete").disabled = !selected.length;
  $("#summary").textContent = selected.length ? "오래된 사진 " + selected.length + "장을 영구 삭제합니다. 복구할 수 없습니다." : files.length ? "삭제할 장수를 확인하세요." : "삭제할 자동 촬영 사진이 없습니다.";
}
$("#cleanup").onclick = async () => {
  const names = await storage(true);
  if (!names?.length) return;
  snapshot = names;
  $("#scope").value = "auto";
  previewDelete(true);
  dialog.showModal();
};
dialog.onclose = () => { snapshot = []; selected = []; };
$("#scope").onchange = () => previewDelete(true);
$("#amount").oninput = () => previewDelete();
$("#cancelDelete").onclick = () => dialog.close();
$("#confirmDelete").onclick = async () => {
  const names = selected.slice();
  if (!names.length) return;
  $("#confirmDelete").disabled = true;
  try {
    const res = await fetch("/photo-storage/delete", {method:"POST",headers:{"Content-Type":"application/json","X-Photo-Action":"delete"},body:JSON.stringify({names})});
    if (!res.ok) throw Error();
    $("#deleteResult").textContent = (await res.json()).deleted + "장을 삭제했습니다.";
    $("#msg").textContent = "";
  } catch {
    $("#deleteResult").textContent = "삭제를 완료하지 못했습니다. 사진 목록을 다시 확인하세요.";
  } finally {
    dialog.close();
    storage();
    if (!$("#gallery").hidden) loadGallery();
  }
};
storage();

const gallery = $("#gallery");
const pages = $("#pages");
let cursors = [""];
let nextCursor = "";
let galleryRequest;

async function loadGallery(reset = true) {
  if (reset) cursors = [""];
  galleryRequest?.abort();
  const controller = new AbortController();
  galleryRequest = controller;
  $("#prev").disabled = $("#next").disabled = true;
  try {
    const response = await fetch("/photos?before=" + encodeURIComponent(cursors.at(-1)),
                                 {signal: controller.signal});
    if (!response.ok) throw Error();
    const {names, more} = await response.json();
    if (controller.signal.aborted || gallery.hidden) return;
    gallery.replaceChildren(...names.map(name => {
      const link = document.createElement("a");
      link.href = "/photos/" + encodeURIComponent(name);
      link.target = "_blank";
      const img = new Image();
      img.loading = "lazy";
      img.alt = name;
      img.src = link.href;
      link.append(img);
      return link;
    }));
    if (!names.length) gallery.textContent = "아직 저장된 사진이 없어요.";
    nextCursor = names.at(-1);
    $("#page").textContent = cursors.length + "쪽";
    $("#prev").disabled = cursors.length === 1;
    $("#next").disabled = !more;
    pages.hidden = !more && cursors.length === 1;
  } catch (error) {
    if (!controller.signal.aborted) gallery.textContent = "사진 목록을 다시 열어 주세요.";
  }
}
$("#prev").onclick = () => { cursors.pop(); loadGallery(false); };
$("#next").onclick = () => { cursors.push(nextCursor); loadGallery(false); };
$("#shot").onclick = async () => {
  const {name} = await api("/capture", "POST");
  $("#msg").textContent = `${name} 저장했어요.`;
  storage();
    if (!$("#gallery").hidden) loadGallery();
};
$("#show").onclick = () => {
  const g = $("#gallery");
  g.hidden = !g.hidden;
  $("#show").textContent = g.hidden ? "저장된 사진 보기" : "사진 닫기";
  if (!g.hidden) return loadGallery();
  galleryRequest?.abort();
  g.replaceChildren();
  pages.hidden = true;
  cursors = [""];

};
const camera = $("#cam");
let retryTimer, pollTimer, lastStorage = Date.now();
let polling = false, stopped = false;
function connect() {
  clearTimeout(retryTimer);
  if (!stopped && !document.hidden) camera.src = camera.dataset.src;
}
camera.onerror = () => {
  clearTimeout(retryTimer);
  if (!stopped && !document.hidden) retryTimer = setTimeout(connect, 2000);
};

async function poll() {
  if (stopped || document.hidden || polling) return;
  polling = true;
  try {
    const s = await api("/status");
    if (stopped) return;
    $("#dist").textContent = s.distance;
    paint(s);
    if (Date.now() - lastStorage >= 10000 && !dialog.open) {
      lastStorage = Date.now();
      storage();
    }
  } catch (e) {
    previousBoxes = null;
    $("#boxes").replaceChildren();
    $("#alarmState").textContent = "연결 대기 중";
  } finally {
    polling = false;
    if (!stopped && !document.hidden) pollTimer = setTimeout(poll, 250);
  }
}
function visibility() {
  if (stopped) return;
  clearTimeout(pollTimer);
  clearTimeout(retryTimer);
  if (document.hidden) {
    camera.removeAttribute("src");
    return;
  }
  connect();
  poll();
}
document.addEventListener("visibilitychange", visibility);
visibility();

const shutdownDialog = $("#shutdownDialog");
const shutdownButtons = shutdownDialog.querySelectorAll("[data-stop]");
$("#settings").onclick = () => {
  $("#shutdownError").textContent = "";
  shutdownDialog.showModal();
};
shutdownDialog.onclick = event => {
  if (event.target !== shutdownDialog) return;
  const r = shutdownDialog.getBoundingClientRect();
  if (event.clientX < r.left || event.clientX > r.right ||
      event.clientY < r.top || event.clientY > r.bottom) shutdownDialog.close();
};

async function requestShutdown(action) {
  const power = action === "poweroff";
  const prompt = power
    ? "프로그램과 라즈베리파이를 모두 종료할까요? SSH도 끊기며 다시 사용하려면 전원을 켜야 합니다."
    : "프로그램만 종료할까요? 감지와 촬영이 중단되며 라즈베리파이는 켜져 있습니다.";
  if (!window.confirm(prompt)) return;
  shutdownButtons.forEach(button => button.disabled = true);
  try {
    const response = await fetch("/shutdown/" + action, {
      method: "POST",
      headers: {"X-Pi-Action": "shutdown"},
      signal: AbortSignal.timeout(8000)
    });
    if (response.status !== 202) {
      const result = await response.json();
      $("#shutdownError").textContent = result.error || "종료 요청을 처리하지 못했습니다.";
      return;
    }
    stopped = true;
    clearTimeout(pollTimer);
    clearTimeout(retryTimer);
    galleryRequest?.abort();
    camera.removeAttribute("src");
    shutdownDialog.close();
    const notice = document.createElement("p");
    notice.setAttribute("role", "status");
    notice.textContent = power ? "프로그램과 라파 종료를 요청했습니다." :
      "프로그램 종료를 요청했습니다. 서버를 다시 실행한 뒤 새로고침하세요.";
    document.body.replaceChildren(notice);
  } catch {
    $("#shutdownError").textContent = "응답을 확인하지 못했습니다. 장치 상태를 확인하세요.";
  } finally {
    shutdownButtons.forEach(button => button.disabled = false);
  }
}
shutdownButtons.forEach(button => {
  button.onclick = () => requestShutdown(button.dataset.stop);
});

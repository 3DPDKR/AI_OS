const button = document.querySelector("#swarmDemoButton");
const status = document.querySelector("#swarmDemoStatus");
const nodeA = document.querySelector('[data-node="a"]');
const nodeB = document.querySelector('[data-node="b"]');

if (button && status && nodeA && nodeB) {
  let failed = false;
  button.addEventListener("click", () => {
    failed = !failed;
    nodeA.classList.toggle("offline", failed);
    nodeB.classList.toggle("reassigned", failed);
    nodeA.querySelector("strong").textContent = failed ? "오프라인" : "탐색 담당";
    nodeB.querySelector("strong").textContent = failed ? "탐색 재배정" : "대기";
    status.textContent = failed
      ? "장애 감지: NEX-A의 탐색 작업을 NEX-B에 다시 배정했습니다. 실제 장비 명령은 0건입니다."
      : "정상 상태: NEX-A가 탐색 작업을 맡고 NEX-B는 대기합니다.";
    button.textContent = failed ? "정상 상태로 초기화" : "장애 발생 재현";
  });
}

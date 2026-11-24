/* 第五轮示例交互：只做演示，不调用任何服务 */

(function () {
  var textarea = document.getElementById("answer");
  var count = document.getElementById("word-count");
  var send = document.getElementById("send");
  var scroll = document.getElementById("chat-scroll");

  if (scroll) {
    scroll.scrollTop = scroll.scrollHeight;
  }

  if (textarea && count) {
    var sync = function () {
      count.textContent = textarea.value.trim().length + " 字";
    };
    textarea.addEventListener("input", sync);
    sync();
  }

  if (textarea && send && scroll) {
    send.addEventListener("click", function () {
      var text = textarea.value.trim();
      if (!text) return;

      var candidate = document.createElement("div");
      candidate.className = "msg msg-candidate";
      candidate.innerHTML =
        '<div class="bubble bubble-candidate"></div>' +
        '<div class="msg-avatar msg-avatar-user">我</div>';
      candidate.querySelector(".bubble").textContent = text;
      scroll.appendChild(candidate);

      textarea.value = "";
      count.textContent = "0 字";

      var next = document.createElement("div");
      next.className = "msg";
      next.innerHTML =
        '<div class="msg-avatar">面</div>' +
        '<div class="bubble bubble-interviewer">' +
        '<span class="bubble-tag">问题</span>' +
        "<p>如果缓存和数据库短暂不一致，你会让业务先读到旧数据吗？说说你的取舍。</p>" +
        "</div>";
      scroll.appendChild(next);
      scroll.scrollTop = scroll.scrollHeight;
    });
  }

  var range = document.getElementById("round-range");
  var rangeOut = document.getElementById("round-output");
  var rangeSummary = document.getElementById("round-summary");
  if (range && rangeOut) {
    var syncRange = function () {
      rangeOut.textContent = range.value + " 轮";
      if (rangeSummary) rangeSummary.textContent = range.value + " 轮";
    };
    range.addEventListener("input", syncRange);
    syncRange();
  }

  var toggle = document.querySelector(".switch");
  if (toggle) {
    toggle.addEventListener("click", function () {
      toggle.classList.toggle("is-on");
    });
  }

  var sidebar = document.querySelector(".sidebar");
  var menuToggle = document.getElementById("menu-toggle");
  var scrim = document.getElementById("sidebar-scrim");

  function closeSidebar() {
    if (sidebar) sidebar.classList.remove("is-open");
    if (scrim) scrim.classList.remove("is-open");
  }

  if (menuToggle && sidebar) {
    menuToggle.addEventListener("click", function () {
      var open = sidebar.classList.toggle("is-open");
      if (scrim) scrim.classList.toggle("is-open", open);
    });
  }

  if (scrim) {
    scrim.addEventListener("click", closeSidebar);
  }

  if (sidebar) {
    sidebar.querySelectorAll("a").forEach(function (link) {
      link.addEventListener("click", closeSidebar);
    });
  }

  var customOpen = document.getElementById("custom-open");
  var customModal = document.getElementById("custom-modal");
  if (customOpen && customModal) {
    customOpen.addEventListener("click", function () {
      if (typeof customModal.showModal === "function") customModal.showModal();
      else customModal.setAttribute("open", "");
    });
  }
})();
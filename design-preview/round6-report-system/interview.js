/* 作答页：当前题主导，不支持回溯历史题 */

(function () {
  var TOTAL = 8;

  var rounds = [
    {
      label: "自我介绍",
      tag: "开场 · 第 1 题",
      q: "先做个自我介绍，重点讲讲与你目标岗位相关的经历。",
      a: "已作答"
    },
    {
      label: "项目介绍",
      tag: "项目深挖 · 第 2 题",
      q: "介绍一个你负责的项目，重点说说你个人做了哪些事。",
      a: "已作答"
    },
    {
      label: "项目深挖",
      tag: "项目深挖 · 第 3 题",
      q: "说说这个幂等校验具体怎么做的？为什么选这个方案，而不是在数据库层加唯一索引？"
    }
  ];

  var followups = [
    "如果并发再翻一倍，你会怎么扩展这套方案？",
    "线上真的出现重复报名时，你会怎么定位和处理？",
    "这个方案有什么代价？你后来有没有调整过？"
  ];

  var current = rounds.length - 1;

  var qIndex = document.getElementById("q-index");
  var qTag = document.getElementById("q-tag");
  var qCount = document.getElementById("q-count");
  var qTitle = document.getElementById("q-title");
  var roundText = document.getElementById("round-text");
  var chatProgress = document.getElementById("chat-progress");
  var focusScroll = document.getElementById("focus-scroll");

  var evalStatus = document.getElementById("eval-status");
  var textarea = document.getElementById("answer");
  var count = document.getElementById("word-count");
  var send = document.getElementById("send");

  var ring = document.getElementById("ring");
  var ringText = document.getElementById("ring-text");
  var answeredCopy = document.getElementById("answered-copy");
  var remainCopy = document.getElementById("remain-copy");

  function pad(n) {
    return n < 10 ? "0" + n : String(n);
  }

  function answeredCount() {
    var n = 0;
    for (var i = 0; i < rounds.length; i++) {
      if (rounds[i].a) n++;
    }
    return n;
  }

  function render() {
    var round = rounds[current];
    qIndex.textContent = "第 " + (current + 1) + " 题";
    qTag.textContent = round.tag;
    qCount.textContent = pad(current + 1) + " / " + pad(TOTAL);
    qTitle.textContent = round.q;
    roundText.textContent = "第 " + (current + 1) + " / " + TOTAL + " 题";

    var done = answeredCount();
    var percent = Math.round((done / TOTAL) * 100);
    ring.style.setProperty("--p", percent);
    ringText.textContent = current + 1 + "/" + TOTAL;
    answeredCopy.textContent = "已回答 " + done + " 题";
    remainCopy.textContent =
      "当前第 " + (current + 1) + " 题 · 共 " + TOTAL + " 题";
    chatProgress.style.width = percent + "%";

    if (focusScroll) focusScroll.scrollTop = 0;
    if (textarea) {
      textarea.value = "";
      count.textContent = "0 字";
    }
  }

  function syncCount() {
    count.textContent = textarea.value.trim().length + " 字";
  }

  if (textarea && count) {
    textarea.addEventListener("input", syncCount);
  }

  if (textarea && send) {
    textarea.addEventListener("keydown", function (event) {
      if (event.key === "Enter" && !event.shiftKey) {
        event.preventDefault();
        send.click();
      }
    });
  }

  if (send) {
    send.addEventListener("click", function () {
      var text = textarea.value.trim();
      if (!text) return;

      rounds[current].a = text;
      textarea.value = "";
      count.textContent = "0 字";

      evalStatus.hidden = false;
      send.disabled = true;

      setTimeout(function () {
        evalStatus.hidden = true;
        send.disabled = false;

        if (current + 1 < TOTAL) {
          var next = current + 1;
          rounds.push({
            label: "技术问答",
            tag: "技术问答 · 第 " + (next + 1) + " 题",
            q: followups[(next - 3) % followups.length]
          });
          current = next;
          render();
        }
      }, 1400);
    });
  }

  var toggle = document.querySelector(".switch");
  if (toggle) {
    toggle.addEventListener("click", function () {
      toggle.classList.toggle("is-on");
    });
  }

  render();
})();
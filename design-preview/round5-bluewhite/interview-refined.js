/* 改进版作答页：当前题主导 + 轮次索引 + 固定的评估状态 */

(function () {
  var TOTAL = 8;

  var rounds = [
    {
      label: "自我介绍",
      tag: "开场 · 第 1 题",
      q: "先做个自我介绍，重点讲讲与你目标岗位相关的经历。",
      a: "我有三年后端开发经验，主要做 Java 服务和数据存储，最近一年负责活动报名系统的接口与库存校验。"
    },
    {
      label: "项目介绍",
      tag: "项目深挖 · 第 2 题",
      q: "介绍一个你负责的项目，重点说说你个人做了哪些事。",
      a: "我参与了一个活动报名平台，主要负责报名接口、库存校验和数据存储。高峰期重复请求比较多，我在写入路径加了幂等校验。"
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

  var chips = document.getElementById("round-chips");
  var qIndex = document.getElementById("q-index");
  var qTag = document.getElementById("q-tag");
  var qCount = document.getElementById("q-count");
  var qTitle = document.getElementById("q-title");
  var roundText = document.getElementById("round-text");
  var chatProgress = document.getElementById("chat-progress");

  var readonly = document.getElementById("answer-readonly");
  var prevAnswer = document.getElementById("prev-answer");
  var prevLabel = document.getElementById("prev-label");
  var prevText = document.getElementById("prev-text");
  var logList = document.getElementById("log-list");

  var composer = document.getElementById("composer");
  var answeredBar = document.getElementById("answered-bar");
  var answeredText = document.getElementById("answered-text");
  var backCurrent = document.getElementById("back-current");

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
    chips.innerHTML = "";
    rounds.forEach(function (round, i) {
      var chip = document.createElement("button");
      chip.type = "button";
      chip.className = "round-chip" + (i === current ? " is-active" : "");
      chip.textContent = "第 " + (i + 1) + " 题";
      chip.addEventListener("click", function () {
        current = i;
        render();
      });
      chips.appendChild(chip);
    });

    var round = rounds[current];
    qIndex.textContent = "第 " + (current + 1) + " 题";
    qTag.textContent = round.tag;
    qCount.textContent = pad(current + 1) + " / " + pad(TOTAL);
    qTitle.textContent = round.q;


    var isHistory = Boolean(round.a);
    readonly.hidden = !isHistory;
    composer.hidden = isHistory;
    answeredBar.hidden = !isHistory;
    if (isHistory) {
      readonly.textContent = round.a;
      answeredText.textContent = "第 " + (current + 1) + " 题已作答 · 当前查看历史记录";
    }

    if (current > 0) {
      var prev = rounds[current - 1];
      prevAnswer.hidden = false;
      prevLabel.textContent = "第 " + current + " 题 · " + prev.label;
      prevText.textContent = prev.a || "（未作答）";
    } else {
      prevAnswer.hidden = true;
    }

    logList.innerHTML = "";
    rounds.slice(0, current + 1).forEach(function (item, i) {
      var wrap = document.createElement("div");
      wrap.className = "log-item";
      var title = document.createElement("b");
      title.textContent = "第 " + (i + 1) + " 题 · " + item.label;
      var question = document.createElement("p");
      question.textContent = item.q;
      wrap.appendChild(title);
      wrap.appendChild(question);
      if (item.a) {
        var answer = document.createElement("p");
        answer.className = "log-answer";
        answer.textContent = "回答：" + item.a;
        wrap.appendChild(answer);
      }
      logList.appendChild(wrap);
    });

    var done = answeredCount();
    var latest = rounds.length - 1;
    var percent = Math.round((done / TOTAL) * 100);
    ring.style.setProperty("--p", percent);
    ringText.textContent = latest + 1 + "/" + TOTAL;
    answeredCopy.textContent = "已回答 " + done + " 题";
    remainCopy.textContent =
      "当前第 " + (latest + 1) + " 题 · 共 " + TOTAL + " 题";
    chatProgress.style.width = percent + "%";
    roundText.textContent = "第 " + (latest + 1) + " / " + TOTAL + " 题";

    document.getElementById("focus-scroll").scrollTop = 0;
    if (!isHistory) {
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
            label: next < 3 ? ["自我介绍", "项目介绍", "项目深挖"][next] : "技术问答",
            tag: "技术问答 · 第 " + (next + 1) + " 题",
            q: followups[(next - 3 + followups.length) % followups.length]
          });
          current = next;
          render();
        }
      }, 1400);
    });
  }

  if (backCurrent) {
    backCurrent.addEventListener("click", function () {
      current = rounds.length - 1;
      render();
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
/* 面试页三版方案共用：题目流式输出 + 提交推进 */

(function () {
  var TOTAL = 8;
  var topics = ["自我介绍", "项目深挖", "项目深挖", "技术问答", "系统设计", "算法", "行为面", "反问"];
  var questions = [
    "先做个自我介绍，重点讲讲与你目标岗位相关的经历。",
    "介绍一个你负责的项目，重点说说你个人做了哪些事。",
    "说说这个幂等校验具体怎么做的？为什么选这个方案，而不是在数据库层加唯一索引？",
    "如果并发再翻一倍，你会怎么扩展这套方案？",
    "线上真的出现重复报名时，你会怎么定位和处理？",
    "这个方案有什么代价？你后来有没有调整过？",
    "如果让你重新设计这套链路，你会先改哪一步？",
    "最后，你还有什么想问我的？"
  ];

  var current = 2;
  var answered = 2;
  var streaming = false;

  function pad(n) {
    return n < 10 ? "0" + n : String(n);
  }

  function setAll(selector, text) {
    document.querySelectorAll(selector).forEach(function (el) {
      el.textContent = text;
    });
  }

  function setControlsDisabled(disabled) {
    document.querySelectorAll("[data-answer]").forEach(function (el) {
      el.disabled = disabled;
    });
    document.querySelectorAll("[data-send]").forEach(function (el) {
      el.disabled = disabled;
    });
  }

  function renderMeta() {
    var no = current + 1;
    setAll("[data-q-no]", "第 " + no + " 题");
    setAll("[data-q-no-pad]", pad(no));
    setAll("[data-q-count]", pad(no) + " / " + pad(TOTAL));
    setAll("[data-round]", "第 " + no + " / " + TOTAL + " 题");
    setAll("[data-q-topic]", topics[current]);
    setAll("[data-answered]", "已作答 " + answered + " 题");

    var percent = Math.round((answered / TOTAL) * 100);
    document.querySelectorAll("[data-progress]").forEach(function (el) {
      el.style.width = percent + "%";
    });
    document.querySelectorAll("[data-ring]").forEach(function (el) {
      el.style.setProperty("--p", percent);
      var label = el.querySelector("b");
      if (label) label.textContent = no + "/" + TOTAL;
    });
  }

  function clearQuestion() {
    document.querySelectorAll("[data-q-text]").forEach(function (el) {
      el.textContent = "";
    });
  }

  function streamQuestion(text, done) {
    var targets = document.querySelectorAll("[data-q-text]");
    if (!targets.length) {
      if (done) done();
      return;
    }

    streaming = true;
    setControlsDisabled(true);
    targets.forEach(function (el) {
      el.textContent = "";
      el.classList.add("is-streaming");
    });

    var index = 0;
    var timer = window.setInterval(function () {
      index += 1;
      var slice = text.slice(0, index);
      targets.forEach(function (el) {
        el.textContent = slice;
      });

      if (index >= text.length) {
        window.clearInterval(timer);
        targets.forEach(function (el) {
          el.classList.remove("is-streaming");
        });
        streaming = false;
        setControlsDisabled(false);
        if (done) done();
      }
    }, 18);
  }

  function clearAnswer() {
    document.querySelectorAll("[data-answer]").forEach(function (el) {
      el.value = "";
    });
    setAll("[data-count]", "0 字");
  }

  document.querySelectorAll("[data-answer]").forEach(function (textarea) {
    textarea.addEventListener("input", function () {
      setAll("[data-count]", textarea.value.trim().length + " 字");
    });
    textarea.addEventListener("keydown", function (event) {
      if (event.key === "Enter" && !event.shiftKey) {
        event.preventDefault();
        var button = document.querySelector("[data-send]");
        if (button && !button.disabled) button.click();
      }
    });
  });

  var send = document.querySelector("[data-send]");
  var evalBar = document.querySelector("[data-eval]");

  if (send) {
    send.addEventListener("click", function () {
      if (streaming || send.disabled) return;
      var textarea = document.querySelector("[data-answer]");
      if (!textarea || !textarea.value.trim()) return;

      answered = current + 1;
      clearAnswer();
      setControlsDisabled(true);
      if (evalBar) evalBar.hidden = false;

      window.setTimeout(function () {
        if (evalBar) evalBar.hidden = true;

        if (current + 1 < TOTAL) {
          current += 1;
          renderMeta();
          clearQuestion();
          streamQuestion(questions[current], function () {
            var next = document.querySelector("[data-answer]");
            if (next) next.focus();
          });
        }
      }, 1200);
    });
  }

  renderMeta();
  clearQuestion();
  streamQuestion(questions[current], function () {
    var first = document.querySelector("[data-answer]");
    if (first) first.focus();
  });
})();
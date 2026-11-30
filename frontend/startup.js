/* 启动救援层保持旧语法，在业务脚本解析失败或样式缺失时仍能显示原因。 */
(function () {
  "use strict";
  var complete = false;
  var failed = false;
  var failure = "";
  var stage = "等待本地接口";
  var timer;

  function request(method, args) {
    if (window.DataBodyTransport) return window.DataBodyTransport(method, args);
    if (window.pywebview && window.pywebview.api) return window.pywebview.api[method].apply(null, args);
    return Promise.reject(new Error("本地接口尚未连接，请使用 EXE 启动工具。"));
  }
  function withTimeout(promise, milliseconds, message) {
    return new Promise(function (resolve, reject) {
      var timeout = setTimeout(function () { reject(new Error(message)); }, milliseconds);
      promise.then(function (value) { clearTimeout(timeout); resolve(value); },
        function (error) { clearTimeout(timeout); reject(error); });
    });
  }
  function call(method, args) {
    return request(method, args || []).then(function (response) {
      if (!response || !response.ok) throw new Error(response && response.error || "本地操作未完成");
      return response.data;
    });
  }
  function localReport() {
    return "数据体工具网页诊断\n阶段：" + stage + "\n错误：" + (failure || "用户打开诊断") +
      "\n浏览器：" + navigator.userAgent + "\n\n完整日志位于 %LOCALAPPDATA%\\bb-ee-databody-tool\\launch.log";
  }
  function showDiagnostics() {
    var existing = document.getElementById("diagnostic-panel");
    if (existing) { existing.style.display = "block"; return; }
    var panel = document.createElement("section");
    panel.id = "diagnostic-panel";
    panel.setAttribute("role", "dialog");
    panel.setAttribute("aria-label", "诊断信息");
    panel.style.cssText = "position:fixed;z-index:10000;top:8%;left:8%;right:8%;padding:22px;background:white;color:#243148;border:2px solid #315cd5;border-radius:8px;box-shadow:0 5px 50px #888;font:14px Microsoft YaHei UI,sans-serif;";
    var heading = document.createElement("h2");
    heading.textContent = "诊断信息";
    panel.appendChild(heading);
    var explanation = document.createElement("p");
    explanation.textContent = "复制以下信息发给作者，便于定位问题。浏览器模式的控制窗口也可复制完整日志。";
    panel.appendChild(explanation);
    var text = document.createElement("textarea");
    text.readOnly = true;
    text.value = localReport();
    text.style.cssText = "width:100%;height:230px;margin:12px 0;box-sizing:border-box;";
    panel.appendChild(text);
    var copy = document.createElement("button");
    copy.textContent = "复制诊断信息";
    copy.onclick = function () {
      text.focus(); text.select();
      copy.textContent = document.execCommand("copy") ? "已复制" : "请按 Ctrl+C 复制";
    };
    panel.appendChild(copy);
    var close = document.createElement("button");
    close.textContent = "关闭";
    close.onclick = function () { panel.style.display = "none"; };
    panel.appendChild(close);
    document.body.appendChild(panel);
    if (window.Promise) {
      withTimeout(call("get_diagnostics"), 2500, "诊断接口未响应").then(function (report) {
        text.value = localReport() + "\n\n" + report;
      }, function () {});
    }
  }
  function fail(message) {
    var firstFailure = !failed;
    if (firstFailure) failure = String(message);
    failed = true;
    clearTimeout(timer);
    if (document.body) {
      if (!complete) {
        var workspace = document.getElementById("workspace");
        workspace.setAttribute("aria-busy", "false");
        workspace.textContent = "";
        var section = document.createElement("section");
        section.style.cssText = "padding:32px;font:16px Microsoft YaHei UI,sans-serif;color:#243148;background:white;";
        var heading = document.createElement("h1");
        heading.textContent = "工具未能完成载入";
        section.appendChild(heading);
        var reason = document.createElement("p");
        reason.textContent = stage + "：" + failure;
        reason.style.cssText = "margin:18px 0;white-space:pre-wrap;word-break:break-word;";
        section.appendChild(reason);
        var help = document.createElement("p");
        help.textContent = "可从便携包的“浏览器兼容模式.cmd”打开，或运行 EXE 并添加 --browser 参数。建议使用 Chrome、Edge 或 Firefox。";
        section.appendChild(help);
        var diagnostics = document.createElement("button");
        diagnostics.textContent = "查看并复制诊断信息";
        diagnostics.onclick = showDiagnostics;
        section.appendChild(diagnostics);
        var retry = document.createElement("button");
        retry.textContent = "重新载入";
        retry.onclick = function () { location.reload(); };
        section.appendChild(retry);
        workspace.appendChild(section);
      } else showDiagnostics();
    }
    if (firstFailure && window.Promise) {
      call("report_frontend_error", [stage + ": " + failure]).catch(function () {});
    }
  }
  window.addEventListener("error", function (event) {
    var resource = event.target && (event.target.src || event.target.href);
    fail(resource ? "资源加载失败：" + resource.split("/").pop() : event.message || "网页脚本执行失败");
  }, true);
  window.addEventListener("unhandledrejection", function (event) {
    fail(event.reason && event.reason.message || String(event.reason));
  });
  window.DataBodyStartup = {
    call: call,
    withTimeout: withTimeout,
    fail: fail,
    stage: function (value) { if (!failed) stage = value; },
    ready: function () {
      if (failed) throw new Error(failure);
      var canvas = window.getComputedStyle(document.documentElement).getPropertyValue("--canvas");
      if (!canvas) throw new Error("页面样式未能载入，或当前浏览器内核过旧。");
      return call("frontend_ready").then(function () {
        complete = true; clearTimeout(timer); stage = "已载入";
        var controls = document.querySelectorAll(".app-header button, .app-header select");
        for (var index = 0; index < controls.length; index++) controls[index].disabled = false;
      });
    },
    onReady: function (start) {
      var started = false;
      function attempt() {
        if (failed) return;
        if (!started && (window.DataBodyTransport || window.pywebview && window.pywebview.api)) {
          started = true;
          start();
        }
      }
      window.addEventListener("pywebviewready", attempt);
      document.addEventListener("DOMContentLoaded", attempt);
      attempt();
    }
  };
  document.addEventListener("DOMContentLoaded", function () {
    document.getElementById("diagnostic-button").onclick = showDiagnostics;
    if (failed) { fail(failure); return; }
    if (!window.Promise || !window.fetch && window.DataBodyTransport) {
      fail("当前浏览器内核过旧，请改用 Chrome、Edge 或 Firefox。");
      return;
    }
    timer = setTimeout(function () { fail("等待超过 20 秒，本地接口或页面资源未能完成载入。"); }, 20000);
  });
})();

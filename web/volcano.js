"use strict";
/* Volcano Protocol — in-browser simulation (miniature of CONTRACT.md rules).
   Not byte-identical to the Python core. Deterministic per seed. */
(function () {
  var CAPACITY = 100, DRAIN = 6, UPSTREAM_CAP = 60;
  var VENT1 = 0.60, VENT2 = 0.80, ERUPT = 1.00;
  var reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  function mulberry32(a) {
    return function () {
      a |= 0; a = (a + 0x6D2B79F5) | 0;
      var t = Math.imul(a ^ (a >>> 15), 1 | a);
      t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }
  function inflow(scenario, tick, rng) {
    var jitter = 0.8 + rng() * 0.4;
    switch (scenario) {
      case "steady": return DRAIN * jitter;
      case "accumulating": return (DRAIN * 1.25 + tick * 0.012) * jitter;
      case "surge": return (tick >= 40 && tick < 55 ? DRAIN * 4.2 : DRAIN * 0.9) * jitter;
      case "pulsing": return (tick % 30 < 8 ? DRAIN * 2.6 : DRAIN * 0.55) * jitter;
      case "chronic": return DRAIN * 2.1 * jitter;
      default: return DRAIN * jitter;
    }
  }

  var els = {};
  ["loading","app","scenario","seed","play-pause","step","reset","volcano-canvas",
   "status","pressure-gauge","pressure-fill","counter-pressure","counter-capacity",
   "ash-note","counter-tick","counter-completed","counter-lost","counter-vented",
   "counter-eruptions","counter-peak","counter-stored","counter-lava","event-log"
  ].forEach(function (id) { els[id] = document.getElementById(id); });

  var S;
  function policy() {
    return document.querySelector('input[name="policy"]:checked').value;
  }
  function reset() {
    S = { tick: 0, stored: 0, upstream: 0, completed: 0, lost: 0, vented: 0,
          eruptions: 0, peak: 0, lava: 0, lavaClog: 0, ash: 0,
          rng: mulberry32(parseInt(els.seed.value, 10) || 0),
          status: "calm", event: "Reset. Same seed replays the same inflow.",
          eruptFlash: 0, ventFlash: 0 };
    draw(); render();
  }

  function step() {
    var pol = policy(), scen = els.scenario.value;
    var arriving = inflow(scen, S.tick, S.rng);
    var downstream = 0, event = null;
    // Ash degrades downstream; cooling lava partly clogs it.
    var capacityFactor = Math.max(0.35, 1 - S.ash) * Math.max(0.7, 1 - S.lavaClog);
    var drain = DRAIN * capacityFactor;
    S.ash *= 0.94; S.lavaClog *= 0.9;
    S.status = "calm";

    if (pol === "steady") {
      S.upstream += arriving;
      var admitted = Math.min(S.upstream, drain);
      S.upstream -= admitted; downstream += admitted; S.completed += admitted;
      if (S.upstream > UPSTREAM_CAP) {
        var shed = S.upstream - UPSTREAM_CAP;
        S.upstream = UPSTREAM_CAP; S.lost += shed;
        event = "Steady backpressure shed " + shed.toFixed(1) + " past the upstream cap (counted as lost).";
        S.status = "shedding upstream";
      } else if (S.upstream > 1) S.status = "backpressured — work waiting upstream";
      S.stored = S.upstream;
    } else {
      S.stored += arriving;
      var pressure = S.stored / CAPACITY;
      // Vents: bounded, counted release at thresholds.
      if (pressure >= VENT1) {
        var rate = pressure >= VENT2 ? 3.5 : 2;
        var vented = Math.min(S.stored, rate);
        S.stored -= vented; S.vented += vented; S.ventFlash = 3;
        S.status = "venting";
        event = "Vents open at " + Math.round(pressure * 100) + "% pressure: shed " +
                vented.toFixed(1) + " (counted, never silent).";
      }
      // Eruption: catastrophic flush, fraction lost, ash afterwards.
      if (S.stored / CAPACITY >= ERUPT) {
        var flushed = S.stored * 0.75;
        var lostNow = flushed * 0.25, doneNow = flushed - lostNow;
        S.stored -= flushed; S.lost += lostNow; S.completed += doneNow;
        downstream += doneNow; S.eruptions += 1; S.ash = Math.min(0.65, S.ash + 0.55);
        S.eruptFlash = 6; S.status = "ERUPTING";
        event = "ERUPTION: flushed " + flushed.toFixed(1) + " downstream at once, " +
                lostNow.toFixed(1) + " lost, ash fall degrading capacity.";
      }
      // Normal drain; a slice goes through the slow lava channel.
      var drained = Math.min(S.stored, drain);
      S.stored -= drained; S.completed += drained; downstream += drained;
      var lavaNow = drained * 0.2;
      S.lava += lavaNow; S.lavaClog = Math.min(0.3, S.lavaClog + lavaNow * 0.01);
      if (S.status === "calm" && S.stored / CAPACITY >= 0.4) S.status = "pressure building";
      if (S.ash > 0.08 && S.status !== "ERUPTING") {
        S.status += " · ash fall degrading downstream";
      }
    }
    S.peak = Math.max(S.peak, downstream);
    S.capacityFactor = capacityFactor;
    if (event) S.event = event;
    S.tick += 1;
    if (S.eruptFlash > 0) S.eruptFlash -= 1;
    if (S.ventFlash > 0) S.ventFlash -= 1;
    draw(); render();
  }

  function render() {
    var pressure = S.stored / CAPACITY;
    var pct = Math.round(pressure * 100);
    els.status.textContent = "Status: " + S.status;
    els["pressure-fill"].style.width = Math.min(100, pct) + "%";
    els["pressure-gauge"].setAttribute("aria-valuenow", String(Math.min(100, pct)));
    els["counter-pressure"].textContent = pct + "%";
    var cap = Math.round((S.capacityFactor == null ? 1 : S.capacityFactor) * 100);
    els["counter-capacity"].textContent = cap + "%";
    els["ash-note"].textContent = S.ash > 0.08
      ? "(ash fall degrading downstream)" : "(no ash degradation)";
    els["counter-tick"].textContent = S.tick;
    els["counter-completed"].textContent = S.completed.toFixed(1);
    els["counter-lost"].textContent = S.lost.toFixed(1);
    els["counter-vented"].textContent = S.vented.toFixed(1);
    els["counter-eruptions"].textContent = S.eruptions;
    els["counter-peak"].textContent = S.peak.toFixed(1) + " / tick";
    els["counter-stored"].textContent = S.stored.toFixed(1);
    els["counter-lava"].textContent = S.lava.toFixed(1);
    els["event-log"].textContent = S.event;
  }

  function draw() {
    var c = els["volcano-canvas"], x = c.getContext("2d");
    var W = c.width, H = c.height, pressure = Math.min(1.15, S.stored / CAPACITY);
    x.clearRect(0, 0, W, H);
    // Sky ash
    if (S.ash > 0.05) {
      x.fillStyle = "rgba(190,180,170," + Math.min(0.8, S.ash) + ")";
      var n = reduced ? 24 : 70;
      for (var i = 0; i < n; i++) {
        var ax = (i * 97 + S.tick * (reduced ? 0 : 3)) % W;
        var ay = (i * 53 + S.tick * (reduced ? 0 : 5)) % 200;
        x.fillRect(ax, ay, 3, 3);
      }
      x.fillStyle = "#e8dccb"; x.font = "14px system-ui";
      x.fillText("ash fall — downstream degraded", 16, 24);
    }
    // Mountain cross-section
    x.beginPath();
    x.moveTo(90, 400); x.lineTo(310, 120); x.lineTo(360, 150); x.lineTo(410, 120);
    x.lineTo(630, 400); x.closePath();
    x.fillStyle = "#4a3428"; x.fill();
    x.strokeStyle = "#8a6a50"; x.lineWidth = 2; x.stroke();
    // Crater + conduit
    x.fillStyle = "#2a1c14"; x.fillRect(338, 128, 44, 150);
    // Magma chamber, fill = pressure
    x.save();
    x.beginPath(); x.ellipse(360, 330, 120, 52, 0, 0, Math.PI * 2); x.clip();
    x.fillStyle = "#241610"; x.fillRect(230, 270, 260, 120);
    var fillH = 104 * Math.min(1, pressure);
    var grad = x.createLinearGradient(0, 382 - fillH, 0, 382);
    grad.addColorStop(0, "#ffb03a"); grad.addColorStop(1, "#e63b1e");
    x.fillStyle = grad; x.fillRect(230, 382 - fillH, 260, fillH);
    x.restore();
    x.beginPath(); x.ellipse(360, 330, 120, 52, 0, 0, Math.PI * 2);
    x.strokeStyle = "#c98a5a"; x.stroke();
    // Magma column in conduit rises with pressure
    var colH = 150 * Math.min(1, pressure);
    x.fillStyle = "#ff7a33"; x.fillRect(346, 278 - colH, 28, colH);
    // Labels (words, not colour alone)
    x.fillStyle = "#f3e9dc"; x.font = "14px system-ui";
    x.fillText("magma chamber (backlog) " + Math.round(pressure * 100) + "%", 250, 412);
    x.fillText("vent", 176, 222); x.fillText("vent", 522, 222);
    x.fillStyle="#ffd9a0"; x.fillText("lava flow: slow irreversible writes", 430, 330); x.fillStyle="#f3e9dc";
    x.fillText("downstream →", 596, 412);
    // Vents
    x.strokeStyle = "#8a6a50"; x.lineWidth = 7;
    x.beginPath(); x.moveTo(290, 310); x.lineTo(215, 245); x.stroke();
    x.beginPath(); x.moveTo(430, 310); x.lineTo(505, 245); x.stroke();
    if (S.ventFlash > 0 || S.status.indexOf("venting") === 0) {
      x.fillStyle = "rgba(255,176,58,.85)";
      [[205,232],[515,232]].forEach(function (p) {
        x.beginPath(); x.arc(p[0], p[1], 13, 0, Math.PI * 2); x.fill();
      });
      x.fillStyle = "#ffd9a0"; x.fillText("VENTING", 322, 96);
    }
    // Lava flow down the right slope (width grows with lava writes)
    x.strokeStyle = "#e63b1e"; x.lineWidth = 4 + Math.min(10, S.lava * 0.08);
    x.beginPath(); x.moveTo(392, 138); x.quadraticCurveTo(500, 260, 612, 392); x.stroke();
    x.strokeStyle = "#ffb03a"; x.lineWidth = 2;
    x.beginPath(); x.moveTo(392, 138); x.quadraticCurveTo(500, 260, 612, 392); x.stroke();
    // Eruption plume
    if (S.eruptFlash > 0) {
      x.fillStyle = "rgba(230,59,30,.9)";
      for (var j = 0; j < (reduced ? 8 : 26); j++) {
        var ex = 360 + ((j * 37) % 121) - 60;
        var ey = 118 - ((j * 29 + (reduced ? 0 : S.tick * 7)) % 95);
        x.beginPath(); x.arc(ex, ey, 6 + (j % 4) * 3, 0, Math.PI * 2); x.fill();
      }
      x.fillStyle = "#fff"; x.font = "bold 26px system-ui";
      x.fillText("ERUPTING", 292, 44);
    }
  }

  var timer = null;
  function setPlaying(on) {
    if (on && !timer) timer = setInterval(step, reduced ? 700 : 280);
    if (!on && timer) { clearInterval(timer); timer = null; }
    els["play-pause"].textContent = on ? "Pause" : "Play";
    els["play-pause"].setAttribute("aria-pressed", String(on));
  }
  els["play-pause"].addEventListener("click", function () { setPlaying(!timer); });
  els.step.addEventListener("click", function () { setPlaying(false); step(); });
  els.reset.addEventListener("click", function () { setPlaying(false); reset(); });
  els.scenario.addEventListener("change", function () { setPlaying(false); reset(); });
  els.seed.addEventListener("change", function () { setPlaying(false); reset(); });
  document.querySelectorAll('input[name="policy"]').forEach(function (r) {
    r.addEventListener("change", function () { setPlaying(false); reset(); });
  });
  document.addEventListener("keydown", function (e) {
    var tag = (e.target && e.target.tagName) || "";
    if (tag === "INPUT" || tag === "SELECT" || tag === "TEXTAREA") return;
    if (e.code === "Space" && tag !== "BUTTON") { e.preventDefault(); setPlaying(!timer); }
    else if (e.key === ".") { setPlaying(false); step(); }
    else if (e.key === "r" || e.key === "R") { setPlaying(false); reset(); }
  });

  reset();
  els.loading.hidden = true;
  els.app.hidden = false;
})();

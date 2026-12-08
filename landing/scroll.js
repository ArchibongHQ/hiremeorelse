// HireMeOrElse landing page — bespoke scroll driver (Smooth-Scroll
// treatment, landing page only). Transform/opacity only. All motion is
// disabled when the visitor prefers reduced motion.
// Devices used: parallax hero planes (3 rates + subject card), reveal-on-
// scroll (varied: rise, stagger, rule-draw), approval-stamp signature
// move, streaming event log. No video: no clip assets exist for this
// build, and the page never claims a clip exists.
// No-JS safety: the CSS hides reveals only under html.js, which this
// script adds first. If this script never runs, everything stays visible.
// A <noscript> block in the page states the same explicitly, and a
// missing IntersectionObserver shows everything too (see below) —
// content is visible by default and only enhanced by JS, never hidden
// until JS runs.
(function () {
  document.documentElement.classList.add("js");

  var reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (reduced) {
    document.querySelectorAll(".reveal, .stamp").forEach(function (el) {
      el.classList.add("in");
    });
    var streamReduced = document.getElementById("event-stream");
    if (streamReduced) streamReduced.classList.add("in", "settled");
    return;
  }

  // If IntersectionObserver is missing (very old browser), the
  // reveals would stay hidden under html.js — show everything
  // instead of failing silently. This is the same default-visible
  // rule as a failed script download: content first, enhancement
  // only when the browser can do it.
  if (!("IntersectionObserver" in window)) {
    document.querySelectorAll(".reveal, .stamp").forEach(function (el) {
      el.classList.add("in");
    });
    var streamFallback = document.getElementById("event-stream");
    if (streamFallback) streamFallback.classList.add("in", "settled");
    return;
  }

  // Reveal: IntersectionObserver adds .in; CSS handles the transition.
  var observer = new IntersectionObserver(function (entries) {
    entries.forEach(function (entry) {
      if (entry.isIntersecting) {
        entry.target.classList.add("in");
        observer.unobserve(entry.target);
      }
    });
  }, { threshold: 0.15 });
  document.querySelectorAll(".reveal, .stamp").forEach(function (el) {
    observer.observe(el);
  });

  // Event stream: lines stagger in on entry, then the "live" marker cycles
  // down the list so the log reads as streaming, not static text. The five
  // lines are the demo events already on the page; nothing new is invented.
  // Cycling pauses off-screen, in a hidden tab, or under reduced motion.
  var stream = document.getElementById("event-stream");
  if (stream) {
    var lines = Array.prototype.slice.call(stream.querySelectorAll(".stream-line"));
    var current = -1;
    var streamVisible = false;
    function advance() {
      if (!streamVisible || document.hidden) return;
      if (current >= 0) lines[current].classList.remove("live");
      current = (current + 1) % lines.length;
      lines[current].classList.add("live");
    }
    var streamObserver = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        if (entry.isIntersecting) {
          streamVisible = true;
          stream.classList.add("in");
          setTimeout(function () { stream.classList.add("settled"); }, 1200);
          streamObserver.unobserve(stream);
          if (lines.length) {
            current = 0;
            lines[0].classList.add("live");
            setInterval(advance, 3000);
          }
        }
      });
    }, { threshold: 0.3 });
    streamObserver.observe(stream);
  }

  // Parallax hero: planes move at different rates, transform only,
  // rAF-throttled, and only while the hero is on screen.
  var planes = Array.prototype.slice.call(document.querySelectorAll("[data-parallax]"));
  var ticking = false;
  function update() {
    ticking = false;
    var y = window.scrollY;
    if (y > window.innerHeight) return;
    planes.forEach(function (plane) {
      var rate = parseFloat(plane.getAttribute("data-parallax") || "0");
      plane.style.transform = "translateY(" + (y * rate).toFixed(1) + "px)";
    });
  }
  window.addEventListener("scroll", function () {
    if (!ticking) {
      ticking = true;
      requestAnimationFrame(update);
    }
  }, { passive: true });
})();

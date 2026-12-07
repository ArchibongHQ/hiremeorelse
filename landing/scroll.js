// HireMeOrElse landing page — bespoke scroll driver (Smooth-Scroll
// treatment, landing page only). Transform/opacity only. All motion is
// disabled when the visitor prefers reduced motion.
// Devices used: parallax hero planes (3 rates), reveal-on-scroll,
// approval-stamp signature move. No video: no clip assets exist for this
// build, and the page never claims a clip exists.
(function () {
  var reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (reduced) {
    document.querySelectorAll(".reveal, .stamp").forEach(function (el) {
      el.classList.add("in");
    });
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

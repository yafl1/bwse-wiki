(function () {
  "use strict";

  var doc = document;
  var body = doc.body;
  var topbar = doc.getElementById("topbar");
  var sidebar = doc.getElementById("sidebar");
  var fab = doc.getElementById("sidebar-fab");
  var backdrop = doc.getElementById("sidebar-backdrop");
  var searchToggle = doc.querySelector(".search-toggle");
  var searchInput = doc.getElementById("site-search");
  var resultsBox = doc.getElementById("search-results");
  var index = Array.isArray(window.BWSE_SEARCH) ? window.BWSE_SEARCH : [];

  /* ------------------------------------------------------------------
     Боковое меню на телефоне
     ------------------------------------------------------------------ */

  function setSidebar(open) {
    body.classList.toggle("sidebar-open", open);
    if (fab) {
      fab.setAttribute("aria-expanded", open ? "true" : "false");
      fab.setAttribute("aria-label", open ? "Закрыть меню" : "Открыть меню");
    }
  }

  if (fab && sidebar) {
    fab.addEventListener("click", function () {
      setSidebar(!body.classList.contains("sidebar-open"));
    });

    if (backdrop) {
      backdrop.addEventListener("click", function () {
        setSidebar(false);
      });
    }

    sidebar.addEventListener("click", function (event) {
      if (event.target.closest && event.target.closest("a")) {
        setSidebar(false);
      }
    });
  }

  /* ------------------------------------------------------------------
     Поиск по сайту
     ------------------------------------------------------------------ */

  if (!searchInput || !resultsBox) {
    return;
  }

  var currentItems = [];
  var selected = -1;

  function normalize(value) {
    return String(value || "").toLowerCase().replace(/ё/g, "е");
  }

  function escapeRe(value) {
    return value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  }

  function appendHighlighted(parent, text, words) {
    if (!words.length) {
      parent.appendChild(doc.createTextNode(text));
      return;
    }
    var re = new RegExp("(" + words.map(escapeRe).join("|") + ")", "gi");
    var parts = String(text).split(re);
    parts.forEach(function (part) {
      if (!part) {
        return;
      }
      var isHit = words.some(function (word) {
        return normalize(part) === word;
      });
      if (isHit) {
        var mark = doc.createElement("mark");
        mark.textContent = part;
        parent.appendChild(mark);
      } else {
        parent.appendChild(doc.createTextNode(part));
      }
    });
  }

  function search(query) {
    var norm = normalize(query).trim();
    if (!norm) {
      return [];
    }
    var words = norm.split(/\s+/).filter(Boolean);
    var found = [];

    index.forEach(function (item) {
      var titleN = normalize(item.title);
      var haystack =
        titleN + " " +
        normalize(item.description) + " " +
        normalize(item.section) + " " +
        normalize((item.tags || []).join(" "));

      var matchesAll = words.every(function (word) {
        return haystack.indexOf(word) !== -1;
      });
      if (!matchesAll) {
        return;
      }

      var score = 0;
      if (titleN === norm) {
        score += 100;
      } else if (titleN.indexOf(norm) === 0) {
        score += 60;
      } else if (titleN.indexOf(norm) !== -1) {
        score += 35;
      }
      words.forEach(function (word) {
        if (titleN.indexOf(word) !== -1) {
          score += 10;
        }
      });
      found.push({ item: item, score: score });
    });

    found.sort(function (a, b) {
      return b.score - a.score;
    });

    return found.slice(0, 8).map(function (entry) {
      return entry.item;
    });
  }

  function closeResults() {
    resultsBox.hidden = true;
    resultsBox.innerHTML = "";
    currentItems = [];
    selected = -1;
  }

  function renderResults(items, query) {
    resultsBox.innerHTML = "";
    currentItems = items;
    selected = -1;

    if (!query.trim()) {
      resultsBox.hidden = true;
      return;
    }

    if (!items.length) {
      var empty = doc.createElement("div");
      empty.className = "search-empty";
      empty.textContent = "Ничего не найдено. Попробуйте другой запрос.";
      resultsBox.appendChild(empty);
    } else {
      var words = normalize(query).trim().split(/\s+/).filter(Boolean);
      items.forEach(function (item) {
        var link = doc.createElement("a");
        link.className = "search-result";
        link.href = item.url;

        var title = doc.createElement("span");
        title.className = "search-result-title";
        appendHighlighted(title, item.title, words);

        var meta = doc.createElement("span");
        meta.className = "search-result-meta";
        meta.textContent = item.section + (item.date ? " · " + item.date : "");

        link.appendChild(title);
        link.appendChild(meta);
        resultsBox.appendChild(link);
      });
    }

    resultsBox.hidden = false;
  }

  function updateResults() {
    var query = searchInput.value;
    if (!query.trim()) {
      closeResults();
      return;
    }
    renderResults(search(query), query);
  }

  function moveSelection(delta) {
    var links = resultsBox.querySelectorAll(".search-result");
    if (!links.length) {
      return;
    }
    selected = (selected + delta + links.length) % links.length;
    links.forEach(function (link, i) {
      link.classList.toggle("is-selected", i === selected);
    });
    links[selected].scrollIntoView({ block: "nearest" });
  }

  function closeMobileSearch() {
    if (topbar) {
      topbar.classList.remove("search-open");
    }
    if (searchToggle) {
      searchToggle.setAttribute("aria-expanded", "false");
      searchToggle.setAttribute("aria-label", "Открыть поиск");
    }
    closeResults();
  }

  searchInput.addEventListener("input", updateResults);

  searchInput.addEventListener("focus", function () {
    if (searchInput.value.trim()) {
      updateResults();
    }
  });

  searchInput.addEventListener("keydown", function (event) {
    if (event.key === "ArrowDown") {
      event.preventDefault();
      moveSelection(1);
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      moveSelection(-1);
    } else if (event.key === "Enter") {
      var links = resultsBox.querySelectorAll(".search-result");
      var target = selected >= 0 ? links[selected] : links[0];
      if (target) {
        event.preventDefault();
        window.location.href = target.getAttribute("href");
      }
    } else if (event.key === "Escape") {
      closeMobileSearch();
      searchInput.blur();
    }
  });

  if (searchToggle && topbar) {
    searchToggle.addEventListener("click", function () {
      var open = topbar.classList.toggle("search-open");
      searchToggle.setAttribute("aria-expanded", open ? "true" : "false");
      searchToggle.setAttribute("aria-label", open ? "Закрыть поиск" : "Открыть поиск");
      if (open) {
        if (body.classList.contains("sidebar-open")) {
          setSidebar(false);
        }
        window.setTimeout(function () {
          searchInput.focus();
        }, 30);
      } else {
        closeResults();
      }
    });
  }

  doc.addEventListener("click", function (event) {
    var target = event.target;

    if (!resultsBox.hidden && !(target.closest && target.closest(".search-box"))) {
      closeResults();
    }

    if (
      topbar &&
      topbar.classList.contains("search-open") &&
      !(target.closest && target.closest("#topbar"))
    ) {
      closeMobileSearch();
    }
  });

  doc.addEventListener("keydown", function (event) {
    if (event.key !== "Escape") {
      return;
    }
    if (body.classList.contains("sidebar-open")) {
      setSidebar(false);
    }
    if (topbar && topbar.classList.contains("search-open")) {
      closeMobileSearch();
    }
  });
})();

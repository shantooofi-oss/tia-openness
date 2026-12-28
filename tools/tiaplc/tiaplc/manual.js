// Lays the manual out on pages, so page numbers, the contents and tables that go on over a page are right in every browser.
(async () => {
  await Promise.all([...document.fonts].map(f => f.load().catch(() => 0)));     // nothing shows yet, so they would load too late
  await Promise.all([...document.images].map(i => i.decode().catch(() => 0)));
  const flow = document.getElementById("flow"), tpl = document.getElementById("page");
  const text = [...document.getElementById("text").children], nav = flow.querySelector("nav");
  let main, sheet, no = 1, chapter = "";
  const page = () => {
    sheet = tpl.content.firstElementChild.cloneNode(true);
    document.body.append(sheet);
    main = sheet.querySelector("main");
    sheet.querySelector("footer b").textContent = ++no;
    sheet.querySelector(".ch").textContent = chapter;
  };
  const room = () => main.getBoundingClientRect().bottom - (main.lastElementChild ? main.lastElementChild.getBoundingClientRect().bottom : main.getBoundingClientRect().top);
  const fits = () => room() >= -0.5;
  const rowsOf = e => e.tagName === "TABLE" ? e.tBodies[0] : /^(OL|UL)$/.test(e.tagName) ? e : null;
  const head = e => /^H[2-4]$/.test(e.tagName);
  // The first n rows of a table or list on this page, the rest goes on
  function split(e) {
    const all = [...rowsOf(e).children], a = e.cloneNode(true), into = rowsOf(a);
    into.replaceChildren();
    main.append(a);
    let n = 0;
    while (n < all.length) { into.append(all[n]); if (!fits()) { all[n].remove(); break; } n++; }
    if (n && all.length - n === 1 && n > 2) { all[--n].remove(); }          // never one row alone on the next page
    if (n < (all.length > 3 ? 2 : 1)) { a.remove(); rowsOf(e).replaceChildren(...all); return false; }
    rowsOf(e).replaceChildren(...all.slice(n));
    if (e.tagName === "OL") e.start = (a.start || 1) + n;
    return true;
  }
  function put(e, fresh) {
    main.append(e);
    if (fits()) return;
    const art = e.querySelector("figure>svg,figure>img") || (e.tagName === "FIGURE" && e.querySelector("svg,img"));
    for (let w = 95; art && !fresh && w >= 70; w -= 5) { art.style.width = w + "%"; if (fits()) return; }      // a bit smaller is better than half a page empty
    if (art) art.style.width = "";
    e.remove();
    if (rowsOf(e)) { if (split(e)) { if (rowsOf(e).children.length) { page(); put(e, true); } return; } }
    if (fresh || !main.children.length) { main.append(e); e.classList.add("tall"); return; }
    // a heading, and the lines that lead to a table or picture, go along to the next page
    const take = [];
    if (!/^(P|H\d)$/.test(e.tagName) && main.children.length > 1 && main.lastElementChild.tagName === "P" && main.lastElementChild.getBoundingClientRect().height < 80) { take.unshift(main.lastElementChild); main.lastElementChild.remove(); }
    while (main.lastElementChild && main.children.length > 1 && head(main.lastElementChild)) { take.unshift(main.lastElementChild); main.lastElementChild.remove(); }
    page();
    main.append(...take);
    put(e, true);
  }
  page();
  sheet.querySelector(".ch").textContent = "Contents";
  main.append(nav.firstElementChild);
  put(nav.querySelector(".toc"));
  page();
  for (const e of text) {
    if (e.tagName === "H2") {
      chapter = e.textContent.trim();
      const full = main.getBoundingClientRect().height;
      if (main.children.length && room() < full * .45) page();
      if (!main.children.length) sheet.querySelector(".ch").textContent = chapter;
    }
    put(e);
  }
  if (!main.children.length) sheet.remove();
  const at = id => { const e = document.getElementById(id), s = e && e.closest(".sheet"); return s ? s.querySelector("footer b").textContent : ""; };
  for (const b of document.querySelectorAll("[data-page]")) b.textContent = at(b.dataset.page);
  for (const a of document.querySelectorAll("a.to")) a.append(`, page ${at(a.hash.slice(1))}`);
  for (const s of document.querySelectorAll(".sheet:not(.cover)")) { const c = s.querySelector(".ch"); if (!c.textContent) c.textContent = chapter; }
  flow.remove();
  document.documentElement.dataset.ready = no;
})();

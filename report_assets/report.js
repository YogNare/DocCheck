"use strict";
const {pages, lines, items, statusNames} = JSON.parse(document.getElementById("data").textContent);
const el = id => document.getElementById(id);
const locationLabels = {
  "toc.match": ["Запись в содержании", "Заголовок в тексте"],
  "bibliography.reference": ["Ссылка в тексте", "Библиографическая запись"],
  "formula.reference": ["Ссылка в тексте", "Формула"],
  "footnote.target": ["Знак сноски", "Текст сноски"],
  "appendix.target": ["Ссылка в тексте", "Начало приложения"],
  "table.continuation": ["Продолжение", "Предыдущая часть"],
  "table.reference": ["Таблица", "Первое упоминание"],
  "figure.6.5.1": ["Подпись рисунка", "Первое упоминание"]
};

// Индекс в исходном протоколе входит в адрес #issue-N.
const byCategory = new Map();
items.forEach((item, index) => {
  if (!byCategory.has(item.category)) byCategory.set(item.category, []);
  byCategory.get(item.category).push(index);
});
const categories = [...byCategory.keys()].sort((a, b) => a.localeCompare(b, "ru"));
for (const indices of byCategory.values()) {
  indices.sort((a, b) => {
    const left = items[a], right = items[b];
    return left.page - right.page || (left.line ?? Infinity) - (right.line ?? Infinity) || a - b;
  });
}

let active = -1;
let currentBox = null;

function node(tag, text) {
  const element = document.createElement(tag);
  element.textContent = text;
  return element;
}

function centerMark() {
  const area = el("scroller");
  if (!currentBox) {
    area.scrollTo(0, 0);
    return;
  }
  const box = el("mark").getBoundingClientRect();
  const frame = area.getBoundingClientRect();
  area.scrollTop += box.top - frame.top + (box.height - frame.height) / 2;
  area.scrollLeft += box.left - frame.left + (box.width - frame.width) / 2;
}

function showLocation({page, line: index, box}) {
  const source = pages[page];
  const line = lines[index];
  currentBox = box ?? line?.box ?? null;
  let position = "Стр. " + page + " · лист PDF " + source.physical;
  if (source.printed == null) position += " · номер на листе не прочитан";
  else if (String(source.printed) !== String(page)) position += " · напечатано " + source.printed;
  el("position").textContent = position;
  let excerpt = "Замечание относится ко всему листу.";
  if (line) excerpt = "«" + line.text + "»";
  else if (currentBox) excerpt = "Выделена область документа.";
  el("excerpt").textContent = excerpt;

  const mark = el("mark");
  mark.hidden = !currentBox;
  if (currentBox) {
    const [left, top, right, bottom] = currentBox;
    Object.assign(mark.style, {
      left: left + "%", top: top + "%", width: (right - left) + "%", height: (bottom - top) + "%"
    });
  }
  const image = el("scan");
  image.alt = position;
  if (image.dataset.page !== String(page)) {
    const encoded = el(source.image).textContent.replace(/\s/g, "");
    image.src = "data:image/jpeg;base64," + encoded;
    image.dataset.page = String(page);
  } else centerMark();
}

function showEvidence(item) {
  const [primary, secondary] = locationLabels[item.code] ?? ["Место замечания", "Связанный фрагмент"];
  const locations = [{...item, label: primary}];
  for (const index of item.related) {
    const page = lines[index].p;
    const box = item.code === "toc.match" ? lines[index].groupBox : null;
    locations.push({page, line: index, box, label: secondary + " · стр. " + page});
  }
  const group = el("locations");
  group.replaceChildren();
  if (locations.length > 1) {
    for (const location of locations) {
      const button = node("button", location.label);
      button.type = "button";
      button.setAttribute("aria-pressed", String(location === locations[0]));
      button.onclick = () => {
        for (const peer of group.children) peer.setAttribute("aria-pressed", String(peer === button));
        showLocation(location);
      };
      group.append(button);
    }
  }
  showLocation(locations[0]);
}

function showComparison(item) {
  const compare = el("compare");
  compare.replaceChildren();
  const labels = item.code === "toc.match" ? ["В содержании", "В тексте"] : ["Ожидается", "В документе"];
  [item.expected, item.actual].forEach((value, side) => {
    if (!value) return;
    const field = node("dd", value);
    if (item.changed) {
      field.textContent = "";
      const changed = new Set(item.changed[side]);
      value.split(/\s+/).forEach((word, i) => {
        if (i) field.append(" ");
        field.append(changed.has(i) ? node("mark", word) : word);
      });
    }
    compare.append(node("dt", labels[side]), field);
  });
}

function choose(index, bookmark = true) {
  const item = items[index];
  el("issue-" + active)?.removeAttribute("aria-current");
  active = index;
  el("issue-" + index)?.setAttribute("aria-current", "true");
  el("detail").hidden = false;
  el("title").textContent = item.title;
  el("rule").textContent = item.clause + " · " + item.code;
  el("chip").textContent = statusNames[item.status];
  el("chip").dataset.state = item.status;
  el("message").textContent = item.message;
  showComparison(item);
  showEvidence(item);
  if (bookmark) history.replaceState(null, "", "#issue-" + index);
}

function card(item, index) {
  const button = node("button", "");
  button.className = "card";
  button.type = "button";
  button.id = "issue-" + index;
  button.append(node("small", "Стр. " + item.page + " · " + item.clause),
                node("b", item.title), node("p", item.message));
  button.onclick = () => {
    choose(index);
    if (matchMedia("(max-width:760px)").matches) el("detail").scrollIntoView({block: "start"});
  };
  return button;
}

function matchesFilters(item, status, page, query) {
  if (status !== "ALL" && status !== item.status) return false;
  if (page && page !== String(item.page)) return false;
  if (!query) return true;

  const fields = [item.title, item.message, item.code, item.clause,
                  item.expected, item.actual, lines[item.line]?.text, item.page];
  return fields.join(" ").toLocaleLowerCase("ru").includes(query);
}

function rebuild(preferred = active, bookmark = true) {
  const status = el("state").value;
  const page = el("page").value;
  const category = el("category").value;
  const query = el("search").value.trim().toLocaleLowerCase("ru");
  const visible = [];
  const list = document.createDocumentFragment();

  for (const name of category ? [category] : categories) {
    const indices = byCategory.get(name).filter(index => matchesFilters(items[index], status, page, query));
    if (!indices.length) continue;

    const group = document.createElement("section");
    group.className = "issue-group";
    group.dataset.category = name;
    group.append(node("h3", name));
    for (const index of indices) {
      visible.push(index);
      group.append(card(items[index], index));
    }
    list.append(group);
  }

  el("queue").replaceChildren(list);
  el("detail").hidden = visible.length === 0;
  el("reset").hidden = visible.length > 0 || items.length === 0;
  if (visible.length) {
    el("found").textContent = "Найдено: " + visible.length;
    choose(visible.includes(preferred) ? preferred : visible[0], bookmark);
  } else {
    el("found").textContent = items.length ? "По заданным условиям ничего не найдено" : "Нет результатов проверки";
    if (bookmark) history.replaceState(null, "", location.href.split("#")[0]);
  }
}

el("reset").onclick = () => {
  el("search").value = "";
  el("page").value = "";
  el("state").value = "ALL";
  el("category").value = "";
  rebuild();
};
for (const page of Object.keys(pages)) el("page").add(new Option("Стр. " + page, page));
for (const category of categories) el("category").add(new Option(category, category));
for (const id of ["page", "state", "search", "category"]) el(id).addEventListener("input", () => rebuild());
el("zoom").onclick = () => {
  const large = el("sheet").classList.toggle("large");
  el("zoom").setAttribute("aria-pressed", String(large));
  el("zoom").textContent = large ? "По ширине" : "Увеличить";
  requestAnimationFrame(centerMark);
};
el("scan").addEventListener("load", centerMark);
const requested = Number(location.hash.match(/^#issue-(\d+)$/)?.[1] ?? -1);
const defaultState = ["FAIL", "REVIEW", "ADVICE"].find(state => items.some(item => item.status === state));
el("state").value = items[requested]?.status ?? defaultState ?? "ALL";
rebuild(requested, false);
el("workspace").hidden = false;

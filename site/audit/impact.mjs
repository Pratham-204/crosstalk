const get = id => document.getElementById(id);
const panel = get("impact");
const dimension = get("dimension");
const body = get("group-rows");
const names = {class: "Class", fold: "Fold"};
const pageSize = 25;
let groups;
let offset;

function displayName(group) {
  return group.label ?? "No " + dimension.value + " label";
}

function show(start) {
  offset = start;
  const items = groups[dimension.value];
  const end = Math.min(start + pageSize, items.length);
  const fragment = document.createDocumentFragment();
  get("group-heading").textContent = names[dimension.value];
  for (let i = start; i < end; i++) {
    const group = items[i];
    const row = document.createElement("tr");
    const button = document.createElement("button");
    button.type = "button";
    button.className = "text-action";
    button.dataset.index = i;
    button.textContent = displayName(group);
    button.dir = "auto";
    const bar = document.createElement("meter");
    bar.max = group.total;
    bar.value = group.matched;
    bar.setAttribute("aria-hidden", "true");
    const heading = document.createElement("th");
    heading.scope = "row";
    heading.append(button, bar);
    row.append(heading);
    for (const key of ["total", "matched", "unresolved", "remaining"]) {
      const cell = row.insertCell();
      cell.dataset.label = key[0].toUpperCase() + key.slice(1);
      cell.textContent = group[key] === null ? "Unknown" : group[key].toLocaleString("en-US");
    }
    fragment.append(row);
  }
  body.replaceChildren(fragment);
  get("group-pages").hidden = items.length <= pageSize;
  get("group-range").textContent = (start + 1) + "–" + end + " of " + items.length;
  get("prev-groups").disabled = !start;
  get("next-groups").disabled = end === items.length;
}

export function resetImpact() {
  groups = null;
  panel.hidden = true;
  panel.open = false;
  body.replaceChildren();
  get("impact-note").textContent = get("group-range").textContent = "";
  get("chosen-group").hidden = true;
  get("group-name").textContent = "";
}

export function showImpact(data) {
  groups = data.groups;
  const keys = Object.keys(groups);
  panel.hidden = !keys.length;
  get("include-labels").hidden = !keys.length;
  if (!keys.length) return;
  get("impact-title").textContent = keys.length === 2 ? "Compare classes and folds" :
    keys[0] === "class" ? "Compare classes" : "Compare folds";
  get("group-choice").hidden = keys.length === 1;
  dimension.value = keys[0];
  get("impact-note").textContent = "Select a group to see its rows. Bars show the share matched. " +
    (data.complete ? "Remaining counts exclude matches." : "Remaining counts are unknown for a partial check.");
  show(0);
}

export function onGroupChange(change) {
  body.addEventListener("click", event => {
    const button = event.target.closest("button");
    if (!button) return;
    const index = Number(button.dataset.index);
    get("group-name").textContent = names[dimension.value] + " · " + displayName(groups[dimension.value][index]);
    get("chosen-group").hidden = false;
    panel.open = false;
    change({dimension: dimension.value, index});
  });
  get("clear-group").addEventListener("click", () => {
    get("chosen-group").hidden = true;
    get("group-name").textContent = "";
    change(null);
  });
}

dimension.addEventListener("change", () => show(0));
function changeGroupPage(start) {
  show(start);
  body.querySelector("button").focus();
}

get("prev-groups").addEventListener("click", () => changeGroupPage(offset - pageSize));
get("next-groups").addEventListener("click", () => changeGroupPage(offset + pageSize));

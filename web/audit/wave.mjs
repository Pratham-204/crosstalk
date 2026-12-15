const graphic = document.getElementById("wave");

function path(className, d) {
  const line = document.createElementNS(graphic.namespaceURI, "path");
  line.setAttribute("class", className);
  line.setAttribute("d", d);
  graphic.append(line);
}

let ticks = "";
for (let x = 5; x <= 505; x += 10) {
  const length = (x - 5) % 50 ? 3 : 7;
  ticks += `M${x} 12v${length}M${x} 234v-${length}`;
}
path("grid", ticks);
for (const [series, direction] of [["echo", 1], ["signal", -1]]) {
  for (let i = 0; i < 20; i++) {
    const t = i / 19;
    let line = "";
    for (let x = 5; x <= 505; x += 2) {
      const u = (x - 5) / 500;
      const center = direction === 1 ? .39 : .61;
      const envelope = Math.sin(Math.PI * u) * (19 + 82 * Math.exp(-35 * (u - center) ** 2));
      const phase = 16 * (u - .5) + .85 * Math.sin(7 * u) + 1.52 * t;
      const y = 123 + direction * envelope * (1 - .66 * t) * Math.sin(phase);
      line += `${line ? "L" : "M"}${x} ${y.toFixed(2)}`;
    }
    path(series + " line", line);
  }
}

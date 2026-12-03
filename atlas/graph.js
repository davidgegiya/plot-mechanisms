const palette = {
  ink: "#272f32",
  muted: "#6a756e",
  edge: "#aaa89b",
  accent: "#963f5d",
  focus: "#61304b",
  paper: "#f3f0e6",
};

const clamp = (value, min, max) => Math.min(max, Math.max(min, value));
const distance = (a, b) => Math.hypot(a.x - b.x, a.y - b.y);
const serif = 'Georgia, "Times New Roman", serif';
const sans = 'system-ui, sans-serif';

function pointOnCurve(curve, t) {
  const u = 1 - t;
  return {
    x: u ** 3 * curve.start.x + 3 * u ** 2 * t * curve.a.x + 3 * u * t ** 2 * curve.b.x + t ** 3 * curve.end.x,
    y: u ** 3 * curve.start.y + 3 * u ** 2 * t * curve.a.y + 3 * u * t ** 2 * curve.b.y + t ** 3 * curve.end.y,
  };
}

function curveDistance(point, curve) {
  let nearest = Infinity;
  let previous = curve.start;
  for (let step = 1; step <= 20; step++) {
    const next = pointOnCurve(curve, step / 20);
    const dx = next.x - previous.x;
    const dy = next.y - previous.y;
    const length = dx * dx + dy * dy;
    const t = length ? clamp(((point.x - previous.x) * dx + (point.y - previous.y) * dy) / length, 0, 1) : 0;
    nearest = Math.min(nearest, Math.hypot(point.x - previous.x - t * dx, point.y - previous.y - t * dy));
    previous = next;
  }
  return nearest;
}

function readPalette(canvas) {
  const style = getComputedStyle(canvas);
  return Object.fromEntries(Object.entries(palette).map(([name, value]) => [
    name, style.getPropertyValue(`--graph-${name}`).trim() || value,
  ]));
}

export class AtlasGraph {
  constructor(canvas, {onSelectBook, onSelectPair, onHover} = {}) {
    this.canvas = canvas;
    this.ctx = canvas.getContext("2d");
    this.onSelectBook = onSelectBook;
    this.onSelectPair = onSelectPair;
    this.onHover = onHover;
    this.motion = window.matchMedia("(prefers-reduced-motion: reduce)");
    this.pointers = new Map();
    this.pairs = [];
    this.nodes = [];
    this.links = [];
    this.selected = -1;
    this.view = {x: 0, y: 0, scale: 1};
    this.frame = null;
    this.hoverText = "";
    this.animationStarted = null;
    this.layoutStarted = null;
    this.layoutScale = 1;
    this.bindInput();
    this.observer = new ResizeObserver(() => this.resize());
    this.observer.observe(canvas);
    this.resize();
  }

  resize() {
    const {width, height} = this.canvas.getBoundingClientRect();
    this.width = width;
    this.height = height;
    this.pixelRatio = Math.min(window.devicePixelRatio || 1, 3);
    const bitmapWidth = Math.max(1, Math.round(width * this.pixelRatio));
    const bitmapHeight = Math.max(1, Math.round(height * this.pixelRatio));
    if (this.canvas.width !== bitmapWidth) this.canvas.width = bitmapWidth;
    if (this.canvas.height !== bitmapHeight) this.canvas.height = bitmapHeight;
    this.colors = readPalette(this.canvas);
    this.layout();
    this.schedule();
  }

  show({book, pairs = [], selected = -1}, {animate = true} = {}) {
    const sameBook = book?.id === this.book?.id;
    this.book = book;
    this.pairs = pairs;
    this.selected = Number.isInteger(selected) ? selected : -1;
    if (!sameBook) {
      this.fit();
      this.layoutStarted = animate && !this.motion.matches ? performance.now() : null;
      this.layoutScale = this.layoutStarted == null ? 1 : 0.79;
    }
    this.setHover(null);
    this.layout();
    this.animateSelection(animate);
  }

  select(index) {
    if (this.selected === index) return;
    this.selected = Number.isInteger(index) ? index : -1;
    this.animateSelection(true);
  }

  animateSelection(animate) {
    this.animationStarted = animate && !this.motion.matches ? performance.now() : null;
    this.schedule();
  }

  zoom(factor) {
    if (Number.isFinite(factor) && factor > 0) this.zoomAt(factor, {x: this.width / 2, y: this.height / 2});
  }

  zoomAt(factor, point) {
    const nextScale = clamp(this.view.scale * factor, 0.6, 3.5);
    const ratio = nextScale / this.view.scale;
    this.view.x = point.x - (point.x - this.view.x) * ratio;
    this.view.y = point.y - (point.y - this.view.y) * ratio;
    this.view.scale = nextScale;
    this.schedule();
  }

  fit() {
    this.view = {x: 0, y: 0, scale: 1};
    this.schedule();
  }

  layout() {
    this.nodes = [];
    this.links = [];
    if (!this.book || !this.width || !this.height) return;

    const locations = new Map();
    for (const [index, pair] of this.pairs.entries()) {
      const neighbor = pair?.right;
      if (neighbor?.work_id == null) continue;
      if (!locations.has(neighbor.work_id)) locations.set(neighbor.work_id, {book: neighbor, rows: []});
      locations.get(neighbor.work_id).rows.push(index);
    }
    const groups = [...locations.values()];
    this.center = {x: this.width / 2, y: this.height * 0.485};
    const narrow = this.width < 500;
    const bound = Math.max(12, this.height / 2 - 68);
    const radius = this.width * (narrow ? 0.235 : 0.245);
    for (const [index, group] of groups.entries()) {
      const side = index % 2 === 0 ? 1 : -1;
      const column = Math.floor(index / 2);
      const total = side === 1 ? Math.ceil(groups.length / 2) : Math.floor(groups.length / 2);
      const span = Math.min(bound, Math.max(0, (total - 1) * (narrow ? 30 : 37)));
      const vertical = total === 1 ? 0 : (2 * column / (total - 1) - 1);
      const node = {
        x: this.center.x + side * radius * (1 - 0.22 * vertical ** 2),
        y: this.center.y + vertical * span,
        side,
        column,
        rowGap: total > 1 ? span * 2 / (total - 1) : Infinity,
        book: group.book,
        rows: group.rows,
      };
      this.nodes.push(node);
      for (const [offset, pairIndex] of group.rows.entries()) {
        const offsetFromCenter = offset - (group.rows.length - 1) / 2;
        const spread = offsetFromCenter * Math.min(20, 84 / group.rows.length);
        const horizontal = node.x - this.center.x;
        this.links.push({
          index: pairIndex,
          start: this.center,
          a: {x: this.center.x + horizontal * 0.36, y: this.center.y + spread},
          b: {x: node.x - horizontal * 0.28, y: node.y + spread},
          end: node,
        });
      }
    }
  }

  schedule() {
    if (this.frame != null) return;
    this.frame = requestAnimationFrame((time) => {
      this.frame = null;
      this.draw(time);
    });
  }

  draw(time) {
    if (!this.ctx) return;
    const ctx = this.ctx;
    ctx.setTransform(this.pixelRatio, 0, 0, this.pixelRatio, 0, 0);
    ctx.clearRect(0, 0, this.width, this.height);
    if (!this.book || !this.center) return;
    ctx.translate(this.view.x, this.view.y);
    ctx.scale(this.view.scale, this.view.scale);
    const layoutProgress = this.layoutStarted == null || this.motion.matches
      ? 1
      : clamp((time - this.layoutStarted) / 390, 0, 1);
    this.layoutScale = 1 - 0.21 * (1 - layoutProgress) ** 3;
    ctx.translate(this.center.x, this.center.y);
    ctx.scale(this.layoutScale, this.layoutScale);
    ctx.translate(-this.center.x, -this.center.y);
    const active = this.links.find((link) => link.index === this.selected);
    for (const link of this.links) {
      if (link !== active) this.drawLink(link, false, 1);
    }
    const progress = this.animationStarted == null || this.motion.matches
      ? 1
      : clamp((time - this.animationStarted) / 550, 0, 1);
    if (active) this.drawLink(active, true, progress);
    for (const node of this.nodes) this.drawNode(node);
    this.drawFocus();
    if (progress < 1 || layoutProgress < 1) this.schedule();
    if (progress === 1) this.animationStarted = null;
    if (layoutProgress === 1) this.layoutStarted = null;
  }

  drawLink(link, active, progress) {
    const ctx = this.ctx;
    const pair = this.pairs[link.index];
    const hovered = this.hover?.type === "link" && this.hover.index === link.index;
    const candidate = pair?.explanation?.kind === "candidate" && !pair.explanation.via && !pair.via;
    const color = active ? this.colors.accent : hovered ? this.colors.focus : this.colors.edge;
    ctx.save();
    ctx.strokeStyle = color;
    ctx.setLineDash(candidate ? [4, 3.5] : []);
    ctx.globalAlpha = active ? 0.4 : hovered ? 0.95 : 0.69;
    ctx.lineWidth = active ? 2 : hovered ? 1.8 : 1;
    ctx.beginPath();
    ctx.moveTo(link.start.x, link.start.y);
    ctx.bezierCurveTo(link.a.x, link.a.y, link.b.x, link.b.y, link.end.x, link.end.y);
    ctx.stroke();

    if (active) {
      ctx.globalAlpha = 1;
      ctx.lineWidth = 2.4;
      ctx.beginPath();
      ctx.moveTo(link.start.x, link.start.y);
      const eased = 1 - (1 - progress) ** 3;
      for (let i = 1; i <= 28; i++) {
        const point = pointOnCurve(link, eased * i / 28);
        ctx.lineTo(point.x, point.y);
      }
      ctx.stroke();
    }

    ctx.setLineDash([]);
    const sources = [pair?.left, pair?.right];
    for (const [index, source] of sources.entries()) {
      if (source?.id == null && source?.interpretation_id == null && source?.reading_id == null) continue;
      const point = pointOnCurve(link, index ? 0.69 : 0.43);
      ctx.globalAlpha = active ? 1 : 0.65;
      ctx.lineWidth = 1;
      ctx.fillStyle = this.colors.paper;
      ctx.beginPath();
      ctx.arc(point.x, point.y, active ? 3 : 2.3, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
    }
    ctx.restore();
  }

  showsLabel(node) {
    return node.column % Math.max(1, Math.ceil(28 / node.rowGap)) === 0;
  }

  drawNode(node) {
    const active = node.rows.includes(this.selected);
    const hovered = this.hover?.node === node;
    const labeled = active || hovered || this.showsLabel(node);
    const ctx = this.ctx;
    const nodeInk = active ? this.colors.accent : this.colors.muted;
    ctx.save();
    ctx.strokeStyle = nodeInk;
    ctx.fillStyle = this.colors.paper;
    ctx.lineWidth = active ? 2 : 1.4;
    ctx.beginPath();
    ctx.arc(node.x, node.y, active || hovered ? 7 : 4.7, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();
    if (active || hovered) {
      ctx.fillStyle = nodeInk;
      ctx.beginPath();
      ctx.arc(node.x, node.y, 3, 0, Math.PI * 2);
      ctx.fill();
    }
    if (labeled) {
      const available = node.side === 1 ? this.width - node.x - 26 : node.x - 26;
      const labelX = node.x + node.side * 13;
      const author = this.width >= 580 && node.rowGap >= 40 && node.book.author;
      ctx.textAlign = node.side === 1 ? "left" : "right";
      ctx.textBaseline = "middle";
      ctx.font = `${active || hovered ? "bold " : ""}${this.width < 420 ? 12 : 14}px ${serif}`;
      this.drawText(node.book.title, labelX, node.y - (author ? 7 : 0), available, this.colors.ink);
      if (author) {
        ctx.font = `10px ${sans}`;
        this.drawText(author, labelX, node.y + 9, available, this.colors.muted);
      }
    }
    ctx.restore();
  }

  drawFocus() {
    const ctx = this.ctx;
    const {x, y} = this.center;
    ctx.save();
    ctx.fillStyle = this.colors.paper;
    ctx.strokeStyle = this.colors.focus;
    ctx.lineWidth = 1.2;
    ctx.beginPath();
    ctx.arc(x, y, 19, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();
    ctx.fillStyle = this.colors.focus;
    ctx.beginPath();
    ctx.arc(x, y, 12, 0, Math.PI * 2);
    ctx.fill();
    ctx.strokeStyle = this.colors.paper;
    ctx.lineWidth = 1.25;
    ctx.beginPath();
    ctx.moveTo(x, y - 5);
    ctx.lineTo(x + 4, y);
    ctx.lineTo(x, y + 5);
    ctx.lineTo(x - 4, y);
    ctx.closePath();
    ctx.stroke();
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.font = `bold ${this.width < 420 ? 15 : 19}px ${serif}`;
    const maxWidth = clamp(this.width * 0.44, 115, 255);
    const title = this.book.title || "";
    const words = title.split(" ");
    let secondLine = "";
    while (words.length > 1 && ctx.measureText(words.join(" ")).width > maxWidth) {
      secondLine = [words.pop(), secondLine].filter(Boolean).join(" ");
    }
    this.drawText(words.join(" "), x, y + 36, maxWidth, this.colors.focus);
    if (secondLine) this.drawText(secondLine, x, y + 54, maxWidth, this.colors.focus);
    if (this.book.author) {
      ctx.font = `11px ${sans}`;
      this.drawText(this.book.author, x, y + (secondLine ? 73 : 55), maxWidth, this.colors.muted);
    }
    ctx.restore();
  }

  drawText(text, x, y, maxWidth, ink) {
    const ctx = this.ctx;
    if (!text || maxWidth <= 0) return;
    let label = String(text);
    if (ctx.measureText(label).width > maxWidth) {
      const letters = Array.from(label);
      while (letters.length && ctx.measureText(letters.join("") + "…").width > maxWidth) letters.pop();
      label = letters.join("") + "…";
    }
    ctx.lineJoin = "round";
    ctx.strokeStyle = this.colors.paper;
    ctx.lineWidth = 4;
    ctx.strokeText(label, x, y);
    ctx.fillStyle = ink;
    ctx.fillText(label, x, y);
  }

  localPoint(event) {
    const rect = this.canvas.getBoundingClientRect();
    return {x: event.clientX - rect.left, y: event.clientY - rect.top};
  }

  hit(point) {
    if (!this.center) return null;
    const scale = this.view.scale * this.layoutScale;
    const world = {
      x: this.center.x + (point.x - this.view.x - this.center.x * this.view.scale) / scale,
      y: this.center.y + (point.y - this.view.y - this.center.y * this.view.scale) / scale,
    };
    for (const node of this.nodes) {
      if (distance(node, world) <= 11 / scale + 4) return {type: "node", node};
      const hasLabel = this.showsLabel(node) || node.rows.includes(this.selected) || this.hover?.node === node;
      const towardLabel = (world.x - node.x) * node.side;
      const max = node.side === 1 ? this.width - node.x - 12 : node.x - 12;
      if (hasLabel && towardLabel >= 10 && towardLabel <= max && Math.abs(node.y - world.y) <= 12) {
        return {type: "node", node};
      }
    }
    let nearest = 8 / scale;
    let result = null;
    for (const link of this.links) {
      if (distance(this.center, world) < 22) break;
      const current = curveDistance(world, link);
      if (current < nearest) {
        nearest = current;
        result = {type: "link", index: link.index};
      }
    }
    return result;
  }

  setHover(hit) {
    const pair = hit?.type === "link" ? this.pairs[hit.index] : null;
    const label = hit?.node?.book?.title || pair?.label || pair?.right?.title || "";
    if (label !== this.hoverText) {
      this.hoverText = label;
      this.onHover?.(label);
    }
    if (this.hover?.node === hit?.node && this.hover?.index === hit?.index) return;
    this.hover = hit;
    this.canvas.style.cursor = hit ? "pointer" : "grab";
    this.schedule();
  }

  pinch() {
    const [a, b] = this.pointers.values();
    return {distance: distance(a, b), center: {x: (a.x + b.x) / 2, y: (a.y + b.y) / 2}};
  }

  bindInput() {
    const canvas = this.canvas;
    canvas.style.cursor = "grab";
    canvas.style.touchAction = "none";
    canvas.addEventListener("pointerdown", (event) => {
      if (event.button !== 0 || this.pointers.size >= 2) return;
      canvas.setPointerCapture(event.pointerId);
      const point = this.localPoint(event);
      this.pointers.set(event.pointerId, point);
      if (this.pointers.size === 1) this.drag = {start: point, moved: false};
      else this.drag.moved = true;
    });
    canvas.addEventListener("pointermove", (event) => {
      const point = this.localPoint(event);
      if (!this.pointers.has(event.pointerId)) {
        if (!this.pointers.size && event.pointerType !== "touch") this.setHover(this.hit(point));
        return;
      }
      const previous = this.pointers.get(event.pointerId);
      const before = this.pointers.size === 2 ? this.pinch() : null;
      this.pointers.set(event.pointerId, point);
      if (before) {
        const after = this.pinch();
        this.view.x += after.center.x - before.center.x;
        this.view.y += after.center.y - before.center.y;
        if (before.distance > 0 && after.distance > 0) this.zoomAt(after.distance / before.distance, after.center);
        return;
      }
      if (!this.drag.moved && distance(point, this.drag.start) < 5) return;
      const last = this.drag.moved ? previous : this.drag.start;
      this.drag.moved = true;
      this.setHover(null);
      canvas.style.cursor = "grabbing";
      this.view.x += point.x - last.x;
      this.view.y += point.y - last.y;
      this.schedule();
    });
    const finish = (event, allowSelect) => {
      if (!this.pointers.delete(event.pointerId)) return;
      if (this.pointers.size) return;
      const wasClick = allowSelect && this.drag && !this.drag.moved;
      this.drag = null;
      const target = wasClick ? this.hit(this.localPoint(event)) : null;
      canvas.style.cursor = target ? "pointer" : "grab";
      if (target?.type === "node") this.onSelectBook?.(target.node.book.work_id);
      if (target?.type === "link") this.onSelectPair?.(target.index);
    };
    canvas.addEventListener("pointerup", (event) => finish(event, true));
    canvas.addEventListener("pointercancel", (event) => finish(event, false));
    canvas.addEventListener("lostpointercapture", (event) => finish(event, false));
    canvas.addEventListener("pointerleave", () => this.setHover(null));
    canvas.addEventListener("wheel", (event) => {
      event.preventDefault();
      const units = event.deltaMode === 1 ? 16 : event.deltaMode === 2 ? this.height : 1;
      this.zoomAt(Math.exp(-clamp(event.deltaY * units, -180, 180) * 0.003), this.localPoint(event));
    }, {passive: false});
  }
}

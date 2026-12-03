const fallback = {
  ink: "#272f32", muted: "#6a756e", edge: "#aaa89b",
  accent: "#963f5d", focus: "#61304b", paper: "#f3f0e6",
};
const clamp = (value, min, max) => Math.min(max, Math.max(min, value));
const gap = (a, b) => Math.hypot(a.x - b.x, a.y - b.y);

function makeSegment(a, b) {
  const dx = b.x - a.x;
  const dy = b.y - a.y;
  return {a, b, dx, dy, length: dx * dx + dy * dy};
}

function trace(path, route) {
  path.moveTo(route.a.x, route.a.y);
  if (route.mid) path.lineTo(route.mid.x, route.mid.y);
  path.lineTo(route.b.x, route.b.y);
}

function segmentDistance(point, {a, b, dx, dy, length}) {
  const relativeX = point.x - a.x;
  const relativeY = point.y - a.y;
  const along = length ? clamp((relativeX * dx + relativeY * dy) / length, 0, 1) : 0;
  return Math.hypot(relativeX - along * dx, relativeY - along * dy);
}

export class OverviewGraph {
  constructor(canvas, {onBook, onPair, onHover} = {}) {
    this.canvas = canvas;
    this.ctx = canvas.getContext("2d");
    this.onBook = onBook;
    this.onPair = onPair;
    this.onHover = onHover;
    this.nodes = [];
    this.edges = [];
    this.selected = null;
    this.hover = null;
    this.pointers = new Map();
    this.fit();
    this.bindInput();
    this.resizeObserver = new ResizeObserver(() => this.resize());
    this.resizeObserver.observe(canvas);
    this.resize();
  }

  show({nodes = [], edges = []}) {
    this.nodes = nodes.filter(({x, y}) => Number.isFinite(x) && Number.isFinite(y));
    this.edges = edges;
    this.setHover(null);
    this.resize();
  }

  select(id) {
    this.selected = id == null ? null : String(id);
    this.schedule();
  }

  fit() {
    this.view = {x: 0, y: 0, scale: 1};
    this.schedule();
  }

  zoom(factor) {
    if (Number.isFinite(factor) && factor > 0) this.zoomAt(factor, {x: this.width / 2, y: this.height / 2});
  }

  zoomAt(factor, point) {
    const scale = clamp(this.view.scale * factor, 0.6, 14);
    const ratio = scale / this.view.scale;
    this.view.x = point.x - (point.x - this.view.x) * ratio;
    this.view.y = point.y - (point.y - this.view.y) * ratio;
    this.view.scale = scale;
    this.setHover(null);
    this.schedule();
  }

  resize() {
    const {width, height} = this.canvas.getBoundingClientRect();
    this.width = width;
    this.height = height;
    if (width <= 0 || height <= 0) return;
    this.ratio = Math.min(window.devicePixelRatio || 1, 3);
    const bitmapWidth = Math.round(width * this.ratio);
    const bitmapHeight = Math.round(height * this.ratio);
    if (this.canvas.width !== bitmapWidth) this.canvas.width = bitmapWidth;
    if (this.canvas.height !== bitmapHeight) this.canvas.height = bitmapHeight;
    const css = getComputedStyle(this.canvas);
    this.colors = Object.fromEntries(Object.entries(fallback).map(([key, value]) => [
      key, css.getPropertyValue(`--graph-${key}`).trim() || value,
    ]));
    this.layout();
    this.schedule();
  }

  layout() {
    const halfWidth = this.width / 2;
    const halfHeight = this.height / 2;
    const padding = clamp(Math.min(halfWidth, halfHeight) / 7, 14, 36);
    this.points = this.nodes.map((node) => ({
      node,
      id: String(node.id),
      x: halfWidth + clamp(node.x, -1, 1) * (halfWidth - padding),
      y: halfHeight + clamp(node.y, -1, 1) * (halfHeight - padding),
      degree: 0,
      neighbors: new Set(),
    }));
    this.pointIndex = new Map(this.points.map(point => [point.id, point]));
    this.paths = [];
    this.network = new Path2D();
    const groups = new Map();
    for (const edge of this.edges) {
      const first = this.pointIndex.get(String(edge.a));
      const second = this.pointIndex.get(String(edge.b));
      if (!first || !second || first === second) continue;
      first.neighbors.add(second.id);
      second.neighbors.add(first.id);
      const [a, b] = first.id < second.id ? [first, second] : [second, first];
      const key = JSON.stringify([a.id, b.id]);
      if (!groups.has(key)) groups.set(key, {a, b, edges: []});
      groups.get(key).edges.push(edge);
    }
    for (const {a, b, edges} of groups.values()) {
      const length = gap(a, b);
      for (const [index, edge] of edges.entries()) {
        const shift = (index - (edges.length - 1) / 2) * Math.min(7, 45 / edges.length);
        const mid = shift && length ? {
          x: (a.x + b.x) / 2 - (b.y - a.y) / length * shift,
          y: (a.y + b.y) / 2 + (b.x - a.x) / length * shift,
        } : null;
        const segments = mid ? [makeSegment(a, mid), makeSegment(mid, b)] : [makeSegment(a, b)];
        const route = {
          edge, a, b, mid, segments,
          minX: Math.min(a.x, b.x, mid?.x ?? a.x),
          maxX: Math.max(a.x, b.x, mid?.x ?? a.x),
          minY: Math.min(a.y, b.y, mid?.y ?? a.y),
          maxY: Math.max(a.y, b.y, mid?.y ?? a.y),
        };
        this.paths.push(route);
        trace(this.network, route);
      }
    }
    for (const point of this.points) {
      point.degree = Math.max(0, point.node.degree ?? point.neighbors.size);
      const weight = Math.log1p(point.degree * 1.8 + Math.max(0, point.node.count || 0) * 0.18);
      point.radius = 1.5 + Math.min(weight, 5) * 0.62;
    }
    this.rankedPoints = [...this.points].sort((a, b) => b.degree - a.degree ||
      (b.node.count || 0) - (a.node.count || 0));

  }

  schedule() {
    if (this.frame != null) return;
    this.frame = requestAnimationFrame(() => {
      this.frame = null;
      this.draw();
    });
  }

  project(point) {
    return {x: point.x * this.view.scale + this.view.x, y: point.y * this.view.scale + this.view.y};
  }

  draw() {
    if (!this.ctx || !this.width || !this.height || !this.points) return;
    const ctx = this.ctx;
    ctx.setTransform(this.ratio, 0, 0, this.ratio, 0, 0);
    ctx.clearRect(0, 0, this.width, this.height);

    ctx.save();
    ctx.translate(this.view.x, this.view.y);
    ctx.scale(this.view.scale, this.view.scale);
    ctx.strokeStyle = this.colors.edge;
    ctx.globalAlpha = 0.56;
    ctx.lineWidth = 0.78 / this.view.scale;
    ctx.stroke(this.network);

    const hot = this.hover?.path;
    if (this.selected != null || hot) {
      ctx.globalAlpha = 0.85;
      ctx.strokeStyle = this.colors.accent;
      ctx.lineWidth = 1.65 / this.view.scale;
      ctx.beginPath();
      for (const path of this.paths) {
        if (path === hot || path.a.id === this.selected || path.b.id === this.selected) {
          trace(ctx, path);
        }
      }
      ctx.stroke();
    }
    ctx.restore();

    const active = this.pointIndex.get(this.selected);
    ctx.fillStyle = this.colors.muted;
    ctx.globalAlpha = 0.81;
    ctx.beginPath();
    for (const point of this.points) {
      const {x, y} = this.project(point);
      if (x < -5 || y < -5 || x > this.width + 5 || y > this.height + 5) continue;
      const radius = point.radius * Math.min(this.view.scale ** 0.22, 1.65);
      ctx.moveTo(x + radius, y);
      ctx.arc(x, y, radius, 0, 2 * Math.PI);
    }
    ctx.fill();
    ctx.globalAlpha = 1;

    if (active) {
      ctx.fillStyle = this.colors.accent;
      ctx.globalAlpha = 0.39;
      ctx.beginPath();
      for (const id of active.neighbors) {
        const point = this.pointIndex.get(id);
        const {x, y} = this.project(point);
        const radius = point.radius + 1.1;
        ctx.moveTo(x + radius, y);
        ctx.arc(x, y, radius, 0, 2 * Math.PI);
      }
      ctx.fill();
      ctx.globalAlpha = 1;
    }

    const hovered = this.hover?.point;
    const accents = new Set([active, hovered, hot?.a, hot?.b].filter(Boolean));
    for (const point of accents) this.drawAccent(point);
    this.drawLabels(active, hovered);
  }

  drawAccent(point) {
    const {x, y} = this.project(point);
    if (x < -8 || y < -8 || x > this.width + 8 || y > this.height + 8) return;
    const ctx = this.ctx;
    ctx.fillStyle = this.colors.paper;
    ctx.strokeStyle = point.id === this.selected ? this.colors.accent : this.colors.focus;
    ctx.lineWidth = 1.5;
    ctx.beginPath();
    ctx.arc(x, y, point.id === this.selected ? 8.5 : 6.5, 0, 2 * Math.PI);
    ctx.fill();
    ctx.stroke();
    ctx.fillStyle = point.id === this.selected ? this.colors.accent : this.colors.focus;
    ctx.beginPath();
    ctx.arc(x, y, 3.25, 0, 2 * Math.PI);
    ctx.fill();
  }

  drawLabels(active, hovered) {
    const ctx = this.ctx;
    const compact = this.width < 430;
    const limit = (compact ? 3 : this.width < 800 ? 5 : 8) + Math.floor(Math.log2(Math.max(1, this.view.scale)));
    const spacing = compact ? 41 : 70;
    const occupied = [];
    const selected = new Set([active, hovered].filter(Boolean));
    const ordered = [...selected, ...this.rankedPoints];
    ctx.textBaseline = "middle";
    ctx.textAlign = "left";
    ctx.lineJoin = "round";
    for (const point of ordered) {
      if (occupied.length >= limit) break;
      if (!point.node.title || (!selected.has(point) && point.degree === 0 && !point.node.count)) continue;
      const center = this.project(point);
      const {x, y} = center;
      if (x < 7 || y < 7 || x > this.width - 7 || y > this.height - 7) continue;
      if (occupied.some((label) => gap(label.center, center) < (selected.has(point) ? 1 : spacing))) continue;
      ctx.font = `${selected.has(point) ? "bold " : ""}${compact ? 11 : 13}px Georgia, serif`;
      const budget = Math.min(this.width - 20, compact ? 120 : 190);
      const title = Array.from(point.node.title);
      let label = title.join("");
      while (title.length > 1 && ctx.measureText(label).width > budget) {
        title.pop();
        label = title.join("") + "…";
      }
      const width = ctx.measureText(label).width;
      const locations = [
        {x: x + 12, y: y - 10},
        {x: x - width - 12, y: y - 10},
        {x: x + 12, y: y + 13},
        {x: x - width - 12, y: y + 13},
      ];
      const placement = locations.find((pos) => pos.x >= 8 && pos.x + width <= this.width - 8 &&
        pos.y >= 10 && pos.y <= this.height - 10 &&
        occupied.every((other) => Math.abs(pos.y - other.y) > 18 ||
          pos.x > other.x + other.width + 10 || pos.x + width < other.x - 10));
      if (!placement) continue;
      occupied.push({...placement, width, center});
      ctx.strokeStyle = this.colors.paper;
      ctx.lineWidth = 4;
      ctx.strokeText(label, placement.x, placement.y);
      ctx.fillStyle = selected.has(point) ? this.colors.focus : this.colors.ink;
      ctx.fillText(label, placement.x, placement.y);
    }
  }

  pointAt(event) {
    const {left, top} = this.canvas.getBoundingClientRect();
    return {x: event.clientX - left, y: event.clientY - top};
  }

  hit(screen, touch = false) {
    if (!this.points) return null;
    const {x, y, scale} = this.view;
    const point = {x: (screen.x - x) / scale, y: (screen.y - y) / scale};
    let nearest = (touch ? 12 : 7) / scale;
    let selectedPoint = null;
    for (const candidate of this.points) {
      const length = gap(point, candidate);
      if (length < nearest) {
        nearest = length;
        selectedPoint = candidate;
      }
    }
    if (selectedPoint) return {point: selectedPoint};

    let selectedPath = null;
    nearest = (touch ? 8 : 5) / scale;
    for (const path of this.paths) {
      if (point.x < path.minX - nearest || point.x > path.maxX + nearest ||
          point.y < path.minY - nearest || point.y > path.maxY + nearest) continue;
      const length = Math.min(...path.segments.map(segment => segmentDistance(point, segment)));
      if (length < nearest) {
        nearest = length;
        selectedPath = path;
      }
    }
    return selectedPath ? {path: selectedPath} : null;
  }

  setHover(hit) {
    if (hit?.point === this.hover?.point && hit?.path === this.hover?.path) return;
    this.hover = hit;
    const label = hit?.point?.node.title ??
      (hit?.path ? `${hit.path.a.node.title} — ${hit.path.b.node.title}` : "");
    this.onHover?.(label);
    this.canvas.style.cursor = hit ? "pointer" : "grab";
    this.schedule();
  }

  pinch() {
    const [a, b] = this.pointers.values();
    return {distance: gap(a, b), center: {x: (a.x + b.x) / 2, y: (a.y + b.y) / 2}};
  }

  bindInput() {
    const canvas = this.canvas;
    canvas.style.cursor = "grab";
    canvas.style.touchAction = "none";
    canvas.addEventListener("pointerdown", (event) => {
      if (event.button !== 0 || this.pointers.size >= 2) return;
      const point = this.pointAt(event);
      canvas.setPointerCapture(event.pointerId);
      this.pointers.set(event.pointerId, point);
      if (this.pointers.size === 1) this.drag = {start: point, moved: false};
      else this.drag.moved = true;
    });
    canvas.addEventListener("pointermove", (event) => {
      const point = this.pointAt(event);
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
      if (!this.drag.moved && gap(point, this.drag.start) < 5) return;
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
      const click = allowSelect && this.drag && !this.drag.moved;
      this.drag = null;
      const hit = click ? this.hit(this.pointAt(event), event.pointerType === "touch") : null;
      canvas.style.cursor = hit ? "pointer" : "grab";
      if (hit?.point) this.onBook?.(hit.point.id);
      if (hit?.path) this.onPair?.(hit.path.edge);
    };
    canvas.addEventListener("pointerup", (event) => finish(event, true));
    canvas.addEventListener("pointercancel", (event) => finish(event, false));
    canvas.addEventListener("lostpointercapture", (event) => finish(event, false));
    canvas.addEventListener("pointerleave", () => this.setHover(null));
    canvas.addEventListener("wheel", (event) => {
      event.preventDefault();
      const units = event.deltaMode === 1 ? 16 : event.deltaMode === 2 ? this.height : 1;
      this.zoomAt(Math.exp(-clamp(event.deltaY * units, -180, 180) * 0.003), this.pointAt(event));
    }, {passive: false});
  }
}

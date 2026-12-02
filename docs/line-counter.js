export class LineCounter {
  constructor({ p1, p2, inside, zone, hits, gap, ttl, excludes = [] }) {
    this.p1 = p1;
    this.dx = p2[0] - p1[0];
    this.dy = p2[1] - p1[1];
    this.length = Math.hypot(this.dx, this.dy);
    this.inside = inside;
    this.zone = zone;
    this.hits = hits;
    this.gap = gap;
    this.ttl = ttl;
    this.tracks = new Map();
    this.excludes = excludes;
  }

  update(id, [x, y], time) {
    if (this.excludes.some(polygon => contains(polygon, [x, y]))) {
      this.tracks.delete(id);
      return null;
    }
    let track = this.tracks.get(id);
    if (!track || time - track.seen > this.gap) {
      track = {seen: time, stable: null, candidate: 0, hits: 0};
      this.tracks.set(id, track);
    }
    track.seen = time;
    const x0 = x - this.p1[0], y0 = y - this.p1[1];
    const distance = (this.dx * y0 - this.dy * x0) / this.length;
    const along = (this.dx * x0 + this.dy * y0) / this.length;
    const side = Math.abs(distance) <= this.zone ? 0 : Math.sign(distance);
    if (side !== track.candidate) {
      track.candidate = side;
      track.hits = 0;
      track.firstCandidate = {distance, along};
    }
    if (!side) return null;
    track.hits++;
    const before = track.stable;
    if (before?.side !== side && track.hits < this.hits) return null;
    track.stable = {side, distance, along};
    if (!before || before.side === side) return null;
    const first = track.firstCandidate;
    const ratio = before.distance / (before.distance - first.distance);
    const crossing = before.along + ratio * (first.along - before.along);
    if (crossing < 0 || crossing > this.length) return null;
    const point = [this.p1[0] + this.dx * crossing / this.length,
                   this.p1[1] + this.dy * crossing / this.length];
    if (this.excludes.some(polygon => contains(polygon, point))) return null;
    return side === this.inside ? 'in' : 'out';
  }

  expire(time) {
    for (const [id, track] of this.tracks) {
      if (time - track.seen > this.ttl) this.tracks.delete(id);
    }
  }
}


function contains(vertices, [x, y]) {
  let inside = false;
  for (let i = 0; i < vertices.length; i++) {
    const [a, b] = vertices[i];
    const [c, d] = vertices[(i + 1) % vertices.length];
    const onBoundary = Math.abs((x - a) * (d - b) - (y - b) * (c - a)) < 1e-9 &&
      Math.min(a, c) <= x && x <= Math.max(a, c) && Math.min(b, d) <= y && y <= Math.max(b, d);
    if (onBoundary) return true;
    if ((b > y) !== (d > y) && x < (c - a) * (y - b) / (d - b) + a) inside = !inside;
  }
  return inside;
}

import { useRef, useState, type PointerEvent } from "react";

type Rect = [number, number, number, number];
export type Mark = { key: string; n: number; rect: Rect; active: boolean; remove: boolean };

/** A redacted page as an image. When `drawable`, the reader drags a box over something to
 * black out; the box is reported as fractions of the page, as the workflow takes it. `marks`
 * outline numbered redactions, matching the numbered list beside the page. */
export function PageView({
  src,
  alt,
  drawable,
  onBox,
  marks = [],
}: {
  src: string;
  alt: string;
  drawable: boolean;
  onBox: (rect: Rect | null) => void;
  marks?: Mark[];
}) {
  const ref = useRef<HTMLDivElement>(null);
  const [start, setStart] = useState<[number, number] | null>(null);
  const [box, setBox] = useState<Rect | null>(null);

  function at(e: PointerEvent): [number, number] {
    const r = ref.current!.getBoundingClientRect();
    const clamp = (v: number) => Math.min(1, Math.max(0, v));
    return [clamp((e.clientX - r.left) / r.width), clamp((e.clientY - r.top) / r.height)];
  }

  function down(e: PointerEvent) {
    if (!drawable) return;
    ref.current!.setPointerCapture(e.pointerId);
    const p = at(e);
    setStart(p);
    setBox([p[0], p[1], p[0], p[1]]);
  }

  function move(e: PointerEvent) {
    if (!start) return;
    const p = at(e);
    setBox([Math.min(start[0], p[0]), Math.min(start[1], p[1]), Math.max(start[0], p[0]), Math.max(start[1], p[1])]);
  }

  function up() {
    if (!start) return;
    setStart(null);
    const ok = box && box[2] - box[0] > 0.005 && box[3] - box[1] > 0.005;
    if (!ok) setBox(null);
    onBox(ok ? box : null);
  }

  return (
    <div
      ref={ref}
      className={`page-view${drawable ? " drawable" : ""}`}
      onPointerDown={down}
      onPointerMove={move}
      onPointerUp={up}
    >
      <img src={src} alt={alt} draggable={false} onLoad={() => setBox(null)} />
      {marks.map((m) => (
        <div
          key={m.key}
          className={`mark${m.active ? " active" : ""}${m.remove ? " remove" : ""}`}
          aria-hidden="true"
          style={{
            left: `${m.rect[0] * 100}%`,
            top: `${m.rect[1] * 100}%`,
            width: `${(m.rect[2] - m.rect[0]) * 100}%`,
            height: `${(m.rect[3] - m.rect[1]) * 100}%`,
          }}
        >
          {m.active && <span>{m.n}</span>}
        </div>
      ))}
      {box && (
        <div
          className="drag-box"
          style={{
            left: `${box[0] * 100}%`,
            top: `${box[1] * 100}%`,
            width: `${(box[2] - box[0]) * 100}%`,
            height: `${(box[3] - box[1]) * 100}%`,
          }}
        />
      )}
    </div>
  );
}
